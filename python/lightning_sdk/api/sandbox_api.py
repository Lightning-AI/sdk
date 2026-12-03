from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from lightning_sdk.auth import service_account
from lightning_sdk.lightning_cloud import env as lightning_env
from lightning_sdk.lightning_cloud.credentials import CredentialSource, browser_login
from lightning_sdk.lightning_cloud.openapi import (
    JobsServiceApi,
    OrganizationsServiceApi,
    ProjectsServiceApi,
    SandboxesServiceApi,
)
from lightning_sdk.lightning_cloud.openapi.models import (
    SandboxesServiceCreateSandboxDirectoryBody,
    SandboxesServiceExtendSandboxTimeoutBody,
    SandboxesServiceRunSandboxCommandBody,
    V1ListSandboxesResponse,
    V1ListSandboxSnapshotsResponse,
    V1Sandbox,
    V1SandboxCommand,
    V1SandboxSnapshot,
)
from lightning_sdk.lightning_cloud.openapi.rest import ApiException
from lightning_sdk.lightning_cloud.rest_client import LightningClient, credential_request_wrapper


class _ServiceAccountKeySource:
    """The credential source for a sandbox API key that is a service-account key."""

    def __init__(self, key: str, origin: str) -> None:
        self._key = key
        self._origin = origin

    def header(self) -> str:
        return f"Bearer {self._token()}"

    def refresh(self, sent: str) -> bool:
        """Whether a new exchange replaced the token the refused request sent."""
        token = sent.removeprefix("Bearer ")
        return self._token(rejected=token) != token

    def _token(self, rejected: str | None = None) -> str:
        return service_account.exchanged(self._key, self._origin, rejected, source="the sandbox API key")


@dataclass
class CommandStatus:
    output: str
    exit_code: int
    #: ``True`` while the command is still executing; ``False`` once it has exited.
    #:
    #: Synchronous (non-``detached``) commands return ``False`` here once
    #: :meth:`~lightning_sdk.sandbox.base.SandboxInstance.run_command` returns. To
    #: check whether a ``detached`` command is still running, fetch its status via
    #: :meth:`~lightning_sdk.sandbox.base.SandboxInstance.get_command` (or block
    #: until completion with
    #: :meth:`~lightning_sdk.sandbox.base.SandboxInstance.wait_for_command`).
    running: bool = False


@dataclass
class CommandResult:
    cmd_id: str
    output: str
    exit_code: int

    def stdout(self) -> str:
        """Combined stdout/stderr for this command (same as ``output``)."""
        return self.output


@dataclass
class CommandLog:
    timestamp: str
    message: str


def _api_exception_text(exc: ApiException) -> str:
    body = getattr(exc, "body", None)
    if body:
        try:
            return body.decode() if isinstance(body, (bytes, bytearray)) else str(body)
        except Exception:
            return str(body)
    return str(exc.reason or exc)


_SERVICE_ACCOUNT_SETUP = (
    "An org admin creates a service account in the organization's settings (Service accounts), "
    "adds it to the teamspace, and creates a key for it. Pass the key via "
    "SandboxConfig(api_key=...) or LIGHTNING_SANDBOX_API_KEY."
)

_PROJECT_REQUIRED_HINT = "Name the teamspace the sandbox belongs to: pass teamspace='owner/teamspace'."

_TEAMSPACE_NOT_FOUND = (
    "the service account isn't a member of a teamspace with that name. Add it to the teamspace "
    "in the organization's settings (Service accounts)."
)


_ORG_REQUIRED_HINT = (
    f"Sandboxes are created with a service account key, not your personal login. {_SERVICE_ACCOUNT_SETUP}"
)


def _teamspace_access_hint(teamspace: str | None = None) -> str:
    hint = (
        "The service account isn't allowed in the teamspace you named. Add it to that teamspace "
        "in the organization's settings (Service accounts), or name a teamspace it's in."
    )
    if teamspace:
        return f"{hint} You passed teamspace={teamspace!r}."
    return hint


def _is_org_id_required_error(exc: ApiException) -> bool:
    text = _api_exception_text(exc).lower().replace("_", " ")
    return "organization" in text and "id" in text and "required" in text


