"""Client device registration, metadata normalization and active socket tracking."""

from __future__ import annotations

import asyncio
from collections import defaultdict

from pydantic import ValidationError

from .repository import ClientDeviceRepository
from .schemas import ClientDeviceResponse, ClientRegisterRequest

MAX_USER_AGENT_LENGTH = 255
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "::ffff:127.0.0.1"})


def _clean_text(value: str | None, max_length: int) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned[:max_length] if cleaned else None


def extract_peer_ip(peer_ip: str | None, forwarded_for: str | None = None) -> str | None:
    """Trust X-Forwarded-For only when the immediate peer is a local reverse proxy."""
    peer = _clean_text(peer_ip, 45)
    if peer in LOOPBACK_HOSTS and isinstance(forwarded_for, str) and forwarded_for.strip():
        first = _clean_text(forwarded_for.split(",")[0], 45)
        if first:
            return first
    return peer


def parse_os_name(user_agent: str | None) -> str | None:
    ua = (user_agent or "").lower()
    if not ua:
        return None
    if "windows" in ua:
        return "Windows"
    if "android" in ua:
        return "Android"
    if "iphone" in ua or "ipad" in ua:
        return "iOS"
    if "mac os x" in ua or "macintosh" in ua:
        return "macOS"
    if "linux" in ua:
        return "Linux"
    return None


def parse_browser_name(user_agent: str | None, client_type: str = "web") -> str | None:
    if client_type == "desktop":
        return "WebView2"
    ua = user_agent or ""
    if not ua:
        return None
    if "Edg/" in ua:
        return "Edge"
    if "Firefox/" in ua:
        return "Firefox"
    if "Chrome/" in ua and "Chromium/" not in ua:
        return "Chrome"
    if "Safari/" in ua and "Chrome/" not in ua:
        return "Safari"
    return None


def default_client_label(client_type: str, browser_name: str | None, os_name: str | None) -> str:
    head = "Desktop App" if client_type == "desktop" else (browser_name or "Browser")
    return f"{head} · {os_name}" if os_name else head


def extract_ip_from_environ(environ: dict) -> str | None:
    peer = environ.get("REMOTE_ADDR")
    if not isinstance(peer, str) or not peer.strip():
        scope = environ.get("asgi.scope")
        if isinstance(scope, dict):
            client = scope.get("client")
            if isinstance(client, (tuple, list)) and client and isinstance(client[0], str):
                peer = client[0]
    return extract_peer_ip(peer if isinstance(peer, str) else None, environ.get("HTTP_X_FORWARDED_FOR"))


def extract_user_agent_from_environ(environ: dict) -> str | None:
    ua = environ.get("HTTP_USER_AGENT")
    if isinstance(ua, str) and ua.strip():
        return ua.strip()[:MAX_USER_AGENT_LENGTH]
    scope = environ.get("asgi.scope")
    if isinstance(scope, dict):
        for raw_key, raw_val in scope.get("headers") or ():
            if raw_key.lower() == b"user-agent":
                return raw_val.decode("latin-1", errors="replace").strip()[:MAX_USER_AGENT_LENGTH] or None
    return None


class ClientDeviceService:
    def __init__(self, repository: ClientDeviceRepository | None = None):
        self._repo = repository if repository is not None else ClientDeviceRepository()
        self._lock = asyncio.Lock()
        self._sid_to_uid: dict[str, str] = {}
        self._uid_to_sids: dict[str, set[str]] = defaultdict(set)
        self._uid_db_locks: dict[str, asyncio.Lock] = {}

    def _uid_db_lock(self, client_uid: str) -> asyncio.Lock:
        lock = self._uid_db_locks.get(client_uid)
        if lock is None:
            lock = asyncio.Lock()
            self._uid_db_locks[client_uid] = lock
        return lock

    async def startup(self) -> None:
        async with self._lock:
            self._sid_to_uid.clear()
            self._uid_to_sids.clear()
            self._uid_db_locks.clear()
        await self._repo.reset_all_inactive()

    async def shutdown(self) -> None:
        async with self._lock:
            self._sid_to_uid.clear()
            self._uid_to_sids.clear()
            self._uid_db_locks.clear()
        await self._repo.reset_all_inactive()

    async def register_client(
        self,
        payload: ClientRegisterRequest,
        *,
        last_ip: str | None = None,
        user_agent: str | None = None,
        is_active: bool | None = None,
    ) -> ClientDeviceResponse | None:
        normalized_uid = payload.client_uid.lower()
        clean_ua = _clean_text(user_agent, MAX_USER_AGENT_LENGTH)
        clean_ip = _clean_text(last_ip, 45)
        os_name = _clean_text(payload.os_name, 64) or parse_os_name(clean_ua)
        browser_name = _clean_text(payload.browser_name, 64) or parse_browser_name(clean_ua, payload.client_type)
        custom_label = _clean_text(payload.label, 100)
        label = custom_label or default_client_label(payload.client_type, browser_name, os_name)
        async with self._uid_db_lock(normalized_uid):
            effective_active = bool(self._uid_to_sids.get(normalized_uid)) if is_active is None else is_active
            return await self._repo.upsert(
                client_uid=normalized_uid,
                client_type=payload.client_type,
                label=label,
                overwrite_label=bool(custom_label),
                os_name=os_name,
                browser_name=browser_name,
                screen_resolution=_clean_text(payload.screen_resolution, 32),
                device_pixel_ratio=(
                    round(payload.device_pixel_ratio, 2) if payload.device_pixel_ratio is not None else None
                ),
                timezone_name=_clean_text(payload.timezone, 64),
                user_agent=clean_ua,
                last_ip=clean_ip,
                is_active=effective_active,
            )

    async def handle_socket_connect(self, sid: str, environ: dict, auth: dict | None) -> ClientDeviceResponse | None:
        if not isinstance(auth, dict) or "client_uid" not in auth:
            return None
        try:
            payload = ClientRegisterRequest.model_validate(auth)
        except ValidationError:
            return None
        normalized_uid = payload.client_uid.lower()
        async with self._lock:
            self._sid_to_uid[sid] = normalized_uid
            self._uid_to_sids[normalized_uid].add(sid)
        return await self.register_client(
            payload,
            last_ip=extract_ip_from_environ(environ),
            user_agent=extract_user_agent_from_environ(environ),
            is_active=None,
        )

    async def handle_socket_disconnect(self, sid: str) -> None:
        uid: str | None = None
        async with self._lock:
            uid = self._sid_to_uid.pop(sid, None)
            if uid is not None:
                sids = self._uid_to_sids.get(uid)
                if sids is not None:
                    sids.discard(sid)
                    if not sids:
                        self._uid_to_sids.pop(uid, None)
        if uid is None:
            return
        async with self._uid_db_lock(uid):
            if not self._uid_to_sids.get(uid):
                await self._repo.mark_inactive(uid)

    async def list_clients(self) -> list[ClientDeviceResponse]:
        return await self._repo.list_all()


client_service = ClientDeviceService()
