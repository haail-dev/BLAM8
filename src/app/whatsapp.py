"""WhatsApp message transport. Only the server's connection directory assigns a tenant."""
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
import re
from typing import Annotated
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

MetaId = Annotated[str, Field(pattern=r"^[0-9]{1,30}$")]


class Route(BaseModel):
    """An immutable grant identity. A reconnect must receive a new connection ID."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    tenant_id: UUID
    connection_id: UUID
    waba_id: MetaId
    phone_number_id: MetaId
    active_from: int = Field(ge=0)  # Unix seconds at grant activation.


class Connection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    route: Route
    token: SecretStr = Field(min_length=16, repr=False, exclude=True)
    active: bool = False


# A customer store must query by phone ID across tenants, never take the first row.
Lookup = Callable[[str], Iterable[Connection]]


def resolve(lookup: Lookup, waba_id: str, phone_id: str) -> Connection | None:
    """Require one active owner of the receiving number and an exact account match."""
    candidates = [c for c in lookup(phone_id) if c.active]
    if len(candidates) != 1:
        return None
    connection = candidates[0]
    route = connection.route
    if (route.waba_id, route.phone_number_id) != (waba_id, phone_id):
        return None
    return connection


@dataclass(frozen=True)
class InboundMessage:
    route: Route
    message_id: str = field(repr=False)
    sender: str = field(repr=False)
    timestamp: int


@dataclass(frozen=True)
class InboundText(InboundMessage):
    body: str = field(repr=False)
    reply_to: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class InboundVoice(InboundMessage):
    media_id: str = field(repr=False)
    sha256: str = field(repr=False)


def _objects(value):
    if isinstance(value, list):
        yield from (item for item in value if isinstance(item, dict))


def inbound_messages(payload, lookup: Lookup) -> Iterator[InboundText | InboundVoice]:
    """Route each change in a verified webhook, including mixed-account batches."""
    if not isinstance(payload, dict) or payload.get("object") != "whatsapp_business_account":
        return
    for entry in _objects(payload.get("entry")):
        waba = entry.get("id")
        if not isinstance(waba, str) or not waba:
            continue
        for change in _objects(entry.get("changes")):
            value = change.get("value")
            if change.get("field") != "messages" or not isinstance(value, dict):
                continue
            meta = value.get("metadata")
            if value.get("messaging_product") != "whatsapp" or not isinstance(meta, dict):
                continue
            phone = meta.get("phone_number_id")
            if not isinstance(phone, str) or not phone or not value.get("messages"):
                continue
            connection = resolve(lookup, waba, phone)
            if connection is None:
                continue
            for msg in _objects(value.get("messages")):
                if "group_id" in msg or "group_id" in value:
                    continue
                mid, stamp, sender = msg.get("id"), msg.get("timestamp"), msg.get("from")
                if not (isinstance(mid, str) and re.fullmatch(r"wamid\.[!-~]{1,500}", mid)
                        and isinstance(stamp, str) and re.fullmatch(r"[0-9]{1,11}", stamp)
                        and int(stamp) >= connection.route.active_from
                        and isinstance(sender, str) and re.fullmatch(r"[1-9][0-9]{6,14}", sender)):
                    continue
                identity = connection.route, mid, sender, int(stamp)
                if msg.get("type") == "text" and isinstance(msg.get("text"), dict):
                    body = msg["text"].get("body")
                    if isinstance(body, str) and body.strip():
                        context = msg.get("context")
                        reply = context.get("id") if isinstance(context, dict) else None
                        if reply is not None and (not isinstance(reply, str)
                                or not re.fullmatch(r"wamid\.[!-~]{1,500}", reply)):
                            continue
                        yield InboundText(*identity, body, reply)
                elif msg.get("type") == "audio" and isinstance(msg.get("audio"), dict):
                    audio = msg["audio"]
                    media, digest = audio.get("id"), audio.get("sha256")
                    if (audio.get("voice") is True and isinstance(media, str)
                            and re.fullmatch(r"[0-9]{1,30}", media)
                            and isinstance(digest, str) and len(digest) in (44, 64)
                            and str(audio.get("mime_type")).lower().replace(" ", "")
                            in ("audio/ogg", "audio/ogg;codecs=opus")):
                        yield InboundVoice(*identity, media, digest)


def inbound_texts(payload, lookup: Lookup) -> Iterator[InboundText]:
    return (m for m in inbound_messages(payload, lookup) if isinstance(m, InboundText))


def _post(lookup: Lookup, route: Route, payload: dict, timeout: int) -> httpx.Response | None:
    """Recheck ownership and use the current credential only for this exact grant."""
    connection = resolve(lookup, route.waba_id, route.phone_number_id)
    if connection is None or connection.route != route:
        return None
    return httpx.post(
        f"https://graph.facebook.com/v27.0/{route.phone_number_id}/messages",
        headers={"Authorization": "Bearer " + connection.token.get_secret_value()},
        json={"messaging_product": "whatsapp", **payload},
        timeout=timeout, follow_redirects=False, trust_env=False,
    )


def mark_read_and_typing(lookup: Lookup, message: InboundMessage) -> httpx.Response | None:
    """Acknowledge only the inbound message for which a reply is starting."""
    return _post(lookup, message.route, {
        "status": "read", "message_id": message.message_id, "typing_indicator": {"type": "text"},
    }, timeout=2)


def send_reply(lookup: Lookup, message: InboundMessage, body: str) -> httpx.Response | None:
    return _post(lookup, message.route, {
        "recipient_type": "individual", "to": message.sender, "type": "text",
        "context": {"message_id": message.message_id}, "text": {"preview_url": False, "body": body},
    }, timeout=8)


def send_call_text(lookup: Lookup, route: Route, sender: str, body: str) -> httpx.Response | None:
    """A call ID is not a WhatsApp message ID. Send in the caller's chat."""
    return _post(lookup, route, {
        "recipient_type": "individual", "to": sender, "type": "text",
        "text": {"preview_url": False, "body": body},
    }, timeout=8)
