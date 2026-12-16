"""Offline checks for the single-device Cloud API pilot."""
from concurrent.futures import ThreadPoolExecutor
import base64
import hashlib
import hmac
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import whatsapp, whatsapp_pilot as wa

TENANT = "00000000-0000-4000-8000-000000000001"
OTHER = "00000000-0000-4000-8000-000000000002"
SECOND_TOKEN = "synthetic-other-token"
SECRET = "synthetic-app-secret"
VERIFY = "synthetic-verification-token"
TOKEN = "synthetic-access-token"
TESTER = "447700900123"


@pytest.fixture
def sent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("INTERNAL_TEST_TENANT_ID", TENANT)
    for key, value in {"APP_SECRET": SECRET, "VERIFY_TOKEN": VERIFY, "ACCESS_TOKEN": TOKEN,
                       "TESTER": TESTER, "WABA_ID": "101", "PHONE_NUMBER_ID": "202"}.items():
        monkeypatch.setenv("WHATSAPP_" + key, value)
    requests = []

    def capture(url, **kwargs):
        requests.append((url, kwargs))
        return httpx.Response(200, json={"messages": [{"id": "wamid.out"}]})

    monkeypatch.setattr(wa.httpx, "post", capture)
    return requests


def event(**overrides):
    msg = {"from": TESTER, "id": "wamid.in", "type": "text", "text": {"body": " PiNg "},
           "timestamp": str(int(time.time()))}
    msg.update(overrides)
    value = {"messaging_product": "whatsapp", "metadata": {"phone_number_id": "202"},
             "messages": [msg]}
    return {"object": "whatsapp_business_account", "entry": [
        {"id": "101", "changes": [{"field": "messages", "value": value}]}]}


def post(client, payload, secret=SECRET):
    raw = payload if isinstance(payload, bytes) else json.dumps(payload, indent=2).encode()
    sig = hmac.digest(secret.encode(), raw, "sha256").hex()
    return client.post(wa.PATH, content=raw, headers={"X-Hub-Signature-256": "sha256=" + sig})


def test_requires_explicit_configuration(sent, monkeypatch):
    monkeypatch.delenv("WHATSAPP_ACCESS_TOKEN")
    with pytest.raises(ValidationError) as error:
        wa.create_app()
    assert SECRET not in str(error.value)


def test_verification(sent):
    client = TestClient(wa.create_app())
    params = {"hub.mode": "subscribe", "hub.verify_token": VERIFY, "hub.challenge": "007"}
    response = client.get(wa.PATH, params=params)
    assert response.status_code == 200 and response.text == "007"
    assert response.headers["cache-control"] == "no-store"
    for key in params:
        assert client.get(wa.PATH, params={**params, key: ""}).status_code == 403
    assert not sent


def test_authenticate_raw_body_before_parsing(sent):
    client = TestClient(wa.create_app())
    assert client.post(wa.PATH, json=event()).status_code == 403
    assert post(client, event(), "wrong").status_code == 403
    assert post(client, b"{", "wrong").status_code == 403
    assert post(client, b"{").status_code == 400
    assert post(client, b"x" * (1024 * 1024 + 1)).status_code == 413
    assert not sent


def test_replay_across_restarts_and_exact_graph_request(sent):
    for _ in range(2):
        assert post(TestClient(wa.create_app()), event()).status_code == 200
    assert len(sent) == 1
    url, kwargs = sent[0]
    assert url == "https://graph.facebook.com/v27.0/202/messages"
    assert kwargs["headers"] == {"Authorization": "Bearer " + TOKEN}
    assert not kwargs["follow_redirects"] and not kwargs["trust_env"]
    assert kwargs["json"] == {
        "messaging_product": "whatsapp", "recipient_type": "individual", "to": TESTER,
        "type": "text", "context": {"message_id": "wamid.in"},
        "text": {"preview_url": False, "body": wa.REPLY},
    }


