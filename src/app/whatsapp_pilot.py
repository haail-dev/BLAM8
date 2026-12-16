"""Isolated WhatsApp Cloud API test transport. Start explicitly with --factory."""
import hashlib
import hmac
import json
import logging
import os
import re
import sqlite3
import time
from contextlib import asynccontextmanager, closing
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse
from starlette.concurrency import run_in_threadpool
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.whatsapp import (Connection, InboundMessage, InboundText, Lookup, MetaId, Route,
                          inbound_messages, send_reply)

log = logging.getLogger("uvicorn.error")
PATH = "/webhook/whatsapp"
REPLY = "BLAM8 WhatsApp test received. Two-way messaging is working."


class WebhookSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WHATSAPP_", hide_input_in_errors=True)
    app_secret: SecretStr = Field(min_length=16)
    verify_token: SecretStr = Field(min_length=24)
    tester: str = Field(pattern=r"^[1-9][0-9]{6,14}$")


class Pilot(WebhookSettings):
    tenant_id: UUID = Field(validation_alias="INTERNAL_TEST_TENANT_ID")
    launch_schema: bool = Field(default=False, validation_alias="LAUNCH_SCHEMA")
    concierge_since: int | None = Field(default=None, gt=0)
    calls_since: int | None = Field(default=None, gt=0)
    private_demo_since: int = Field(default=0, ge=0)
    live_probe: bool = False
    live_probe_revision: int = Field(default=1, ge=1, le=2)
    live_api_key: SecretStr | None = Field(default=None, min_length=16)
    access_token: SecretStr = Field(min_length=16)
    waba_id: MetaId
    phone_number_id: MetaId

    def connection(self) -> Connection:
        # Stable identity only for the single, fixed test grant across process restarts.
        key = f"blam8:whatsapp:pilot:{self.tenant_id}:{self.waba_id}:{self.phone_number_id}"
        route = Route(tenant_id=self.tenant_id, connection_id=uuid5(NAMESPACE_URL, key),
                      waba_id=self.waba_id, phone_number_id=self.phone_number_id, active_from=0)
        return Connection(route=route, token=self.access_token, active=True)


def _keys(route: Route, mid: str):
    scope = hashlib.sha256(route.tenant_id.bytes).hexdigest()
    digest = hashlib.sha256(f"{scope}:{route.phone_number_id}:{mid}".encode()).hexdigest()
    return scope, digest


def _claim(db, route: Route, mid: str) -> bool:
    """Deduplicate per receiving line and limit attempts across a tenant's lines."""
    scope, digest = _keys(route, mid)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS claims "
                     "(digest TEXT PRIMARY KEY, scope TEXT NOT NULL, created INTEGER NOT NULL)")
        conn.execute("DELETE FROM claims WHERE created < unixepoch() - 86400")
        return conn.execute(
            "INSERT OR IGNORE INTO claims SELECT ?, ?, unixepoch() "
            "WHERE (SELECT count(*) FROM claims WHERE scope = ?) < 20",
            (digest, scope, scope),
        ).rowcount == 1


# A single server-side operation protects against simultaneous webhook retries.
_RESERVE = """
local now = tonumber(redis.call('TIME')[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - 86400)
if ARGV[2] ~= 'demo' and redis.call('ZCARD', KEYS[1]) >= 20 then return 0 end
local added = redis.call('ZADD', KEYS[1], 'NX', now, ARGV[1])
if added == 1 then redis.call('EXPIRE', KEYS[1], 86401) end
return added
"""


def _remote_claims(url, *, demo=False):
    from redis import Redis
    from redis.exceptions import RedisError

    client = Redis.from_url(url, socket_connect_timeout=3, socket_timeout=3)

    def claim(route, mid):
        scope, digest = _keys(route, mid)
        try:
            return client.eval(_RESERVE, 1, "wa:pilot:" + scope, digest, "demo" if demo else "pilot") == 1
        except RedisError:
            log.warning("WhatsApp test claim store unavailable")
            raise HTTPException(503) from None

    return claim


def _reply(lookup: Lookup, message: InboundMessage, body: str = REPLY):
    try:
        response = send_reply(lookup, message, body)
        if response is None:
            log.warning("WhatsApp test stopped because the connection changed.")
            return
        if not response.is_success:
            log.warning("WhatsApp test rejected (HTTP %d)", response.status_code)
            return
        receipt = response.json()["messages"][0]["id"]
        if isinstance(receipt, str) and receipt.startswith("wamid."):
            log.info("WhatsApp test accepted by Graph. Check delivery on the test phone.")
            return True
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        pass
    log.warning("WhatsApp test delivery uncertain. Check the phone before another ping.")


