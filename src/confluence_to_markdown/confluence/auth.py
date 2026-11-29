"""Authentication handling.

The email comes from an environment variable; the token from an environment
variable, a user-owned file, a user-supplied command, or a hidden prompt. They
are applied as HTTP Basic authentication, but only to requests for the
Confluence site they were loaded for. The tool never logs, prints, or writes
them; a file or vault you choose may persist the token.
"""

from __future__ import annotations

import getpass
import os
import shlex
import stat
import subprocess
import sys

import requests
from requests.adapters import HTTPAdapter
from requests.auth import HTTPBasicAuth
from urllib3.util.retry import Retry

from confluence_to_markdown.confluence.urls import origin_of
from confluence_to_markdown.errors import AuthError
from confluence_to_markdown.models import Auth

EMAIL_ENV_VAR = "CONFLUENCE_EMAIL"
TOKEN_ENV_VAR = "CONFLUENCE_API_TOKEN"
TOKEN_FILE_ENV_VAR = "CONFLUENCE_API_TOKEN_FILE"
COMMAND_ENV_VAR = "CONFLUENCE_CREDENTIAL_COMMAND"
_COMMAND_TIMEOUT_SECONDS = 30
_MAX_TOKEN_BYTES = 8192

# A sensible default so credentials are never accidentally leaked via the UA.
USER_AGENT = "confluence-to-markdown"

# Conservative retry policy for transient failures (PRD section 21, stage 3).
_RETRY_STATUSES = (429, 500, 502, 503, 504)
_MAX_RETRIES = 3


def _read_token_file(path: str) -> str:
    """Read a token from a file the user controls.

    On POSIX the file must be a regular file owned by the current user with no
    group/world access, and symlinks are refused. Windows ACLs are not checked.
    """
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise AuthError(
            f"Cannot read {TOKEN_FILE_ENV_VAR} ({path}): {exc.strerror}."
        ) from None
    with os.fdopen(fd, "rb") as fh:
        st = os.fstat(fh.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise AuthError(f"{TOKEN_FILE_ENV_VAR} ({path}) is not a regular file.")
        if os.name == "posix":
            if st.st_uid != os.getuid():
                raise AuthError(f"{TOKEN_FILE_ENV_VAR} ({path}) is not owned by you.")
            if st.st_mode & 0o077:
                raise AuthError(
                    f"{TOKEN_FILE_ENV_VAR} ({path}) is accessible by other users. "
                    f"Run: chmod 600 {path}"
                )
        data = fh.read(_MAX_TOKEN_BYTES + 1)
    if len(data) > _MAX_TOKEN_BYTES:
        raise AuthError(f"{TOKEN_FILE_ENV_VAR} ({path}) is too large for a token.")
    token = data.decode("utf-8", "replace").strip()
    if not token:
        raise AuthError(f"{TOKEN_FILE_ENV_VAR} ({path}) is empty.")
    return token


def _split_command(command: str) -> list[str]:
    """Split ``command`` into argv without invoking a shell (Windows-safe)."""
    posix = os.name == "posix"
    parts = shlex.split(command, posix=posix)
    if not posix:
        parts = [
            p[1:-1] if len(p) > 1 and p[0] == p[-1] and p[0] in "\"'" else p
            for p in parts
        ]
    return parts


def _run_credential_command(command: str) -> str:
    argv = _split_command(command)
    if not argv:
        raise AuthError(f"{COMMAND_ENV_VAR} is empty.")
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            timeout=_COMMAND_TIMEOUT_SECONDS,
            stdin=subprocess.DEVNULL,
            shell=False,
            check=False,
        )
    except FileNotFoundError:
        raise AuthError(f"{COMMAND_ENV_VAR}: command not found: {argv[0]}") from None
    except subprocess.TimeoutExpired:
        raise AuthError(
            f"{COMMAND_ENV_VAR} did not finish within "
            f"{_COMMAND_TIMEOUT_SECONDS} seconds (is the vault locked?)."
        ) from None
    except OSError as exc:
        raise AuthError(f"{COMMAND_ENV_VAR} could not run: {exc.strerror}.") from None
    if proc.returncode != 0:
        raise AuthError(
            f"{COMMAND_ENV_VAR} ({argv[0]}) failed with exit code "
            f"{proc.returncode} (is the vault locked or signed out?)."
        )
    if len(proc.stdout) > _MAX_TOKEN_BYTES:
        raise AuthError(f"{COMMAND_ENV_VAR} printed too much output for a token.")
    token = proc.stdout.decode("utf-8", "replace").strip()
    if not token:
        raise AuthError(f"{COMMAND_ENV_VAR} ({argv[0]}) printed no token.")
    return token


def _prompt_token() -> str | None:
    """Ask for the token on an interactive terminal only; never read a pipe."""
    if not (sys.stdin.isatty() and sys.stderr.isatty()):
        return None
    return getpass.getpass("Confluence API token (input hidden): ", stream=sys.stderr)


def load_auth(env: dict[str, str] | None = None) -> Auth:
    """Load credentials.

    The email comes from ``CONFLUENCE_EMAIL``. The token comes from the first
    of: ``CONFLUENCE_API_TOKEN``, ``CONFLUENCE_API_TOKEN_FILE``,
    ``CONFLUENCE_CREDENTIAL_COMMAND``, or a hidden prompt on a terminal. A
    configured source that fails is an error, not a reason to try the next one.
    The chosen source (never the value) is reported on stderr.
    """
    source = os.environ if env is None else env

    email = (source.get(EMAIL_ENV_VAR) or "").strip()
    if not email:
        raise AuthError(
            f"Missing {EMAIL_ENV_VAR}: set it to your Atlassian account email. "
            f"The token comes from {TOKEN_ENV_VAR}, {TOKEN_FILE_ENV_VAR}, "
            f"{COMMAND_ENV_VAR}, or a prompt. See the Credentials section of "
            "the README."
        )

    token = (source.get(TOKEN_ENV_VAR) or "").strip()
    origin = TOKEN_ENV_VAR
    if not token:
        path = (source.get(TOKEN_FILE_ENV_VAR) or "").strip()
        command = (source.get(COMMAND_ENV_VAR) or "").strip()
        if path:
            token, origin = _read_token_file(path), TOKEN_FILE_ENV_VAR
        elif command:
            token, origin = _run_credential_command(command), COMMAND_ENV_VAR
        else:
            token, origin = (_prompt_token() or "").strip(), "prompt"
    if not token:
        raise AuthError(
            f"Missing API token. Set {TOKEN_ENV_VAR}, {TOKEN_FILE_ENV_VAR} or "
            f"{COMMAND_ENV_VAR}, or run in a terminal to be prompted. "
            "See the Credentials section of the README."
        )

    print(f"Using Confluence API token from {origin}.", file=sys.stderr)
    return Auth(email=email, api_token=token)


def scrubbed_environ() -> dict[str, str]:
    """Return ``os.environ`` without the credential variables.

    Used for child processes, which have no need for the API token.
    """
    return {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        not in (EMAIL_ENV_VAR, TOKEN_ENV_VAR, TOKEN_FILE_ENV_VAR, COMMAND_ENV_VAR)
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