@pytest.mark.parametrize("overrides", [
    {"from": "447700900124"}, {"from": None}, {"type": "audio"}, {"text": None},
    {"text": {"body": "ordinary enquiry"}}, {"text": {"body": "STOP"}}, {"id": ""},
    {"timestamp": "bad"}, {"timestamp": "1"}, {"timestamp": "99999999999"},
])
def test_non_test_messages_are_ignored(sent, overrides):
    assert post(TestClient(wa.create_app()), event(**overrides)).status_code == 200
    assert not sent


def test_mixed_batch_skips_other_accounts_statuses_and_numbers(sent):
    batch = event()
    entry = batch["entry"][0]
    value = entry["changes"][0]["value"]
    value["messages"].extend([None, *value["messages"], {**value["messages"][0], "id": "wamid.two"}])
    wrong = event(id="wamid.wrong")["entry"][0]
    wrong["changes"][0]["value"]["metadata"]["phone_number_id"] = "303"
    other = event(id="wamid.other")["entry"][0]
    other["id"] = "404"
    batch["entry"][:0] = [None, wrong, other]
    entry["changes"].append({"field": "messages", "value": {
        **value, "messages": [], "statuses": [{"id": "wamid.status"}]}})
    assert post(TestClient(wa.create_app()), batch).status_code == 200
    assert sorted(k["json"]["context"]["message_id"] for _, k in sent) == ["wamid.in", "wamid.two"]


@pytest.mark.parametrize("failure", [401, 429, 500, "timeout", "missing receipt"])
def test_no_blind_retry_or_secret_leak(sent, monkeypatch, caplog, failure):
    def fail(*args, **kwargs):
        sent.append(True)
        if failure == "timeout":
            raise httpx.ReadTimeout(TOKEN)
        if failure == "missing receipt":
            return httpx.Response(200, json={"unexpected": TOKEN})
        return httpx.Response(failure, text=TOKEN)

    monkeypatch.setattr(wa.httpx, "post", fail)
    client = TestClient(wa.create_app())
    for _ in range(2):
        assert post(client, event()).status_code == 200
    assert len(sent) == 1
    assert "WhatsApp test" in caplog.text
    assert TOKEN not in caplog.text and TESTER not in caplog.text


def test_atomic_claim_and_rolling_limit(tmp_path, sent):
    route = wa.Pilot().connection().route
    db = tmp_path / "seen.sqlite3"
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(lambda _: wa._claim(db, route, "wamid.same"), range(8))) == 1
    assert sum(wa._claim(db, route, f"wamid.{i}") for i in range(25)) == 19
    assert b"wamid.same" not in db.read_bytes()


def other_connection(tenant=OTHER, account="303", phone="404"):
    return whatsapp.Connection(
        route=whatsapp.Route(tenant_id=tenant, connection_id="00000000-0000-4000-8000-000000000003",
                             waba_id=account, phone_number_id=phone, active_from=1),
        token=SECOND_TOKEN, active=True,
    )


def directory(*connections):
    return lambda phone: [c for c in connections if c.route.phone_number_id == phone]


def entry_for(connection, **kwargs):
    entry = event(**kwargs)["entry"][0]
    entry["id"] = connection.route.waba_id
    entry["changes"][0]["value"]["metadata"]["phone_number_id"] = connection.route.phone_number_id
    return entry


def test_pilot_must_be_explicitly_bound_to_internal_tenant(sent, monkeypatch):
    monkeypatch.delenv("INTERNAL_TEST_TENANT_ID")
    monkeypatch.setenv("WHATSAPP_TENANT_ID", OTHER)
    with pytest.raises(ValidationError):
        wa.create_app()


def test_signed_mixed_batch_same_person_and_message_id_two_businesses(sent):
    first, second = wa.Pilot().connection(), other_connection()
    lookup = directory(first, second)
    payload = event(tenant_id=OTHER, connection_id=str(second.route.connection_id))
    payload["entry"].append(entry_for(second, tenant_id=TENANT))
    payload["entry"].append(entry_for(first))
    for _ in range(2):
        client = TestClient(wa._build_app(wa.WebhookSettings(), lookup))
        assert post(client, payload).status_code == 200
    assert [(url.split("/")[-2], kwargs["headers"]["Authorization"], kwargs["json"]["to"])
            for url, kwargs in sent] == [
        ("202", "Bearer " + TOKEN, TESTER), ("404", "Bearer " + SECOND_TOKEN, TESTER)]


