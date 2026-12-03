from __future__ import annotations

from unittest import mock

import pytest

from lightning_sdk.api.sandbox_api import CommandResult, CommandStatus, SandboxApi
from lightning_sdk.lightning_cloud.openapi import V1ListSandboxesResponse, V1Sandbox
from lightning_sdk.lightning_cloud.openapi.rest import ApiException
from lightning_sdk.sandbox import Command, RunCommandOpts, Sandbox, SandboxConfig, WriteFileParams
from lightning_sdk.sandbox.base import SandboxInstance, _resolve_sandbox_api, create_sandbox
from lightning_sdk.sandbox.sandbox import _resolve_teamspace_id


def _v1(**kwargs) -> V1Sandbox:
    defaults: dict = {
        "id": "sb-default",
        "name": "sb-name",
        "status": "running",
        "organization_id": "org-1",
        "instance_type": "cpu.small",
        "spot": False,
        "ports": [],
        "cluster_id": "",
        "cloudspace_id": "",
    }
    defaults.update(kwargs)
    return V1Sandbox(**defaults)


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_resolve_sandbox_api_rejects_config_and_api_together():
    cfg = SandboxConfig(api_key="k", base_url="https://x")
    fake_api = mock.MagicMock()
    with pytest.raises(ValueError, match="only one"):
        _resolve_sandbox_api(sandbox_api=fake_api, config=cfg)


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_create_sandbox_waits_until_running():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test", "organization_id": "org-1"})
    mock_sb = mock.MagicMock()
    with mock.patch.object(api, "sandboxes", return_value=mock_sb):
        pending = _v1(id="sb-1", name="n", status="pending")
        running = _v1(id="sb-1", name="n", status="running", project_id="proj-1")
        mock_sb.sandboxes_service_create_sandbox.return_value = pending
        mock_sb.sandboxes_service_get_sandbox.return_value = running

        with mock.patch("lightning_sdk.sandbox.base.time.sleep"):
            inst = create_sandbox(name="n", sandbox_api=api, project_id="proj-1")

    assert inst.sandbox_id == "sb-1"
    assert inst.status == "running"
    body = mock_sb.sandboxes_service_create_sandbox.call_args[0][0]
    assert body.organization_id is None
    mock_sb.sandboxes_service_get_sandbox.assert_called_once()


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_create_sandbox_raises_on_terminal_status():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test", "organization_id": "org-1"})
    mock_sb = mock.MagicMock()
    with mock.patch.object(api, "sandboxes", return_value=mock_sb):
        err = _v1(id="sb-1", status="error")
        mock_sb.sandboxes_service_create_sandbox.return_value = err

        with pytest.raises(RuntimeError, match="terminal state"):
            create_sandbox(name="n", sandbox_api=api, project_id="proj-1")


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_create_sandbox_without_a_teamspace_is_refused_before_any_request():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test"})
    mock_sb = mock.MagicMock()
    # The project in the environment isn't a teamspace the caller named.
    with mock.patch.object(api, "sandboxes", return_value=mock_sb), mock.patch.dict(
        "os.environ",
        {"LIGHTNING_CLOUD_PROJECT_ID": "proj-env"},
        clear=False,
    ), pytest.raises(ValueError, match="Name the teamspace"):
        create_sandbox(name="n", sandbox_api=api)

    mock_sb.sandboxes_service_create_sandbox.assert_not_called()


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_create_sandbox_restore_defaults_to_the_snapshots_teamspace():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test"})
    mock_sb = mock.MagicMock()
    running = _v1(id="sb-1", name="n", status="running")
    with mock.patch.object(api, "sandboxes", return_value=mock_sb):
        mock_sb.sandboxes_service_create_sandbox.return_value = running
        with mock.patch.object(api, "get_snapshot", return_value=mock.Mock(project_id="proj-snap")):
            create_sandbox(name="n", sandbox_api=api, snapshot_id="snap-1", image_secret_ref="registry")

    body = mock_sb.sandboxes_service_create_sandbox.call_args[0][0]
    assert body.project_id == "proj-snap"
    assert body.snapshot_id == "snap-1"
    assert body.image_secret_ref == "registry"


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_create_sandbox_restore_into_a_named_teamspace_skips_the_lookup():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test"})
    mock_sb = mock.MagicMock()
    running = _v1(id="sb-1", name="n", status="running")
    with mock.patch.object(api, "sandboxes", return_value=mock_sb):
        mock_sb.sandboxes_service_create_sandbox.return_value = running
        with mock.patch.object(api, "get_snapshot") as m_get_snap:
            create_sandbox(name="n", sandbox_api=api, snapshot_id="snap-1", project_id="proj-other")

    m_get_snap.assert_not_called()
    body = mock_sb.sandboxes_service_create_sandbox.call_args[0][0]
    assert body.project_id == "proj-other"


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_create_sandbox_sends_explicit_project_id():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test", "organization_id": "org-1"})
    mock_sb = mock.MagicMock()
    running = _v1(id="sb-1", name="n", status="running", project_id="proj-1")
    with mock.patch.object(api, "sandboxes", return_value=mock_sb):
        mock_sb.sandboxes_service_create_sandbox.return_value = running
        create_sandbox(name="n", sandbox_api=api, project_id="proj-1")

    body = mock_sb.sandboxes_service_create_sandbox.call_args[0][0]
    assert body.project_id == "proj-1"


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_create_sandbox_sends_image_and_secret_ref():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test", "organization_id": "org-1"})
    mock_sb = mock.MagicMock()
    running = _v1(id="sb-1", name="n", status="running")
    with mock.patch.object(api, "sandboxes", return_value=mock_sb):
        mock_sb.sandboxes_service_create_sandbox.return_value = running
        create_sandbox(
            name="n",
            sandbox_api=api,
            project_id="proj-1",
            image="ghcr.io/myorg/myimage:latest",
            image_secret_ref="my-docker-registry-secret",
        )

    body = mock_sb.sandboxes_service_create_sandbox.call_args[0][0]
    assert body.image == "ghcr.io/myorg/myimage:latest"
    assert body.image_secret_ref == "my-docker-registry-secret"
    assert body.runtime is None


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_create_sandbox_rejects_image_with_runtime():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test", "organization_id": "org-1"})
    with pytest.raises(ValueError, match="mutually exclusive"):
        create_sandbox(name="n", sandbox_api=api, project_id="proj-1", runtime="python", image="ghcr.io/org/img:latest")


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_create_sandbox_rejects_secret_ref_without_image():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test", "organization_id": "org-1"})
    with pytest.raises(ValueError, match="only valid together with 'image' or 'snapshot_id'"):
        create_sandbox(name="n", sandbox_api=api, project_id="proj-1", image_secret_ref="my-secret")


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_create_sandbox_docker_maps_runtime_to_variant():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test", "organization_id": "org-1"})
    mock_sb = mock.MagicMock()
    running = _v1(id="sb-1", name="n", status="running")
    with mock.patch.object(api, "sandboxes", return_value=mock_sb):
        mock_sb.sandboxes_service_create_sandbox.return_value = running
        create_sandbox(name="n", sandbox_api=api, project_id="proj-1", runtime="node24", docker=True)

    body = mock_sb.sandboxes_service_create_sandbox.call_args[0][0]
    assert body.runtime == "node24-docker"


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_create_sandbox_docker_defaults_runtime():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test", "organization_id": "org-1"})
    mock_sb = mock.MagicMock()
    running = _v1(id="sb-1", name="n", status="running")
    with mock.patch.object(api, "sandboxes", return_value=mock_sb):
        mock_sb.sandboxes_service_create_sandbox.return_value = running
        create_sandbox(name="n", sandbox_api=api, project_id="proj-1", docker=True)

    body = mock_sb.sandboxes_service_create_sandbox.call_args[0][0]
    assert body.runtime == "node24-docker"


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_create_sandbox_docker_does_not_double_suffix():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test", "organization_id": "org-1"})
    mock_sb = mock.MagicMock()
    running = _v1(id="sb-1", name="n", status="running")
    with mock.patch.object(api, "sandboxes", return_value=mock_sb):
        mock_sb.sandboxes_service_create_sandbox.return_value = running
        create_sandbox(name="n", sandbox_api=api, project_id="proj-1", runtime="python313-docker", docker=True)

    body = mock_sb.sandboxes_service_create_sandbox.call_args[0][0]
    assert body.runtime == "python313-docker"


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_create_sandbox_docker_rejects_image():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test", "organization_id": "org-1"})
    with pytest.raises(ValueError, match="cannot be combined with 'image'"):
        create_sandbox(name="n", sandbox_api=api, project_id="proj-1", image="ghcr.io/org/img:latest", docker=True)


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_create_sandbox_docker_rejects_snapshot_id():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test", "organization_id": "org-1"})
    with pytest.raises(ValueError, match="cannot be combined with 'snapshot_id'"):
        create_sandbox(name="n", sandbox_api=api, snapshot_id="snap-1", docker=True)


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_snapshot_omits_project_id_for_org_scoped_sandbox():
    from lightning_sdk.lightning_cloud.openapi import V1SandboxSnapshot

    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test", "organization_id": "org-1"})
    sb_svc = mock.MagicMock()
    sb_svc.sandboxes_service_create_sandbox_snapshot.return_value = V1SandboxSnapshot(id="snap-1", status="ready")

    sb = SandboxInstance(_v1(id="sb-1", organization_id="org-1"), sandbox_api=api)
    with mock.patch.object(api, "sandboxes", return_value=sb_svc):
        sb.snapshot(wait=False)

    body = sb_svc.sandboxes_service_create_sandbox_snapshot.call_args[0][0]
    assert body.project_id is None


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_snapshot_maps_project_id_required_error():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test"})
    sb_svc = mock.MagicMock()
    exc = ApiException(status=400)
    exc.body = b'{"code":3, "message":"project id is required", "details":[]}'
    sb_svc.sandboxes_service_create_sandbox_snapshot.side_effect = exc

    sb = SandboxInstance(_v1(id="sb-1", organization_id="org-1"), sandbox_api=api)
    with mock.patch.object(api, "sandboxes", return_value=sb_svc), pytest.raises(
        RuntimeError,
        match="Name the teamspace",
    ):
        sb.snapshot(wait=False)


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_snapshot_sends_project_id_from_sandbox_row():
    from lightning_sdk.lightning_cloud.openapi import V1SandboxSnapshot

    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test"})
    sb_svc = mock.MagicMock()
    snap = V1SandboxSnapshot(id="snap-1", project_id="proj-1", status="ready")
    sb_svc.sandboxes_service_create_sandbox_snapshot.return_value = snap

    sb = SandboxInstance(_v1(id="sb-1", organization_id="org-1", project_id="proj-1"), sandbox_api=api)
    with mock.patch.object(api, "sandboxes", return_value=sb_svc):
        info = sb.snapshot(wait=False)

    body = sb_svc.sandboxes_service_create_sandbox_snapshot.call_args[0][0]
    assert body.project_id == "proj-1"
    assert info.id == "snap-1"


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_stop_sends_project_id_from_sandbox_row():
    api = SandboxApi({"api_key": "unit-key", "base_url": "https://unit.test"})
    sb_svc = mock.MagicMock()
    stop_resp = mock.MagicMock(auto_snapshot_id="snap-auto")
    sb_svc.sandboxes_service_stop_sandbox.return_value = stop_resp

    sb = SandboxInstance(_v1(id="sb-1", organization_id="org-1", project_id="proj-on-sandbox"), sandbox_api=api)
    with mock.patch.object(api, "sandboxes", return_value=sb_svc):
        assert sb.stop() == "snap-auto"

    body = sb_svc.sandboxes_service_stop_sandbox.call_args[0][0]
    assert body.project_id == "proj-on-sandbox"


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_client_snapshot_helpers():
    from lightning_sdk.lightning_cloud.openapi import V1ListSandboxSnapshotsResponse, V1SandboxSnapshot

    sdk = Sandbox(SandboxConfig(api_key="unit-key", base_url="https://unit.test"))
    sb_svc = mock.MagicMock()
    snap = V1SandboxSnapshot(id="snap-1", status="ready")
    sb_svc.sandboxes_service_get_sandbox_snapshot.return_value = snap
    sb_svc.sandboxes_service_list_sandbox_snapshots.return_value = V1ListSandboxSnapshotsResponse(snapshots=[snap])

    with mock.patch.object(sdk.api, "sandboxes", return_value=sb_svc):
        assert sdk.get_snapshot("snap-1").id == "snap-1"
        assert sdk.list_snapshots().snapshots[0].id == "snap-1"
        sdk.delete_snapshot("snap-1")

    sb_svc.sandboxes_service_get_sandbox_snapshot.assert_called_once_with("snap-1")
    sb_svc.sandboxes_service_list_sandbox_snapshots.assert_called_once_with()
    sb_svc.sandboxes_service_delete_sandbox_snapshot.assert_called_once_with("snap-1")


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_run_command_string_and_args():
    mock_api = mock.MagicMock()
    mock_api.run_command.return_value = CommandResult(cmd_id="c1", output="hi", exit_code=0)
    sb = SandboxInstance(_v1(id="sb-1", organization_id="org-1"), sandbox_api=mock_api)

    r = sb.run_command("echo", args=["hello", "world"])

    assert r.output == "hi"
    mock_api.run_command.assert_called_once_with(
        "sb-1", command="echo", args=["hello", "world"], organization_id="org-1"
    )


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_run_command_auto_splits_simple_command():
    mock_api = mock.MagicMock()
    mock_api.run_command.return_value = CommandResult(cmd_id="", output="", exit_code=0)
    sb = SandboxInstance(_v1(id="sb-2", organization_id=None), sandbox_api=mock_api)

    sb.run_command("uname -a")

    mock_api.run_command.assert_called_once()
    kwargs = mock_api.run_command.call_args.kwargs
    assert kwargs["command"] == "uname"
    assert kwargs["args"] == ["-a"]


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_run_command_run_command_opts():
    mock_api = mock.MagicMock()
    mock_api.run_command.return_value = CommandResult(cmd_id="d1", output="", exit_code=0)
    sb = SandboxInstance(_v1(id="sb-3", organization_id="o"), sandbox_api=mock_api)

    cmd = sb.run_command(
        RunCommandOpts(
            cmd="sh",
            args=["-c", "echo ok"],
            cwd="/tmp",
            env={"A": "b"},
            detached=True,
        )
    )

    assert isinstance(cmd, Command)
    assert cmd.cmd_id == "d1"
    assert cmd.exit_code is None
    assert cmd.running is True
    mock_api.run_command.assert_called_once_with(
        "sb-3",
        command="sh",
        args=["-c", "echo ok"],
        organization_id="o",
        cwd="/tmp",
        env={"A": "b"},
        detached=True,
    )


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_run_command_non_detached_returns_finished_command():
    mock_api = mock.MagicMock()
    mock_api.run_command.return_value = CommandResult(cmd_id="c1", output="hi", exit_code=0)
    sb = SandboxInstance(_v1(id="sb-nd", organization_id="o"), sandbox_api=mock_api)

    cmd = sb.run_command("echo", args=["hi"])

    assert isinstance(cmd, Command)
    assert cmd.cmd_id == "c1"
    assert cmd.exit_code == 0
    assert cmd.running is False
    assert cmd.output == "hi"


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_command_wait_polls_until_done_for_detached():
    mock_api = mock.MagicMock()
    mock_api.run_command.return_value = CommandResult(cmd_id="c-bg", output="", exit_code=0)
    mock_api.get_command.side_effect = [
        CommandStatus(output="", exit_code=0, running=True),
        CommandStatus(output="done\n", exit_code=7, running=False),
    ]
    sb = SandboxInstance(_v1(id="sb-bg", organization_id="o"), sandbox_api=mock_api)

    cmd = sb.run_command(RunCommandOpts(cmd="sleep", args=["5"], detached=True))
    assert cmd.exit_code is None

    with mock.patch("lightning_sdk.sandbox.base.time.sleep"):
        result = cmd.wait(poll_interval=0.0)

    assert result is cmd
    assert cmd.exit_code == 7
    assert cmd.running is False
    assert cmd.output == "done\n"


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_command_wait_returns_immediately_when_already_finished():
    mock_api = mock.MagicMock()
    mock_api.run_command.return_value = CommandResult(cmd_id="c1", output="hi", exit_code=0)
    sb = SandboxInstance(_v1(id="sb-done", organization_id="o"), sandbox_api=mock_api)

    cmd = sb.run_command("echo", args=["hi"])
    result = cmd.wait()

    assert result is cmd
    mock_api.get_command.assert_not_called()


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_command_kill_calls_kill_command():
    mock_api = mock.MagicMock()
    mock_api.run_command.return_value = CommandResult(cmd_id="c-k", output="", exit_code=0)
    sb = SandboxInstance(_v1(id="sb-k", organization_id="org-k"), sandbox_api=mock_api)

    cmd = sb.run_command(RunCommandOpts(cmd="sleep", args=["100"], detached=True))
    cmd.kill()

    mock_api.kill_command.assert_called_once_with("sb-k", "c-k", "org-k")


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_wait_for_command_polls_until_done():
    mock_api = mock.MagicMock()
    mock_api.get_command.side_effect = [
        CommandStatus(output="", exit_code=0, running=True),
        CommandStatus(output="done\n", exit_code=0, running=False),
    ]
    sb = SandboxInstance(_v1(id="sb-w", organization_id="org-w"), sandbox_api=mock_api)

    with mock.patch("lightning_sdk.sandbox.base.time.sleep"):
        final = sb.wait_for_command("c-1", poll_interval=0.0)

    assert final.running is False
    assert final.output == "done\n"
    assert mock_api.get_command.call_count == 2
    mock_api.get_command.assert_called_with("sb-w", "c-1", "org-w")


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_wait_for_command_times_out():
    mock_api = mock.MagicMock()
    mock_api.get_command.return_value = CommandStatus(output="", exit_code=0, running=True)
    sb = SandboxInstance(_v1(id="sb-t"), sandbox_api=mock_api)

    monotonic_values = iter([0.0, 0.0, 10.0])

    with mock.patch("lightning_sdk.sandbox.base.time.sleep"), mock.patch(
        "lightning_sdk.sandbox.base.time.monotonic",
        side_effect=lambda: next(monotonic_values),
    ), pytest.raises(TimeoutError, match="Timed out"):
        sb.wait_for_command("c-1", timeout=1.0, poll_interval=0.0)


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_read_file_returns_none_on_404():
    mock_api = mock.MagicMock()
    sb_svc = mock.MagicMock()
    mock_api.sandboxes.return_value = sb_svc
    sb_svc.sandboxes_service_get_sandbox_file.side_effect = ApiException(status=404)

    sb = SandboxInstance(_v1(id="sb-4", organization_id="org"), sandbox_api=mock_api)

    assert sb.read_file("/missing") is None


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_stop_swallows_404():
    mock_api = mock.MagicMock()
    sb_svc = mock.MagicMock()
    mock_api.sandboxes.return_value = sb_svc
    sb_svc.sandboxes_service_delete_sandbox.side_effect = ApiException(status=404)

    sb = SandboxInstance(_v1(id="sb-5", organization_id="org"), sandbox_api=mock_api)
    sb.stop()


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_list_builds_result():
    sdk = Sandbox(SandboxConfig(api_key="unit-key", base_url="https://unit.test"))
    sb_svc = mock.MagicMock()

    s1 = _v1(id="a", name="n1", status="running")
    s2 = _v1(id="b", name="n2", status="stopped")
    sb_svc.sandboxes_service_list_sandboxes.return_value = V1ListSandboxesResponse(
        sandboxes=[s1, s2],
        next_page_token="npt",
        previous_page_token="ppt",
        total_size="2",
    )

    with mock.patch.object(sdk.api, "sandboxes", return_value=sb_svc):
        result = sdk.list(page_token="pt", limit=10)

    assert result.total_size == 2
    assert result.next_page_token == "npt"
    assert result.previous_page_token == "ppt"
    assert len(result.sandboxes) == 2
    assert {x.sandbox_id for x in result.sandboxes} == {"a", "b"}
    sb_svc.sandboxes_service_list_sandboxes.assert_called_once_with(page_token="pt", limit=10)


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_list_sandboxes_omits_organization_id_when_not_configured():
    sdk = Sandbox(SandboxConfig(api_key="unit-key", base_url="https://unit.test"))
    sb_svc = mock.MagicMock()
    sb_svc.sandboxes_service_list_sandboxes.return_value = V1ListSandboxesResponse(sandboxes=[])

    with mock.patch.object(sdk.api, "sandboxes", return_value=sb_svc):
        sdk.list()

    sb_svc.sandboxes_service_list_sandboxes.assert_called_once_with()


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_write_files_uses_write_file():
    mock_api = mock.MagicMock()
    sb = SandboxInstance(_v1(id="sb-6"), sandbox_api=mock_api)
    sb.write_file = mock.MagicMock()

    sb.write_files(
        [
            WriteFileParams(path="/a", content="A"),
            WriteFileParams(path="/b", content="B"),
        ]
    )

    assert sb.write_file.call_count == 2
    sb.write_file.assert_any_call("/a", "A")
    sb.write_file.assert_any_call("/b", "B")


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_port_urls_and_get_port_url():
    url = "https://8080-sb-7-s.cloudspaces.litng.ai"
    sb = SandboxInstance(_v1(id="sb-7", ports=["8080"], port_urls={"8080": url}))

    assert sb.port_urls == {"8080": url}
    assert sb.get_port_url(8080) == url
    assert sb.get_port_url("8080") == url


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_instance_get_port_url_raises_for_unexposed_port():
    sb = SandboxInstance(_v1(id="sb-8"))

    assert sb.port_urls == {}
    with pytest.raises(ValueError, match="no URL for port 9000"):
        sb.get_port_url(9000)


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_entry_create_forwards_to_create_sandbox():
    mock_inst = mock.MagicMock()
    with mock.patch("lightning_sdk.sandbox.sandbox.create_sandbox", return_value=mock_inst) as m_create:
        sdk = Sandbox(SandboxConfig(api_key="k", base_url="https://unit.test"))
        out = sdk.create(name="verify")

    assert out is mock_inst
    m_create.assert_called_once()
    assert m_create.call_args.kwargs["name"] == "verify"
    assert m_create.call_args.kwargs["sandbox_api"] is sdk.api


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_create_classmethod_forwards():
    mock_inst = mock.MagicMock()
    cfg = SandboxConfig(api_key="k", base_url="https://unit.test")
    with mock.patch("lightning_sdk.sandbox.sandbox.create_sandbox", return_value=mock_inst) as m_create:
        out = Sandbox.create(config=cfg, name="from-class", spot=True)

    assert out is mock_inst
    m_create.assert_called_once()
    kw = m_create.call_args.kwargs
    assert kw["name"] == "from-class"
    assert kw["spot"] is True
    received = kw["sandbox_api"]
    assert received.config_get("api_key") == "k"
    assert received.config_get("base_url") == "https://unit.test"


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_create_without_config_uses_configured_globals():
    """Sandbox.configure() defaults must reach Sandbox.create() when no config= is passed."""
    import lightning_sdk.sandbox.base as base

    mock_inst = mock.MagicMock()
    snapshot = dict(base._sandbox_config)
    try:
        Sandbox.configure(api_key="configured-key", base_url="https://configured.unit")
        with mock.patch("lightning_sdk.sandbox.sandbox.create_sandbox", return_value=mock_inst) as m_create:
            Sandbox.create(name="from-defaults", instance_type="cpu-1")

        received = m_create.call_args.kwargs["sandbox_api"]
        assert received is base._default_api()
        assert received.config_get("api_key") == "configured-key"
        assert received.config_get("base_url") == "https://configured.unit"
    finally:
        base._sandbox_config.clear()
        base._sandbox_config.update(snapshot)
        base._default_api().reset()


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_client_without_config_uses_configured_globals():
    """Sandbox() (the client) must honor Sandbox.configure() defaults, like Sandbox.create()."""
    import lightning_sdk.sandbox.base as base

    snapshot = dict(base._sandbox_config)
    try:
        Sandbox.configure(api_key="configured-key", base_url="https://configured.unit")
        client = Sandbox()

        assert client.api is base._default_api()
        assert client.api.config_get("api_key") == "configured-key"
        assert client.api.config_get("base_url") == "https://configured.unit"
        assert client.config.api_key == "configured-key"
        assert client.config.base_url == "https://configured.unit"
    finally:
        base._sandbox_config.clear()
        base._sandbox_config.update(snapshot)
        base._default_api().reset()


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_client_with_config_uses_isolated_client():
    """An explicit config gets its own client, not the shared global one."""
    import lightning_sdk.sandbox.base as base

    client = Sandbox(SandboxConfig(api_key="explicit-key", base_url="https://explicit.unit"))
    assert client.api is not base._default_api()
    assert client.api.config_get("api_key") == "explicit-key"


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_create_resolves_teamspace_to_project_id():
    mock_inst = mock.MagicMock()
    cfg = SandboxConfig(api_key="k", base_url="https://unit.test")
    with mock.patch("lightning_sdk.sandbox.sandbox.create_sandbox", return_value=mock_inst) as m_create, mock.patch(
        "lightning_sdk.sandbox.sandbox._resolve_teamspace_id",
        return_value="proj-1",
    ) as m_resolve:
        out = Sandbox.create(config=cfg, name="from-class", teamspace="owner/teamspace")

    assert out is mock_inst
    m_resolve.assert_called_once_with("owner/teamspace", mock.ANY)
    assert m_create.call_args.kwargs["project_id"] == "proj-1"


