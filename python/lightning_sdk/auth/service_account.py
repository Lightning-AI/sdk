"""Service-account keys, exchanged for short-lived access tokens.

The key is ``LIGHTNING_API_KEY``, or one a client was given, such as the
sandbox API key.

The key is sent only to the token endpoint. Requests carry the access token it
is exchanged for, which this process reuses until it nears expiry.
"""

import dataclasses
import hashlib
import os
import threading
import time
from typing import Any, Dict, Optional, Tuple

import requests

from lightning_sdk.lightning_cloud import env
from lightning_sdk.lightning_cloud.cli_login import LoginError

KEY_ENV = "LIGHTNING_API_KEY"
# Exchange again with this long left, so no request leaves with a token that
# expires on the way.
_REFRESH_MARGIN = 300.0


class _UnavailableError(LoginError):
    """The exchange didn't get an answer about the key, only about the server."""


PREFIX = "lit_sa_"


@dataclasses.dataclass(frozen=True)
class _Token:
    access_token: str = dataclasses.field(repr=False)
    expires_at: float


_lock = threading.Lock()
# By a digest of the origin and key, so a changed key or URL exchanges again.
_tokens: Dict[str, _Token] = {}


def _reset_after_fork() -> None:
    # A child forked while a thread was exchanging would inherit a held lock.
    global _lock
    _lock = threading.Lock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_reset_after_fork)


def key() -> Optional[str]:
    """The key in ``LIGHTNING_API_KEY``, or None when it is unset or blank.

    Its shape isn't checked: a value that isn't a service-account key is
    refused by the exchange like any invalid credential.
    """
    value = (os.environ.get(KEY_ENV) or "").strip()
    return value or None


def token(rejected: Optional[str] = None) -> Optional[str]:
    """An access token for the key in ``LIGHTNING_API_KEY``, or None without one.

    ``rejected`` is a token the server refused, which forces a new exchange
    unless another thread has already replaced it.
    """
    presented = key()
    if presented is None:
        return None
    return exchanged(presented, _origin(), rejected)


def is_key(value: str) -> bool:
    """Whether ``value`` is a service-account key, which requests can't send as it is."""
    return value.startswith(PREFIX)


def exchanged(presented: str, origin: str, rejected: Optional[str] = None, source: str = KEY_ENV) -> str:
    """An access token for the key ``presented``, exchanged at ``origin``.

    ``rejected`` is as for :func:`token`. ``source`` names where the key came
    from in the errors.
    """
    origin = origin.rstrip("/")
    identity = hashlib.sha256(f"{origin}\0{presented}".encode()).hexdigest()
    with _lock:
        held = _tokens.get(identity)
        if held is not None and _usable(held, rejected):
            return held.access_token
        try:
            access_token, expires_in = _exchange(origin, presented, source)
        except _UnavailableError:
            # An outage says nothing about the key, so a token with time left keeps working.
            if held is not None and rejected is None and held.expires_at > time.time():
                return held.access_token
            raise
        _tokens[identity] = _Token(access_token, time.time() + expires_in)
        return access_token


def _usable(held: _Token, rejected: Optional[str]) -> bool:
    if rejected is not None:
        return held.access_token != rejected
    return held.expires_at - time.time() >= _REFRESH_MARGIN


def _origin() -> str:
    return env.LIGHTNING_CLOUD_URL.rstrip("/")


def _exchange(origin: str, presented: str, source: str) -> Tuple[str, float]:
    try:
        response = requests.post(
            f"{origin}/oidc/token",
            # No client_id: lightning-cli would route this to the browser login,
            # which refuses this grant. The key alone names its account.
            data={"grant_type": "client_credentials", "client_secret": presented},
            headers={"User-Agent": env.USER_AGENT},
            timeout=(env.LIGHTNING_CLOUD_CONNECT_TIMEOUT, env.LIGHTNING_CLOUD_READ_TIMEOUT),
            verify=env.SSL_CA_CERT,
        )
    except requests.RequestException as err:
        raise _UnavailableError(
            f"Couldn't reach {origin} to exchange {source}. Check your connection and try again."
        ) from err
    body = _json(response)
    error = str(body.get("error", ""))
    status = response.status_code
    if status == 200:
        access_token = body.get("access_token")
        expires_in = body.get("expires_in")
        if (
            isinstance(access_token, str)
            and access_token
            and isinstance(expires_in, (int, float))
            and not isinstance(expires_in, bool)
            and expires_in > 0
        ):
            return access_token, float(expires_in)
        raise LoginError(f"Lightning answered the {source} exchange without a usable token.")
    if status == 401 and error == "invalid_client":
        reason = str(body.get("error_description", "")) or "invalid service account key"
        raise LoginError(
            f"Lightning refused the key in {source}: {reason}. "
            f"Use a current key, or unset {source} to use your login."
        )
    if status == 400 and error == "unsupported_grant_type":
        raise LoginError(f"{origin} doesn't accept service-account keys. Unset {source} to use your login.")
    if status >= 500 or status == 429:
        raise _UnavailableError(f"Lightning answered the {source} exchange with {status}. Try again shortly.")
    raise LoginError(f"Lightning answered the {source} exchange with {status} {error}".rstrip() + ".")


def _json(response: requests.Response) -> Dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}