def test_one_business_can_have_two_lines_with_a_shared_budget(sent, tmp_path):
    first = wa.Pilot().connection()
    second = other_connection(tenant=TENANT, account="101")
    client = TestClient(wa._build_app(wa.WebhookSettings(), directory(first, second)))
    payload = event()
    payload["entry"][0]["changes"] += entry_for(second)["changes"]
    assert post(client, payload).status_code == 200
    assert [url.split("/")[-2] for url, _ in sent] == ["202", "404"]
    db = tmp_path / "data/whatsapp-pilot.sqlite3"
    assert sum(wa._claim(db, second.route, f"wamid.test{i}") for i in range(20)) == 18
    assert wa._claim(db, other_connection().route, "wamid.in")
    assert all(raw.encode() not in db.read_bytes() for raw in (TOKEN, TENANT, TESTER, "wamid.in"))


def test_reject_ambiguous_number_and_mismatched_account(sent):
    first = wa.Pilot().connection()
    collision = other_connection(phone="202")
    for lookup in (directory(first, collision), directory(collision), directory(),
                   directory(first.model_copy(update={"active": False}))):
        assert post(TestClient(wa._build_app(wa.WebhookSettings(), lookup)), event()).status_code == 200
    assert not sent


@pytest.mark.parametrize("change", ["disconnect", "disable", "reassign", "reconnect", "rotate"])
def test_recheck_current_grant_immediately_before_send(sent, change):
    current = wa.Pilot().connection()
    changes = {
        "disconnect": [],
        "disable": [current.model_copy(update={"active": False})],
        "reassign": [other_connection(account="101", phone="202")],
        "reconnect": [current.model_copy(update={
            "route": current.route.model_copy(update={"connection_id": other_connection().route.connection_id})})],
        "rotate": [current.model_copy(update={"token": other_connection().token})],
    }
    results = iter([[current], changes[change]])
    app = wa._build_app(wa.WebhookSettings(), lambda phone: next(results))
    assert post(TestClient(app), event()).status_code == 200
    if change == "rotate":
        assert len(sent) == 1 and sent[0][1]["headers"]["Authorization"] == "Bearer " + SECOND_TOKEN
    else:
        assert not sent


def test_transport_preserves_text_but_pilot_does_not_forward_it(sent):
    conn = wa.Pilot().connection()
    body = "Synthetic question about availability"
    payload = event(text={"body": body}, tenant_id=OTHER)
    message, = whatsapp.inbound_texts(payload, directory(conn))
    assert str(message.route.tenant_id) == TENANT and message.body == body
    assert TESTER not in repr(message) and body not in repr(message)
    assert TOKEN not in repr(conn) and "token" not in conn.model_dump()
    assert post(TestClient(wa.create_app()), payload).status_code == 200
    assert not sent


def test_pilot_disabled_for_launch_database(sent, monkeypatch):
    monkeypatch.setenv("LAUNCH_SCHEMA", "true")
    with pytest.raises(RuntimeError):
        wa.create_app()


def test_delayed_message_from_before_this_grant_is_ignored(sent):
    connection = wa.Pilot().connection()
    start = int(time.time()) - 10
    route = connection.route.model_copy(update={"active_from": start})
    lookup = directory(connection.model_copy(update={"route": route}))
    app = wa._build_app(wa.WebhookSettings(), lookup)
    assert post(TestClient(app), event(timestamp=str(start - 1))).status_code == 200
    assert not sent