def _service_account_teamspaces(mocker):
    """A service-account sandbox client whose account is in ecorp/general and other/general."""
    from lightning_sdk.lightning_cloud.openapi import (
        V1ListMembershipsResponse,
        V1ListOrganizationsResponse,
        V1Membership,
        V1Organization,
    )

    memberships = V1ListMembershipsResponse(
        memberships=[
            V1Membership(name="general", display_name="general", owner_id="org-ecorp", project_id="proj-ecorp"),
            V1Membership(name="general", display_name="general", owner_id="org-other", project_id="proj-other"),
            V1Membership(name="research", display_name="Research", owner_id="org-ecorp", project_id="proj-research"),
        ]
    )
    orgs = V1ListOrganizationsResponse(
        organizations=[V1Organization(id="org-ecorp", name="ecorp"), V1Organization(id="org-other", name="other")]
    )
    api_mod = "lightning_sdk.lightning_cloud.openapi.api"
    mocker.patch(
        f"{api_mod}.projects_service_api.ProjectsServiceApi.projects_service_list_memberships",
        new=mock.MagicMock(return_value=memberships, __name__="projects_service_list_memberships"),
    )
    mocker.patch(
        f"{api_mod}.organizations_service_api.OrganizationsServiceApi.organizations_service_list_organizations",
        new=mock.MagicMock(return_value=orgs, __name__="organizations_service_list_organizations"),
    )
    login_lookup = mocker.patch("lightning_sdk.utils.resolve._resolve_teamspace")
    return SandboxApi({"api_key": "lit_sa_test-secret-key", "base_url": "https://unit.test"}), login_lookup


