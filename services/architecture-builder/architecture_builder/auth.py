"""Sign in with GitHub (OAuth authorization code with PKCE) and the sessions that follow.

Sessions live in memory: the token never reaches the browser or a disk, and a restart signs
everyone out.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from urllib.parse import urlencode

from .config import Settings
from .github import GitHubError, exchange_code, fetch_login

SESSION_SECONDS = 8 * 3600
MAX_SESSIONS = 500
MAX_TOKEN_CHARS = 255
MAX_SESSIONS_PER_USER = 3  # so that one account cannot push the others out


@dataclass
class Session:
    login: str
    token: str = field(repr=False)
    expires: float = 0.0
    logos: dict[str, tuple[str, bytes]] = field(default_factory=dict, repr=False)
    diagrams: dict[str, tuple[str, bytes]] = field(default_factory=dict, repr=False)


class Sessions:
    def __init__(self) -> None:
        self._sessions: OrderedDict[str, Session] = OrderedDict()
        self._lock = threading.Lock()

    def create(self, login: str, token: str) -> str:
        key = secrets.token_urlsafe(32)
        now = time.monotonic()
        with self._lock:
            for old in [k for k, s in self._sessions.items() if s.expires < now]:
                del self._sessions[old]
            own = [k for k, s in self._sessions.items() if s.login == login]
            for old in own[: max(0, len(own) - MAX_SESSIONS_PER_USER + 1)]:
                del self._sessions[old]
            self._sessions[key] = Session(login, token, now + SESSION_SECONDS)
            while len(self._sessions) > MAX_SESSIONS:
                self._sessions.popitem(last=False)
        return key

    def get(self, key: str) -> Session | None:
        with self._lock:
            session = self._sessions.get(key)
            if session and session.expires < time.monotonic():
                del self._sessions[key]
                return None
            return session

    def delete(self, key: str) -> None:
        with self._lock:
            self._sessions.pop(key, None)


def token_sign_in(settings: Settings, value: object) -> tuple[str, str]:
    """`(login, token)` of whoever owns a personal access token, or GitHubError. The token goes in
    a header, so printable ASCII only, and nothing is kept unless GitHub accepts it."""
    token = value.strip() if isinstance(value, str) else ""
    if not token or len(token) > MAX_TOKEN_CHARS or not all("!" <= c <= "~" for c in token):
        raise GitHubError("a GitHub token is a single word of letters, digits and symbols")
    try:
        return fetch_login(settings, token), token
    except GitHubError as error:
        if error.status in {401, 403}:
            raise GitHubError("GitHub refused this token", error.status) from None
        raise


def start_sign_in(settings: Settings) -> tuple[str, str]:
    """The GitHub page to send the user to, and what their browser must bring back with them."""
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    query = {
        "client_id": settings.client_id,
        "redirect_uri": f"{settings.public_url}/auth/callback",
        "state": state,
        "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
        "code_challenge_method": "S256",
    }
    if settings.scope:
        query["scope"] = settings.scope
    url = f"{settings.github_url}/login/oauth/authorize?{urlencode(query)}"
    return url, f"{state}.{verifier}"


def finish_sign_in(settings: Settings, pending: str, code: str, state: str) -> tuple[str, str]:
    """`(login, token)`, or a GitHubError."""
    expected, _, verifier = pending.partition(".")
    if not code or not verifier or not secrets.compare_digest(expected.encode(), state.encode()):
        raise GitHubError("this sign-in was not started from this browser, or it expired")
    try:
        token = exchange_code(settings, code, verifier)
        return fetch_login(settings, token), token
    except (ValueError, json.JSONDecodeError):
        raise GitHubError("GitHub sent an unexpected answer") from None