def test_pilot_responds_only_as_the_test_business_in_direct_chat(sent):
    client = TestClient(wa.create_app())
    group = event(group_id="group")
    echo = event()
    echo["entry"][0]["changes"][0]["field"] = "smb_message_echoes"
    other_inbox = event()
    other_inbox["entry"][0]["changes"][0]["value"]["metadata"]["phone_number_id"] = TESTER
    for payload in (group, echo, other_inbox):
        assert post(client, payload).status_code == 200
    assert not sent
    assert post(client, event()).status_code == 200
    assert len(sent) == 1
    url, request = sent[0]
    assert url.endswith("/202/messages") and TESTER not in url
    assert request["json"]["to"] == TESTER and request["json"]["text"]["body"] == wa.REPLY
    assert client.post("/messages", json=event()).status_code == 404


def test_hosted_setup_only_exposes_health_until_secrets_are_present(sent, monkeypatch):
    monkeypatch.setenv("WHATSAPP_CLAIMS_URL", "redis://store.invalid:6379")
    for name in ("APP_SECRET", "ACCESS_TOKEN", "VERIFY_TOKEN"):
        monkeypatch.delenv("WHATSAPP_" + name)
    client = TestClient(wa.hosted_app())
    assert client.get("/healthz").json() == {"configured": False}
    assert post(client, event()).status_code == 404
    monkeypatch.setenv("WHATSAPP_APP_SECRET", SECRET)
    with pytest.raises(ValidationError):
        wa.hosted_app()
    assert not sent


def test_hosted_requires_shared_claims_and_fails_closed(sent, monkeypatch):
    monkeypatch.setenv("WHATSAPP_CLAIMS_URL", "")
    with pytest.raises(RuntimeError):
        wa.hosted_app()
    monkeypatch.setenv("WHATSAPP_CLAIMS_URL", "redis://store.invalid:6379")

    def unavailable(route, mid):
        raise wa.HTTPException(503)

    monkeypatch.setattr(wa, "_remote_claims", lambda url: unavailable)
    client = TestClient(wa.hosted_app())
    assert client.get("/healthz").json() == {"configured": True}
    assert post(client, event()).status_code == 503
    assert not sent


def test_hosted_retries_across_instances_share_claims(sent, monkeypatch):
    monkeypatch.setenv("WHATSAPP_CLAIMS_URL", "redis://store.invalid:6379")
    claims = set()

    def reserve(route, mid):
        key = wa._keys(route, mid)
        if key in claims:
            return False
        claims.add(key)
        return True

    monkeypatch.setattr(wa, "_remote_claims", lambda url: reserve)
    for _ in range(2):
        assert post(TestClient(wa.hosted_app()), event()).status_code == 200
    assert len(sent) == 1
    assert all(raw not in repr(claims) for raw in (TENANT, TESTER, TOKEN, "wamid.in"))


@pytest.fixture
def assistant(sent, monkeypatch):
    from app import whatsapp_concierge as chat
    claims = set()
    calls = []
    state = {"left": 5, "signals": [], "steps": [],
             "reply": {"reply": "Synthetic answer.", "offer_signup": False},
             "start": int(time.time()) - 30}
    send_text = httpx.post

    def graph(url, **kwargs):
        if "status" not in kwargs["json"]:
            state["steps"].append("reply")
            return send_text(url, **kwargs)
        state["steps"].append("signal")
        state["signals"].append((url, kwargs))
        result = state.get("signal_result", httpx.Response(200, json={"success": True}))
        if isinstance(result, Exception):
            raise result
        return result

    def claim(route, mid):
        if mid in claims:
            return False
        claims.add(mid)
        return True

    def reserve(command):
        if command == "stop":
            state["left"] = -1
        left = state["left"]
        if left > 0 and command == "ask":
            state["steps"].append("reserve")
            state["left"] -= 1
        return left

    class PublicClient(httpx.Client):
        def post(self, url, **kwargs):
            return ask(self, url, **kwargs)

    def ask(self, url, **kwargs):
        assert not self.follow_redirects and not self.trust_env
        assert url == "https://blam8.com/concierge/ask"
        assert set(kwargs) == {"json"}
        state["steps"].append("ask")
        calls.append(kwargs["json"])
        if isinstance(state["reply"], Exception):
            raise state["reply"]
        return httpx.Response(state.get("status", 200), request=httpx.Request("POST", url),
                              json=state["reply"])

    monkeypatch.setenv("WHATSAPP_CONCIERGE_SINCE", str(state["start"]))
    monkeypatch.setenv("WHATSAPP_CLAIMS_URL", "redis://store.invalid")
    monkeypatch.setattr(wa, "_remote_claims", lambda url: claim)
    monkeypatch.setattr(chat, "allowance", lambda *args: reserve)
    monkeypatch.setattr(httpx, "post", graph)
    monkeypatch.setattr(httpx, "Client", PublicClient)
    client = TestClient(wa.hosted_app())

    def incoming(text, mid, **extra):
        return post(client, event(id="wamid." + str(mid), text={"body": text}, **extra))
    return incoming, state, calls