def test_a_service_account_key_resolves_teamspace_names_itself(mocker):
    api, login_lookup = _service_account_teamspaces(mocker)

    assert _resolve_teamspace_id("ecorp/general", api) == "proj-ecorp"
    assert _resolve_teamspace_id("other/general", api) == "proj-other"
    assert _resolve_teamspace_id("Research", api) == "proj-research"
    login_lookup.assert_not_called()


def test_a_service_account_key_refuses_an_ambiguous_or_unknown_teamspace(mocker):
    api, _ = _service_account_teamspaces(mocker)

    with pytest.raises(ValueError, match="more than one teamspace"):
        _resolve_teamspace_id("general", api)
    with pytest.raises(ValueError, match="isn't a member"):
        _resolve_teamspace_id("ecorp/missing", api)
    with pytest.raises(ValueError, match="isn't a member"):
        _resolve_teamspace_id("nobody/general", api)


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_resolve_teamspace_id_accepts_owner_teamspace_name():
    resolved = mock.MagicMock()
    resolved.id = "proj-1"
    with mock.patch("lightning_sdk.utils.resolve._resolve_teamspace", return_value=resolved) as m_resolve:
        assert _resolve_teamspace_id("owner/teamspace") == "proj-1"

    m_resolve.assert_called_once_with("teamspace", org="owner", user=None)


