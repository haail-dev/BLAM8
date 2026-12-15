"""Isolated WhatsApp Cloud API test transport. Start explicitly with --factory."""
import hashlib
import hmac
import json
import logging
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger("uvicorn.error")
PATH = "/webhook/whatsapp"
REPLY = "BLAM8 WhatsApp test received. Two-way messaging is working."


class Pilot(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WHATSAPP_", hide_input_in_errors=True)
    app_secret: SecretStr = Field(min_length=16)
    verify_token: SecretStr = Field(min_length=24)
    access_token: SecretStr = Field(min_length=16)
    waba_id: str = Field(pattern=r"^[0-9]{1,30}$")
    phone_number_id: str = Field(pattern=r"^[0-9]{1,30}$")
    tester: str = Field(pattern=r"^[1-9][0-9]{6,14}$")


def _objects(value):
    if isinstance(value, list):
        yield from (item for item in value if isinstance(item, dict))


def _test_messages(payload, cfg):
    """Only explicit, recent tests from our own device on the configured number."""
    if not isinstance(payload, dict) or payload.get("object") != "whatsapp_business_account":
        return
    for entry in _objects(payload.get("entry")):
        if entry.get("id") != cfg.waba_id:
            continue
        for change in _objects(entry.get("changes")):
            value = change.get("value")
            if change.get("field") != "messages" or not isinstance(value, dict):
                continue
            meta = value.get("metadata")
            if (value.get("messaging_product") != "whatsapp" or not isinstance(meta, dict)
                    or meta.get("phone_number_id") != cfg.phone_number_id):
                continue
            for msg in _objects(value.get("messages")):
                if msg.get("from") != cfg.tester or msg.get("type") != "text":
                    continue
                mid, stamp, text = msg.get("id"), msg.get("timestamp"), msg.get("text")
                body = text.get("body") if isinstance(text, dict) else None
                if (isinstance(mid, str) and re.fullmatch(r"wamid\.[!-~]{1,500}", mid)
                        and isinstance(stamp, str) and re.fullmatch(r"[0-9]{1,11}", stamp)
                        and -60 <= time.time() - int(stamp) <= 900
                        and isinstance(body, str) and body.strip().casefold() == "ping"):
                    yield mid


def _claim(db, mid):
    """Reserve before the network call. No automatic resend after uncertain delivery."""
    digest = hashlib.sha256(mid.encode()).hexdigest()
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS seen (digest TEXT PRIMARY KEY, created INTEGER)")
        conn.execute("DELETE FROM seen WHERE created < unixepoch() - 86400")
        return conn.execute(
            "INSERT OR IGNORE INTO seen SELECT ?, unixepoch() WHERE (SELECT count(*) FROM seen) < 20",
            (digest,),
        ).rowcount == 1


def _reply(cfg, db, mid):
    if not _claim(db, mid):
        return
    try:
        response = httpx.post(
            f"https://graph.facebook.com/v27.0/{cfg.phone_number_id}/messages",
            headers={"Authorization": "Bearer " + cfg.access_token.get_secret_value()},
            json={"messaging_product": "whatsapp", "recipient_type": "individual",
                  "to": cfg.tester, "type": "text", "context": {"message_id": mid},
                  "text": {"preview_url": False, "body": REPLY}},
            timeout=8, follow_redirects=False, trust_env=False,
        )
        if not response.is_success:
            log.warning("WhatsApp test rejected (HTTP %d)", response.status_code)
            return
        receipt = response.json()["messages"][0]["id"]
        if isinstance(receipt, str) and receipt.startswith("wamid."):
            log.info("WhatsApp test accepted by Graph. Check delivery on the test phone.")
            return
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        pass
    log.warning("WhatsApp test delivery uncertain. Check the phone before another ping.")


def create_app():
    """No automatic mount in the customer app, no production database or mailbox jobs."""
    cfg = Pilot()
    db = Path("data/whatsapp-pilot.sqlite3").resolve()
    db.parent.mkdir(parents=True, exist_ok=True)
    app = FastAPI(openapi_url=None)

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
        for mid in set(_test_messages(payload, cfg)):
            tasks.add_task(_reply, cfg, db, mid)
        return PlainTextResponse("OK")

    return app