def test_one_read_and_typing_before_concierge_even_on_replay(assistant, sent):
    incoming, state, calls = assistant
    for _ in range(2):
        incoming("Can you help?", "abc")
    assert state["steps"] == ["reserve", "signal", "ask", "reply"]
    assert state["signals"] == [("https://graph.facebook.com/v27.0/202/messages", {
        "headers": {"Authorization": "Bearer " + TOKEN},
        "json": {"messaging_product": "whatsapp", "status": "read", "message_id": "wamid.abc",
                 "typing_indicator": {"type": "text"}},
        "timeout": 2, "follow_redirects": False, "trust_env": False,
    })]
    assert state["left"] == 4 and len(sent) == len(calls) == 1


@pytest.mark.parametrize("failure", [
    httpx.ReadTimeout(TOKEN), httpx.Response(429, text=TOKEN), httpx.Response(200, text=TOKEN),
    httpx.Response(200, json={"success": False}),
])
def test_indicator_failure_still_answers_once(assistant, sent, caplog, failure):
    incoming, state, calls = assistant
    state["signal_result"] = failure
    incoming("What does it do?", 1)
    assert state["steps"] == ["reserve", "signal", "ask", "reply"]
    assert len(sent) == len(calls) == 1 and state["left"] == 4
    assert "read and typing unconfirmed" in caplog.text
    assert TOKEN not in caplog.text and TESTER not in caplog.text


def test_indicator_rechecks_grant_after_reservation(assistant, sent):
    from app.whatsapp_concierge import PilotChat
    _, state, calls = assistant
    conn = wa.Pilot().connection()
    message, = whatsapp.inbound_texts(event(text={"body": "Hello"}), directory(conn))
    results = iter([[conn], []])
    chat = PilotChat(conn.route, TESTER, state["start"], lambda command: 1)
    chat.respond(lambda phone: next(results), message, wa._reply)
    assert not state["signals"] and not sent and not calls


def test_questions_use_only_public_contract_and_accepted_history(assistant, sent):
    incoming, state, calls = assistant
    for _ in range(2):
        assert incoming("  What can I do?  ", 1, tenant_id=OTHER, history=["fake"]).status_code == 200
    assert calls == [{"question": "What can I do?", "history": []}]
    assert len(sent) == 1 and sent[0][1]["json"]["text"]["body"] == "Synthetic answer."
    incoming("ping", 2)
    incoming("And the cost?", 3)
    assert calls[1] == {"question": "And the cost?", "history": [
        {"role": "user", "content": "What can I do?"},
        {"role": "assistant", "content": "Synthetic answer."}]}
    assert all(item not in repr(calls) for item in (TENANT, OTHER, TESTER, TOKEN, SECRET, "wamid."))
    assert state["left"] == 3
    incoming("RESET", 4)
    incoming("Another question", 5)
    assert calls[-1]["history"] == [] and state["left"] == 2
    assert [data["json"]["message_id"] for _, data in state["signals"]] == [
        "wamid.1", "wamid.3", "wamid.5"]


def test_pilot_cap_and_history(assistant, sent):
    from app.whatsapp_concierge import LIMIT
    incoming, state, calls = assistant
    for i in range(6):
        incoming(f"Question {i}", i)
    assert [len(call["history"]) for call in calls] == [0, 2, 4, 6, 8]
    assert sent[-1][1]["json"]["text"]["body"] == LIMIT
    incoming("reset", 6)
    incoming("more", 7)
    assert sent[-1][1]["json"]["text"]["body"] == LIMIT
    assert state["left"] == 0 and len(calls) == 5
    assert len(state["signals"]) == 5