def test_resolve_teamspace_id_falls_back_to_memberships(mocker):
    from lightning_sdk.lightning_cloud.openapi import V1ListMembershipsResponse, V1Membership

    mocker.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
    m_resolve = mocker.patch("lightning_sdk.utils.resolve._resolve_teamspace", side_effect=Exception("fail"))

    membership = V1Membership(
        name="teamspace",
        display_name="teamspace",
        owner_id="owner-id",
        project_id="proj-2",
    )
    list_resp = V1ListMembershipsResponse(memberships=[membership])
    list_mock = mock.MagicMock(return_value=list_resp, __name__="projects_service_list_memberships")
    mocker.patch(
        "lightning_sdk.lightning_cloud.openapi.api.projects_service_api.ProjectsServiceApi"
        ".projects_service_list_memberships",
        new=list_mock,
    )
    assert _resolve_teamspace_id("owner/teamspace") == "proj-2"

    assert m_resolve.call_count == 2
    m_resolve.assert_any_call("teamspace", org="owner", user=None)
    m_resolve.assert_any_call("teamspace", org=None, user="owner")


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_entry_get_and_list_use_sdk_api():
    sdk = Sandbox(SandboxConfig(api_key="k", base_url="https://unit.test"))
    with mock.patch.object(sdk.api, "get_sandbox", return_value=_v1(id="sb-x")) as m_get, mock.patch.object(
        sdk.api,
        "list_sandboxes",
        return_value=V1ListSandboxesResponse(sandboxes=[]),
    ) as m_list:
        out = sdk.get("sb-x")
        sdk.list(limit=3)

    assert out.sandbox_id == "sb-x"
    m_get.assert_called_once_with("sb-x")
    m_list.assert_called_once_with(page_token=None, limit=3, project_id=None)


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_sandbox_list_resolves_teamspace_to_project_id():
    sdk = Sandbox(SandboxConfig(api_key="k", base_url="https://unit.test"))
    with mock.patch.object(
        sdk.api,
        "list_sandboxes",
        return_value=V1ListSandboxesResponse(sandboxes=[]),
    ) as m_list, mock.patch("lightning_sdk.sandbox.sandbox._resolve_teamspace_id", return_value="proj-1") as m_resolve:
        sdk.list(limit=3, teamspace="owner/teamspace")

    m_resolve.assert_called_once_with("owner/teamspace", sdk.api)
    m_list.assert_called_once_with(page_token=None, limit=3, project_id="proj-1")


@mock.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
def test_configure_updates_globals_and_resets_client():
    import lightning_sdk.sandbox.base as base

    snapshot = dict(base._sandbox_config)
    try:
        with mock.patch.object(base, "_api_instance") as mock_api:
            base.configure(api_key="unit-config-key", base_url="https://cfg.unit")
            assert base._sandbox_config.get("api_key") == "unit-config-key"
            assert base._sandbox_config.get("base_url") == "https://cfg.unit"
            mock_api.reset.assert_called_once()
    finally:
        base._sandbox_config.clear()
        base._sandbox_config.update(snapshot)
        base._default_api().reset()