def create_app(*, receipt_factory=None):
    """No automatic mount in the customer app, no production database or mailbox jobs."""
    cfg = Pilot()
    if cfg.launch_schema or not cfg.tenant_id.int:
        raise RuntimeError("WhatsApp pilot requires an internal test tenant outside the launch schema")
    connection = cfg.connection()

    def lookup(phone: str):
        return (connection,) if phone == connection.route.phone_number_id else ()

    if cfg.private_demo_since:
        # This entry point never grants operator or CRM access, including on restart.
        if receipt_factory is not None or not cfg.live_api_key:
            raise RuntimeError("Private demo requires the isolated public assistant and live audio")
        from app.whatsapp_calls import IncomingCalls
        from app.whatsapp_concierge import PilotChat, demo_access
        store = os.getenv("WHATSAPP_CLAIMS_URL")
        if not store:
            raise RuntimeError("Private demo requires shared duplicate protection")
        route = connection.route
        scope, _ = _keys(route, "")
        start = cfg.private_demo_since
        chat = PilotChat(route, cfg.tester, start, demo_access(store, scope), demo=True)
        calls = IncomingCalls(route, cfg.tester, start, lookup, demo_access(store, scope, calls=True),
                              cfg.live_api_key, demo=True)
        chat.check()
        calls.check()
        return _build_app(cfg, lookup, chat, calls)

    receipts = receipt_factory(cfg, lookup) if receipt_factory else None
    chat = None
    if cfg.concierge_since:
        from app.whatsapp_concierge import PilotChat, allowance
        url = os.getenv("WHATSAPP_CLAIMS_URL")
        if not url:
            raise RuntimeError("WhatsApp Concierge requires the shared pilot store")
        scope, _ = _keys(connection.route, "")
        chat = PilotChat(connection.route, cfg.tester, cfg.concierge_since,
                         allowance(url, scope, cfg.concierge_since))
        chat.check()
    calls = None
    if cfg.calls_since and not cfg.live_api_key:
        log.info("WhatsApp test calls disabled, dedicated live key missing")
    if cfg.calls_since and cfg.live_api_key:
        from app.whatsapp_calls import IncomingCalls
        from app.whatsapp_concierge import allowance
        store = os.environ["WHATSAPP_CLAIMS_URL"]
        scope, _ = _keys(connection.route, "")
        calls = IncomingCalls(connection.route, cfg.tester, cfg.calls_since, lookup,
                              allowance(store, scope, cfg.calls_since, calls=True), cfg.live_api_key,
                              receipts=receipts)
        calls.check()
    return _build_app(cfg, lookup, chat, calls, receipts=receipts)


def hosted_app():
    """Serve only health checks during initial provisioning, never unsigned events."""
    url = os.environ["WHATSAPP_CLAIMS_URL"]
    if not any(os.getenv(key) for key in (
        "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_APP_SECRET"
    )):
        return _server(ready=False)
    if not url:
        raise RuntimeError("Hosted pilot requires a claim store")
    return create_app()


def _server(*, ready, lifespan=None):
    app = FastAPI(openapi_url=None, lifespan=lifespan)

    @app.get("/healthz")
    async def health():
        return {"configured": ready}

    return app


def _build_app(cfg: WebhookSettings, lookup: Lookup, chat=None, calls=None, *, receipts=None):
    url = os.getenv("WHATSAPP_CLAIMS_URL")
    demo = bool(getattr(cfg, "private_demo_since", None))
    if demo and not url:
        raise RuntimeError("Private demo requires shared duplicate protection")
    if url:
        claim = _remote_claims(url, demo=True) if demo else _remote_claims(url)
    else:
        db = Path("data/whatsapp-pilot.sqlite3").resolve()
        db.parent.mkdir(parents=True, exist_ok=True)

        def claim(route, mid):
            return _claim(db, route, mid)

    @asynccontextmanager
    async def lifespan(_):
        if calls and not demo and getattr(cfg, "live_probe", False):
            from app.whatsapp_live import startup_probe
            await startup_probe(calls.live_key, calls.reserve, cfg.live_probe_revision)
        yield

    app = _server(ready=True, lifespan=lifespan)

    @app.get(PATH)
    async def verify(request: Request):
        query = request.query_params
        token = query.get("hub.verify_token", "").encode()
        challenge = query.get("hub.challenge", "")
        if (query.get("hub.mode") != "subscribe" or not re.fullmatch(r"[0-9]{1,64}", challenge)
                or not hmac.compare_digest(token, cfg.verify_token.get_secret_value().encode())):
            raise HTTPException(403)
        return PlainTextResponse(challenge, headers={"Cache-Control": "no-store"})

    @app.post(PATH)
    async def receive(request: Request, tasks: BackgroundTasks):
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 1024 * 1024:
                raise HTTPException(413)
            raw.extend(chunk)
        digest = hmac.digest(cfg.app_secret.get_secret_value().encode(), raw, "sha256")
        signature = request.headers.get("x-hub-signature-256", "").encode()
        if not hmac.compare_digest(signature, b"sha256=" + digest.hex().encode()):
            raise HTTPException(403)
        try:
            payload = json.loads(raw)
        except (ValueError, RecursionError):
            raise HTTPException(400) from None
        if calls:
            await calls.receive(payload, claim)
        seen = set()
        for message in inbound_messages(payload, lookup):
            key = (message.route, message.message_id)
            ping = isinstance(message, InboundText) and message.body.strip().casefold() == "ping"
            if (receipts and message.sender == cfg.tester and isinstance(message, InboundText)
                    and -60 <= time.time() - message.timestamp <= 900):
                try:
                    if await run_in_threadpool(receipts.accept_reply, message):
                        continue
                except Exception:
                    log.warning("WhatsApp call reply review unavailable")
                    raise HTTPException(503) from None
            if (message.sender == cfg.tester and (ping or (chat and chat.accepts(message)))
                    and -60 <= time.time() - message.timestamp <= 900 and key not in seen):
                seen.add(key)
                if await run_in_threadpool(claim, message.route, message.message_id):
                    if ping:
                        tasks.add_task(_reply, lookup, message)
                    else:
                        tasks.add_task(chat.respond, lookup, message, _reply)
        return PlainTextResponse("OK")

    return app