def test_stop_disables_questions_without_forwarding(assistant, sent):
    incoming, state, calls = assistant
    incoming("stop", 1)
    incoming("question", 2)
    assert not calls and not sent and state["left"] < 0
    assert not state["signals"]


def test_approved_window_direct_text_only(assistant, sent):
    incoming, state, calls = assistant
    for i, extra in enumerate([{"from": "447700900124"}, {"group_id": "group"},
                               {"timestamp": str(state["start"] - 1)}, {"type": "image"}]):
        incoming("question", i, **extra)
    assert not calls and not sent
    incoming("x" * 1001, 4)
    assert not calls and len(sent) == 1 and state["left"] == 5
    assert not state["signals"]


@pytest.mark.parametrize("bad", [
    {"reply": ""}, {"reply": 1}, {"reply": "x" * 1401}, {"reply": '{"ticket": "private"}'},
    {"ticket": {"email": "private"}, "reply": "private"}, {"ticket_status": {"body": "private"}},
    httpx.ReadTimeout("private"), None,
])
def test_never_send_web_cards_or_errors(assistant, sent, caplog, bad):
    incoming, state, calls = assistant
    state["reply"] = bad
    incoming("question", 1)
    state["reply"] = {"reply": "fine"}
    incoming("next", 2)
    assert len(sent) == 2 and "private" not in repr(sent) + caplog.text
    assert calls[1]["history"] == []


def test_failed_delivery_absent_from_history(assistant, sent, monkeypatch):
    incoming, state, calls = assistant
    monkeypatch.setattr(wa, "send_reply", lambda *args: httpx.Response(500))
    incoming("first", 1)
    incoming("next", 2)
    assert calls[1]["history"] == []


def test_no_ai_when_grant_changed(assistant, sent):
    from app.whatsapp_concierge import PilotChat
    conn = wa.Pilot().connection()
    message, = whatsapp.inbound_texts(event(text={"body": "Hi"}), directory(conn))
    chat = PilotChat(conn.route, TESTER, int(time.time()) - 10, lambda cmd: pytest.fail(cmd))
    assert not chat.accepts(whatsapp.InboundText(other_connection().route, "wamid.1",
                                                 TESTER, message.timestamp, "Hi"))
    chat.respond(directory(), message, wa._reply)
    assert not sent


def test_expired_turns_excluded(assistant, monkeypatch):
    from app import whatsapp_concierge
    incoming, state, calls = assistant
    incoming("first", 1)
    monkeypatch.setattr(whatsapp_concierge, "HISTORY_SECONDS", 0)
    incoming("second", 2)
    assert calls[1]["history"] == []


def test_enabling_ai_requires_shared_storage(sent, monkeypatch):
    monkeypatch.setenv("WHATSAPP_CONCIERGE_SINCE", "1")
    with pytest.raises(RuntimeError):
        wa.create_app()


def voice(**changes):
    return dict({"id": "12345", "mime_type": "audio/ogg; codecs=opus", "voice": True,
                 "sha256": base64.b64encode(hashlib.sha256(b"opus").digest()).decode(),
                 "url": "https://untrusted.invalid/not-used"}, **changes)


@pytest.fixture
def media(assistant, monkeypatch):
    from app import whatsapp_voice
    requests = []
    metadata = {"id": "12345", "file_size": 4, "sha256": hashlib.sha256(b"opus").hexdigest(),
                "url": "https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=12345"}

    def fetch(request):
        requests.append(request)
        if request.url.host == "graph.facebook.com":
            return httpx.Response(200, json=metadata)
        return httpx.Response(200, stream=httpx.ByteStream(b"opus"))

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(fetch), **kw))
    monkeypatch.setattr(whatsapp_voice, "_decode", lambda data: "What are your plans?" if data == b"opus" else "")
    return requests, metadata


