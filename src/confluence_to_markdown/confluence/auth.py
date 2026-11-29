"""Authentication handling.

Credentials are read only from environment variables and applied as HTTP Basic
authentication, but only to requests for the Confluence site they were loaded
for. They are never logged, printed, or persisted.
"""

from __future__ import annotations

import os

import requests
from requests.adapters import HTTPAdapter
from requests.auth import HTTPBasicAuth
from urllib3.util.retry import Retry

from confluence_to_markdown.confluence.urls import origin_of
from confluence_to_markdown.errors import AuthError
from confluence_to_markdown.models import Auth

EMAIL_ENV_VAR = "CONFLUENCE_EMAIL"
TOKEN_ENV_VAR = "CONFLUENCE_API_TOKEN"

# A sensible default so credentials are never accidentally leaked via the UA.
USER_AGENT = "confluence-to-markdown"

# Conservative retry policy for transient failures (PRD section 21, stage 3).
_RETRY_STATUSES = (429, 500, 502, 503, 504)
_MAX_RETRIES = 3


def load_auth(env: dict[str, str] | None = None) -> Auth:
    """Load credentials from the environment.

    Raises :class:`AuthError` with a clear message if either variable is missing
    or empty. The error message never includes the token value.
    """
    source = os.environ if env is None else env

    email = (source.get(EMAIL_ENV_VAR) or "").strip()
    token = (source.get(TOKEN_ENV_VAR) or "").strip()

    missing = []
    if not email:
        missing.append(EMAIL_ENV_VAR)
    if not token:
        missing.append(TOKEN_ENV_VAR)

    if missing:
        names = " and ".join(missing)
        raise AuthError(
            f"Missing required environment variable(s): {names}. "
            f"Set {EMAIL_ENV_VAR} to your Confluence account email and "
            f"{TOKEN_ENV_VAR} to a personal API token."
        )

    return Auth(email=email, api_token=token)


def scrubbed_environ() -> dict[str, str]:
    """Return ``os.environ`` without the credential variables.

    Used for child processes, which have no need for the API token.
    """
    return {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in (EMAIL_ENV_VAR, TOKEN_ENV_VAR)
    }


def enable_system_trust_store() -> bool:
    """Make Python's TLS use the operating-system trust store, like ``curl``.

    Uses the ``truststore`` package to consult the native certificate store
    (macOS Keychain, Windows cert store, or the Linux system store), which
    includes CAs added by corporate proxies. TLS verification remains fully
    enabled. Returns ``True`` if the trust store was activated, ``False`` if
    ``truststore`` is not installed.
    """
    try:
        import truststore
    except ImportError:
        return False
    truststore.inject_into_ssl()
    return True


class OriginBoundAuth(HTTPBasicAuth):
    """HTTP Basic auth that is only sent to one origin (scheme, host, port)."""

    def __init__(self, auth: Auth, site_url: str) -> None:
        super().__init__(*auth.as_basic_auth())
        self._origin = origin_of(site_url)

    def __call__(self, r):
        if origin_of(r.url) == self._origin:
            return super().__call__(r)
        return r

    def __repr__(self) -> str:
        return f"OriginBoundAuth(origin={self._origin!r})"


class OriginBoundSession(requests.Session):
    """A session that never re-attaches credentials after a redirect.

    ``requests`` would otherwise consult ``~/.netrc`` for the redirect target
    and could keep the ``Authorization`` header on a scheme downgrade.
    """

    def __init__(self, site_url: str) -> None:
        super().__init__()
        self._origin = origin_of(site_url)

    def rebuild_auth(self, prepared_request, response):
        if origin_of(prepared_request.url) != self._origin:
            prepared_request.headers.pop("Authorization", None)


def build_session(
    auth: Auth, site_url: str, verify: bool | str | None = None
) -> requests.Session:
    """Return a ``requests`` session pre-configured with Basic auth and retries.

    Credentials are bound to the origin of ``site_url``: they are never sent to
    another host, port, or scheme, including via redirects.

    ``verify`` controls TLS certificate verification and is passed through to
    ``requests``:

    * ``None`` (default) uses the system trust store, honouring the standard
      ``REQUESTS_CA_BUNDLE`` / ``CURL_CA_BUNDLE`` environment variables;
    * a path string trusts an additional CA bundle (e.g. a corporate proxy CA);
    * ``False`` disables verification entirely (insecure).
    """
    session = OriginBoundSession(site_url)
    session.auth = OriginBoundAuth(auth, site_url)
    session.headers.update({"User-Agent": USER_AGENT})
    if verify is not None:
        session.verify = verify

    retry = Retry(
        total=_MAX_RETRIES,
        connect=_MAX_RETRIES,
        read=_MAX_RETRIES,
        status=_MAX_RETRIES,
        backoff_factor=0.5,
        status_forcelist=_RETRY_STATUSES,
        allowed_methods=frozenset({"GET"}),
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session