def _is_project_id_required_error(exc: ApiException) -> bool:
    text = _api_exception_text(exc).lower().replace("_", " ")
    return "project" in text and "id" in text and "required" in text


def _is_api_key_not_authorized_for_project_error(exc: ApiException) -> bool:
    if exc.status != 403:
        return False
    text = _api_exception_text(exc).lower()
    return "api key" in text and "not authorized" in text and "project" in text


def raise_sandbox_api_error(exc: ApiException, *, teamspace: str | None = None) -> None:
    """Map sandbox API failures to user-facing :class:`RuntimeError` messages."""
    if _is_api_key_not_authorized_for_project_error(exc):
        raise RuntimeError(_teamspace_access_hint(teamspace)) from exc
    if _is_project_id_required_error(exc):
        raise RuntimeError(_PROJECT_REQUIRED_HINT) from exc
    if _is_org_id_required_error(exc):
        raise RuntimeError(_ORG_REQUIRED_HINT) from exc
    raise RuntimeError(f"Lightning API error {exc.status}: {_api_exception_text(exc)}") from exc


def _parse_run_command_response(resp: Any) -> CommandResult:
    if resp is None:
        return CommandResult(cmd_id="", output="", exit_code=0)
    d = resp.to_dict() if hasattr(resp, "to_dict") else {}
    return CommandResult(
        cmd_id=str(d.get("cmd_id") or ""),
        output=str(d.get("output") or ""),
        exit_code=int(d.get("exit_code") or 0),
    )


def _parse_get_command_response(resp: Any) -> CommandStatus:
    if resp is None:
        return CommandStatus(output="", exit_code=0, running=False)
    d = resp.to_dict() if hasattr(resp, "to_dict") else {}
    return CommandStatus(
        output=str(d.get("output") or ""),
        exit_code=int(d.get("exit_code") or 0),
        running=bool(d.get("running") or False),
    )


def _parse_get_logs_response(resp: Any) -> list[CommandLog]:
    """Parse a ``V1GetLogsResponse`` (``entries``) into :class:`CommandLog`s."""
    if resp is None:
        return []
    entries = getattr(resp, "entries", None)
    if not entries:
        return []
    parsed: list[CommandLog] = []
    for e in entries:
        ts = getattr(e, "timestamp", None)
        isoformat = getattr(ts, "isoformat", None)
        timestamp = isoformat() if callable(isoformat) else (str(ts) if ts else "")
        parsed.append(CommandLog(timestamp=timestamp, message=str(getattr(e, "message", "") or "")))
    return parsed


