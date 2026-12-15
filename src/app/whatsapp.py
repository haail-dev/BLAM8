"""WhatsApp text transport. Only the server's connection directory assigns a tenant."""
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
class InboundText:
    route: Route
    message_id: str = field(repr=False)
    sender: str = field(repr=False)
    timestamp: int
    body: str = field(repr=False)


def _objects(value):
    if isinstance(value, list):
        yield from (item for item in value if isinstance(item, dict))


def inbound_texts(payload, lookup: Lookup) -> Iterator[InboundText]:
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
                if msg.get("type") != "text" or "group_id" in msg or "group_id" in value:
                    continue
                mid, stamp, sender = msg.get("id"), msg.get("timestamp"), msg.get("from")
                text = msg.get("text")
                body = text.get("body") if isinstance(text, dict) else None
                if (isinstance(mid, str) and re.fullmatch(r"wamid\.[!-~]{1,500}", mid)
                        and isinstance(stamp, str) and re.fullmatch(r"[0-9]{1,11}", stamp)
                        and int(stamp) >= connection.route.active_from
                        and isinstance(sender, str) and re.fullmatch(r"[1-9][0-9]{6,14}", sender)
                        and isinstance(body, str) and body.strip()):
                    yield InboundText(connection.route, mid, sender, int(stamp), body)


def _post(lookup: Lookup, message: InboundText, payload: dict, timeout: int) -> httpx.Response | None:
    """Recheck ownership and use the current credential only for this exact grant."""
    route = message.route
    connection = resolve(lookup, route.waba_id, route.phone_number_id)
    if connection is None or connection.route != route:
        return None
    return httpx.post(
        f"https://graph.facebook.com/v27.0/{route.phone_number_id}/messages",
        headers={"Authorization": "Bearer " + connection.token.get_secret_value()},
        json={"messaging_product": "whatsapp", **payload},
        timeout=timeout, follow_redirects=False, trust_env=False,
    )


def mark_read_and_typing(lookup: Lookup, message: InboundText) -> httpx.Response | None:
    """Acknowledge only the inbound message for which a reply is starting."""
    return _post(lookup, message, {
        "status": "read", "message_id": message.message_id, "typing_indicator": {"type": "text"},
    }, timeout=2)


def send_reply(lookup: Lookup, message: InboundText, body: str) -> httpx.Response | None:
    return _post(lookup, message, {
        "recipient_type": "individual", "to": message.sender, "type": "text",
        "context": {"message_id": message.message_id}, "text": {"preview_url": False, "body": body},
    }, timeout=8)