def test_voice_uses_bound_download_and_shared_history(assistant, sent, media, caplog):
    incoming, state, calls = assistant
    requests, metadata = media
    incoming("I run a small business", 1)
    for _ in range(2):
        incoming("", 2, type="audio", audio=voice())
    assert [str(r.url) for r in requests] == [
        "https://graph.facebook.com/v27.0/12345?phone_number_id=202", metadata["url"]]
    assert all(r.headers["Authorization"] == "Bearer " + TOKEN for r in requests)
    assert calls[1] == {"question": "What are your plans?", "history": [
        {"role": "user", "content": "I run a small business"},
        {"role": "assistant", "content": "Synthetic answer."}]}
    assert state["steps"] == ["reserve", "signal", "ask", "reply"] * 2
    assert state["left"] == 3 and len(sent) == 2
    assert sent[1][1]["json"]["context"] == {"message_id": "wamid.2"}
    assert sent[1][1]["json"]["type"] == "text"
    incoming("How much?", 3)
    assert calls[2]["history"][-2]["content"] == "What are your plans?"
    assert TOKEN not in caplog.text and "What are your plans?" not in caplog.text


@pytest.mark.parametrize("changes", [
    {"voice": False}, {"voice": "true"}, {"mime_type": "audio/mp3"}, {"id": "../1"}, {"sha256": ""},
])
def test_audio_attachment_and_malformed_notes_ignored(assistant, media, sent, changes):
    incoming, state, calls = assistant
    incoming("", 1, type="audio", audio=voice(**changes))
    assert not media[0] and not calls and not sent and state["left"] == 5


def test_no_media_fetch_for_wrong_sender_group_expired_or_stopped(assistant, sent, media):
    incoming, state, calls = assistant
    for i, changes in enumerate([{"from": "447700900124"}, {"group_id": "group"}, {"timestamp": "1"}]):
        incoming("", i, type="audio", audio=voice(), **changes)
    incoming("stop", 4)
    incoming("", 5, type="audio", audio=voice())
    assert not media[0] and not sent and not calls


def test_exhausted_budget_never_downloads_voice(assistant, media, sent):
    incoming, state, calls = assistant
    state["left"] = 0
    incoming("", 1, type="audio", audio=voice())
    assert not media[0] and not calls and len(sent) == 1 and not state["signals"]


@pytest.mark.parametrize("changes", [
    {"url": "https://lookaside.fbsbx.com.evil.invalid/whatsapp_business/attachments/"},
    {"url": "http://lookaside.fbsbx.com/whatsapp_business/attachments/"},
    {"url": "https://lookaside.fbsbx.com:8080/whatsapp_business/attachments/"},
    {"id": "567"}, {"file_size": 1024 * 1024 + 1}, {"file_size": -1},
])
def test_invalid_media_never_forwards_token(assistant, media, sent, changes):
    incoming, state, calls = assistant
    requests, meta = media
    meta.update(changes)
    incoming("", 1, type="audio", audio=voice())
    assert len(requests) == 1 and not calls and len(sent) == 1
    assert state["left"] == 5 and not state["signals"]


@pytest.mark.parametrize("failure", ["small", "large", "media hash", "webhook hash", "decoder", "blank"])
def test_voice_failure_preserves_ai_allowance(assistant, media, sent, monkeypatch, failure):
    from app import whatsapp_voice
    incoming, state, calls = assistant
    requests, meta = media
    audio = voice()
    if failure == "small":
        meta["file_size"] = 3
    elif failure == "large":
        meta["file_size"] = 5
    elif failure == "media hash":
        meta["sha256"] = "a" * 64
    elif failure == "webhook hash":
        audio["sha256"] = "a" * 64
    else:
        def decode(_):
            if failure == "decoder":
                raise OSError("unavailable")
            return ""
        monkeypatch.setattr(whatsapp_voice, "_decode", decode)
    incoming("", 1, type="audio", audio=audio)
    assert len(requests) == 2 and not calls and len(sent) == 1
    assert not state["signals"] and state["left"] == 5