class SandboxApi:
    """Internal API client for Core sandbox requests (generated OpenAPI)."""

    @staticmethod
    def _create_run_sandbox_command_body(
        *,
        command: str,
        args: list[str] | None = None,
        organization_id: str | None = None,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        detached: bool | None = None,
    ) -> SandboxesServiceRunSandboxCommandBody:
        """Build the request body for :meth:`run_command`."""
        body = SandboxesServiceRunSandboxCommandBody(command=command)
        if args is not None:
            body.args = args
        if organization_id is not None:
            body.organization_id = organization_id
        if cwd is not None:
            body.cwd = cwd
        if env is not None:
            body.env = env
        if detached is not None:
            body.detached = detached
        return body

    @staticmethod
    def _create_sandbox_directory_body(
        *,
        path: str,
        organization_id: str | None = None,
    ) -> SandboxesServiceCreateSandboxDirectoryBody:
        """Build the request body for :meth:`create_directory`."""
        body = SandboxesServiceCreateSandboxDirectoryBody(path=path)
        if organization_id is not None:
            body.organization_id = organization_id
        return body

    def __init__(self, config: dict[str, Any]) -> None:
        self._config = config
        self._client = LightningClient(max_tries=7, with_auth=False)
        self._auth_configured = False
        self._apply_auth_and_host()

    def config_get(self, key: str) -> Any:
        return self._config.get(key)

    def _org_query_kwargs(self, organization_id: str | None = None) -> dict[str, Any]:
        if organization_id is not None:
            return {"organization_id": organization_id}
        return {}

    def reset(self) -> None:
        """Recreate the Lightning client and re-apply ``configure()`` / env (call after config changes)."""
        self._client = LightningClient(max_tries=7, with_auth=False)
        self._auth_configured = False
        self._apply_auth_and_host()

    invalidate = reset

    def _apply_auth_and_host(self) -> None:
        host = str(self._config.get("base_url") or lightning_env.LIGHTNING_CLOUD_URL).rstrip("/")
        self._client.api_client.configuration.host = host
        api_key = self._config.get("api_key")
        if api_key and service_account.is_key(api_key):
            # Requests carry the access token the key is exchanged for, never the key.
            self._client.api_client.request = credential_request_wrapper(
                self._unauthenticated_request(), _ServiceAccountKeySource(api_key, host)
            )
            self._auth_configured = True
        elif api_key:
            self._client.api_client.set_default_header("Authorization", f"Bearer {api_key}")
            self._auth_configured = True
        else:
            self._auth_configured = False

    def _unauthenticated_request(self) -> Any:
        # LightningClient(with_auth=False) wraps requests so a 401 becomes "run
        # `lightning login`", which would hide the 401 a credential source renews on.
        request = self._client.api_client.request
        return getattr(request, "__wrapped__", request)

    def _ensure_auth(self) -> None:
        if self._auth_configured:
            return
        source = CredentialSource()
        wrapped = credential_request_wrapper(self._unauthenticated_request(), source)

        def request(*args: Any, **kwargs: Any) -> Any:
            with browser_login(False):
                return wrapped(*args, **kwargs)

        self._client.api_client.request = request
        self._auth_configured = True

    @property
    def client(self) -> LightningClient:
        return self._client

    @property
    def host(self) -> str:
        return str(self._client.api_client.configuration.host).rstrip("/")

    def auth_header(self) -> str:
        """Return the Authorization header the next request would send."""
        self._ensure_auth()
        api_key = self._config.get("api_key")
        if api_key and service_account.is_key(api_key):
            return _ServiceAccountKeySource(api_key, self.host).header()
        if api_key:
            headers = getattr(self._client.api_client, "default_headers", {})
            auth = headers.get("Authorization", "") if isinstance(headers, dict) else ""
            return str(auth or "")
        with browser_login(False):
            return CredentialSource().header()

    @property
    def uses_service_account_key(self) -> bool:
        """Whether this client authenticates with a service-account key."""
        api_key = self._config.get("api_key")
        return isinstance(api_key, str) and service_account.is_key(api_key)

    def resolve_teamspace(self, teamspace: str) -> str:
        """The id of ``owner/teamspace`` (or a bare ``teamspace``) among this client's teamspaces.

        Uses this client's own credentials, so a service-account key resolves the
        teamspaces its account is a member of. ``owner`` is the org's name.
        """
        owner, _, name = teamspace.rpartition("/")
        self._ensure_auth()
        try:
            memberships = ProjectsServiceApi(self._client.api_client).projects_service_list_memberships(
                filter_by_user_id=True
            )
            matches = [m for m in (memberships.memberships or []) if name in (m.name, m.display_name)]
            if owner and matches:
                orgs = OrganizationsServiceApi(self._client.api_client).organizations_service_list_organizations()
                owner_ids = {o.id for o in (orgs.organizations or []) if owner in (o.name, o.display_name)}
                matches = [m for m in matches if m.owner_id in owner_ids]
        except ApiException as e:
            raise_sandbox_api_error(e, teamspace=teamspace)
        if len({m.project_id for m in matches}) != 1:
            raise ValueError(
                f"Could not resolve teamspace {teamspace!r}: "
                + ("it names more than one teamspace; pass 'owner/teamspace'." if matches else _TEAMSPACE_NOT_FOUND)
            )
        return matches[0].project_id

    def sandboxes(self) -> SandboxesServiceApi:
        self._ensure_auth()
        return SandboxesServiceApi(self._client.api_client)

    def jobs(self) -> JobsServiceApi:
        self._ensure_auth()
        return JobsServiceApi(self._client.api_client)

    def get_sandbox(self, sandbox_id: str, *, organization_id: str | None = None) -> V1Sandbox:
        """Fetch one sandbox row via :meth:`SandboxesServiceApi.sandboxes_service_get_sandbox`."""
        api = self.sandboxes()
        try:
            v1 = api.sandboxes_service_get_sandbox(
                sandbox_id,
                **self._org_query_kwargs(organization_id),
            )
        except ApiException as e:
            raise_sandbox_api_error(e)
        return v1

    def extend_timeout(self, sandbox_id: str, *, timeout: int, organization_id: str | None = None) -> None:
        """Extend a sandbox's auto-stop deadline.

        Calls :meth:`SandboxesServiceApi.sandboxes_service_extend_sandbox_timeout`.

        ``timeout`` is the number of milliseconds to **add** to the sandbox's current
        deadline (the API requires at least 1000ms). Sandbox identity is carried by
        ``sandbox_id`` in the URL, not in the body.
        """
        body = SandboxesServiceExtendSandboxTimeoutBody(timeout=str(int(timeout)))
        if organization_id is not None:
            body.organization_id = organization_id
        api = self.sandboxes()
        try:
            api.sandboxes_service_extend_sandbox_timeout(body, sandbox_id)
        except ApiException as e:
            raise_sandbox_api_error(e)

    def list_sandboxes(
        self,
        *,
        page_token: str | None = None,
        limit: int | None = None,
        project_id: str | None = None,
    ) -> V1ListSandboxesResponse:
        """List sandboxes via :meth:`SandboxesServiceApi.sandboxes_service_list_sandboxes`."""
        kwargs = self._org_query_kwargs()
        if page_token:
            kwargs["page_token"] = page_token
        if limit is not None:
            kwargs["limit"] = limit
        if project_id:
            kwargs["project_id"] = project_id
        api = self.sandboxes()
        try:
            return api.sandboxes_service_list_sandboxes(**kwargs)
        except ApiException as e:
            raise_sandbox_api_error(e)

    def get_snapshot(self, snapshot_id: str, *, organization_id: str | None = None) -> V1SandboxSnapshot:
        """Fetch snapshot metadata via :meth:`SandboxesServiceApi.sandboxes_service_get_sandbox_snapshot`."""
        api = self.sandboxes()
        try:
            snap = api.sandboxes_service_get_sandbox_snapshot(
                snapshot_id,
                **self._org_query_kwargs(organization_id),
            )
        except ApiException as e:
            raise_sandbox_api_error(e)
        return snap

    def list_snapshots(
        self,
        *,
        name: str | None = None,
        page_token: str | None = None,
        limit: int | None = None,
        project_id: str | None = None,
        sort_order: str | None = None,
    ) -> V1ListSandboxSnapshotsResponse:
        """List snapshots via :meth:`SandboxesServiceApi.sandboxes_service_list_sandbox_snapshots`."""
        kwargs = self._org_query_kwargs()
        if name:
            kwargs["name"] = name
        if page_token:
            kwargs["page_token"] = page_token
        if limit is not None:
            kwargs["limit"] = str(limit)
        if project_id:
            kwargs["project_id"] = project_id
        if sort_order:
            kwargs["sort_order"] = sort_order
        api = self.sandboxes()
        try:
            return api.sandboxes_service_list_sandbox_snapshots(**kwargs)
        except ApiException as e:
            raise_sandbox_api_error(e)

    def delete_snapshot(self, snapshot_id: str, *, organization_id: str | None = None) -> None:
        """Delete a snapshot via :meth:`SandboxesServiceApi.sandboxes_service_delete_sandbox_snapshot`."""
        api = self.sandboxes()
        try:
            api.sandboxes_service_delete_sandbox_snapshot(
                snapshot_id,
                **self._org_query_kwargs(organization_id),
            )
        except ApiException as e:
            raise_sandbox_api_error(e)

    def run_command(
        self,
        sandbox_id: str,
        *,
        command: str,
        args: list[str] | None = None,
        organization_id: str | None = None,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        detached: bool | None = None,
    ) -> CommandResult:
        """Run a command in the sandbox via :meth:`SandboxesServiceApi.sandboxes_service_run_sandbox_command`.

        The JSON body is built from :meth:`_create_run_sandbox_command_body` so only fields defined on
        :class:`~lightning_sdk.lightning_cloud.openapi.models.SandboxesServiceRunSandboxCommandBody` are sent.
        Sandbox identity is carried by ``sandbox_id`` in the URL, not in the body.
        """
        body = self._create_run_sandbox_command_body(
            command=command,
            args=args,
            organization_id=organization_id,
            cwd=cwd,
            env=env,
            detached=detached,
        )
        api = self.sandboxes()
        try:
            resp = api.sandboxes_service_run_sandbox_command(body, sandbox_id)
        except ApiException as e:
            raise_sandbox_api_error(e)
        return _parse_run_command_response(resp)

    def list_commands(self, sandbox_id: str, organization_id: str | None = None) -> list[V1SandboxCommand]:
        """List a sandbox's commands via :meth:`SandboxesServiceApi.sandboxes_service_list_sandbox_commands`.

        Returns the raw ``V1SandboxCommand`` rows (``id``, ``command``, ``exit_code``,
        ``output``, ``running``, ``created_at``, ``updated_at``); the sandbox layer
        wraps them in :class:`~lightning_sdk.sandbox.command.Command` via
        :meth:`Command._from_v1`.
        """
        api = self.sandboxes()
        try:
            resp = api.sandboxes_service_list_sandbox_commands(
                sandbox_id,
                **({"organization_id": organization_id} if organization_id else {}),
            )
        except ApiException as e:
            raise_sandbox_api_error(e)
        return list(resp.commands or [])

    def get_command_logs(
        self,
        sandbox_id: str,
        cmd_id: str | None = None,
        *,
        project_id: str | None = None,
        query: str | None = None,
        severity: str | None = None,
    ) -> list[CommandLog]:
        """Fetch a sandbox's command logs.

        With ``cmd_id`` set the logs are scoped to that command; otherwise every
        command in the sandbox is merged. ``query`` filters to lines containing that
        substring; ``severity`` returns only lines at or above the given level
        (``error`` > ``warning`` > ``info`` > ``debug``).
        """
        api = self.jobs()
        parsed: list[CommandLog] = []
        page_token: str | None = None
        try:
            while True:
                kwargs: dict[str, Any] = {"sandbox_id": sandbox_id}
                if cmd_id:
                    kwargs["sandbox_command_ids"] = [cmd_id]
                if query:
                    kwargs["query"] = query
                if severity:
                    kwargs["severity"] = severity
                if page_token:
                    kwargs["page_token"] = page_token
                resp = api.jobs_service_get_logs(project_id or "", **kwargs)
                parsed.extend(_parse_get_logs_response(resp))
                page_token = getattr(resp, "next_page_token", None) or None
                if not page_token:
                    break
        except ApiException as e:
            raise_sandbox_api_error(e)
        return parsed

    def kill_command(self, sandbox_id: str, cmd_id: str, organization_id: str | None) -> None:
        """Kill a running command via :meth:`SandboxesServiceApi.sandboxes_service_kill_sandbox_command`."""
        api = self.sandboxes()
        try:
            api.sandboxes_service_kill_sandbox_command(
                sandbox_id,
                cmd_id,
                **({"organization_id": organization_id} if organization_id else {}),
            )
        except ApiException as e:
            raise_sandbox_api_error(e)

    def get_command(self, sandbox_id: str, cmd_id: str, organization_id: str | None = None) -> CommandStatus:
        """Fetch command status via :meth:`SandboxesServiceApi.sandboxes_service_get_sandbox_command`."""
        api = self.sandboxes()
        try:
            resp = api.sandboxes_service_get_sandbox_command(
                sandbox_id,
                cmd_id,
                **({"organization_id": organization_id} if organization_id else {}),
            )
        except ApiException as e:
            raise_sandbox_api_error(e)
        return _parse_get_command_response(resp)

    def create_directory(self, sandbox_id: str, path: str, organization_id: str | None) -> None:
        """Create a directory via :meth:`SandboxesServiceApi.sandboxes_service_create_sandbox_directory`."""
        body = self._create_sandbox_directory_body(path=path, organization_id=organization_id)
        api = self.sandboxes()
        try:
            api.sandboxes_service_create_sandbox_directory(body, sandbox_id)
        except ApiException as e:
            raise_sandbox_api_error(e)
