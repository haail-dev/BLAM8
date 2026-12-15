"""Offline checks for the single-device Cloud API pilot."""
from concurrent.futures import ThreadPoolExecutor
import hmac
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import whatsapp_pilot as wa

SECRET = "synthetic-app-secret"
VERIFY = "synthetic-verification-token"
TOKEN = "synthetic-access-token"
TESTER = "447700900123"


@pytest.fixture
def sent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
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


def test_atomic_claim_and_rolling_limit(tmp_path):
    db = tmp_path / "seen.sqlite3"
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(lambda _: wa._claim(db, "wamid.same"), range(8))) == 1
    assert sum(wa._claim(db, f"wamid.{i}") for i in range(25)) == 19
    assert b"wamid.same" not in db.read_bytes()
