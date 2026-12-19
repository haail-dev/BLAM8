"""Existing businesses can read a website without restarting the setup journey."""

import pytest
from fastapi import HTTPException

from app import db, kb_website, knowledge_review, onboarding
from app.main import app
from app.security import require_csrf
from tests.knowledge_review_fixture import review_store
from tests.test_onboarding_knowledge import client, store, _app_page_env

ROOT = "https://example.invalid/"
READ = "/app/knowledge/website"
PAGE = "/app/knowledge"
ENTRY = {"label": "Arrival", "content": "Please arrive ten minutes early."}
MANIFEST = [{"url": ROOT, "available_hash": "abc", "status": "read", "omitted_chars": 0}]


@pytest.fixture
def reader(client, store, review_store, monkeypatch):
    _app_page_env(monkeypatch)
    monkeypatch.setattr(db, "get_member", lambda *a, **k: None)
    monkeypatch.setattr(db, "get_tenant", lambda *a, **k: {"name": "Example"})
    monkeypatch.setattr(db, "knowledge_source_texts", lambda *a, **k: [])
    monkeypatch.setattr(db, "get_tenant_config", lambda *a, **k: {"website": ROOT})
    monkeypatch.setattr(onboarding.settings, "knowledge_source_review_enabled", False)
    monkeypatch.setattr(onboarding.fairuse, "onboarding_allowed", lambda *a, **k: True)
    calls = []

    async def build(tenant, url, **kwargs):
        calls.append((tenant, url))
        return {"site": ROOT, "entries": [ENTRY], "capture_manifest": MANIFEST}

    monkeypatch.setattr(kb_website, "build", build)
    return calls


def test_stage_resume_review_and_return(client, reader, store, review_store, monkeypatch):
    page = client.get(PAGE).text
    assert 'action="/app/knowledge/website"' in page and "Read my website" in page
    assert ROOT in page and not reader
    for option in ("url", "text", "upload"):
        assert f'action="/app/knowledge/{option}"' in page
    response = client.post(READ, data={"url": ROOT, "return_to": "//elsewhere.invalid"}, follow_redirects=False)
    row, = review_store.rows
    link = "/onboarding/knowledge/review/" + row["id"]
    assert response.status_code == 303 and response.headers["location"] == link
    assert row["state"] == "pending" and row["payload"]["return_to"] == PAGE
    assert row["payload"]["capture_manifest"] == MANIFEST and not store
    pending = client.get(PAGE).text
    assert link in pending and "Review 1 draft" in pending and 'action="/app/knowledge/website"' not in pending
    client.post(READ, data={"url": ROOT}, follow_redirects=False)
    assert reader == [("t1", ROOT)] and len(review_store.rows) == 1
    review = client.get(link)
    assert review.status_code == 200 and ENTRY["content"] in review.text
    assert 'href="/app/knowledge"' in review.text
    version = review_store.load("t1")["version"]
    decision = "action_" + row["payload"]["entries"][0]["id"]
    result = client.post(link, data={"operation": "preview", "version": version, decision: "keep"})
    assert result.status_code == 200 and "Check complete" in result.text and not store
    seen = []
    async def admit(tenant, batch, context, form, **kwargs):
        notes, _ = knowledge_review.plan(context, batch, form)
        seen.extend(notes)
        return len(notes)
    monkeypatch.setattr(knowledge_review, "admit", admit)
    from app import setup_held
    monkeypatch.setattr(setup_held, "mark_used", lambda *a, **k: None)
    result = client.post(link, data={"version": review_store.load("t1")["version"], decision: "keep"},
                         headers={"accept": "application/json"})
    assert result.json()["return_to"] == PAGE and seen[0]["content"] == ENTRY["content"] + "\n\nSource evidence:\n- Website: " + ROOT


def test_permissions_rechecked_on_review(client, reader, review_store, monkeypatch):
    link = client.post(READ, data={"url": ROOT}, follow_redirects=False).headers["location"]
    monkeypatch.setattr(db, "get_member", lambda *a, **k: {"role": "staff", "scopes": {}})
    assert client.post(READ, data={"url": ROOT}).status_code == 403
    assert client.get(link).status_code == 403
    assert client.post(link, data={"operation": "discard"}).status_code == 403
    assert review_store.rows[0]["state"] == "pending"


def test_csrf_and_daily_limit_before_read(client, reader, monkeypatch):
    app.dependency_overrides.pop(require_csrf)
    assert client.post(READ, data={"url": ROOT}).status_code == 403
    app.dependency_overrides[require_csrf] = lambda: None
    monkeypatch.setattr(onboarding.fairuse, "onboarding_allowed", lambda *a, **k: False)
    response = client.post(READ, data={"url": ROOT}, follow_redirects=False)
    assert "allowance" in response.headers["location"] and not reader


def test_failed_read_leaves_manual_controls(client, reader, monkeypatch, review_store):
    async def unreadable(*a, **kw):
        raise ValueError("Unreadable site")
    monkeypatch.setattr(kb_website, "build", unreadable)
    response = client.post(READ, data={"url": ROOT})
    assert response.url.path == PAGE and "Unreadable site" in response.text and not review_store.rows
    def unavailable(*a):
        raise HTTPException(503)
    monkeypatch.setattr(knowledge_review, "load", unavailable)
    page = client.get(PAGE)
    assert page.status_code == 200 and "Website reviews are unavailable" in page.text
    assert 'action="/app/knowledge/text"' in page.text


def test_reread_prefills_saved_site_and_skips_identical_capture(client, reader, review_store, monkeypatch):
    row = review_store.stage("t1", [ENTRY], origin="Website: " + ROOT, capture_manifest=MANIFEST)
    row["state"] = "saved"
    row["payload"]["entries"][0]["admitted_source"] = "Arrival"
    review_store.sources = [{"source": "Arrival", "content": ENTRY["content"]}]
    monkeypatch.setattr(db, "get_tenant_config", lambda *a, **k: {})
    page = client.get(PAGE).text
    assert ROOT in page and "Check for changes" in page
    async def same(*args, previous, **kwargs):
        assert previous == {"site": ROOT, "manifest": MANIFEST}
        return {"site": ROOT, "unchanged": True}
    monkeypatch.setattr(kb_website, "build", same)
    response = client.post(READ, data={"url": ROOT})
    assert "No changes found" in response.text and len(review_store.rows) == 1


@pytest.mark.parametrize("change", [{}, {"status": "failed"}, {"omitted_chars": 1}, {"available_hash": "xyz"}])
def test_only_complete_identical_crawls_skip_distillation(monkeypatch, change):
    import asyncio
    pages = kb_website.CrawledPages([{"url": ROOT, "text": ENTRY["content"]}])
    pages.manifest = [{**MANIFEST[0], **change}]
    calls = []
    async def crawl(*a, **k):
        return ROOT, pages
    async def distill(*a, **k):
        calls.append(True)
        return [ENTRY]
    monkeypatch.setattr(kb_website, "crawl", crawl)
    monkeypatch.setattr(kb_website, "distill", distill)
    result = asyncio.run(kb_website.build("t1", ROOT, previous={"site": ROOT, "manifest": MANIFEST}))
    assert bool(result.get("unchanged")) == (not change)
    assert bool(calls) == bool(change)


def test_removed_or_mailbox_sources_cannot_hide_updates():
    notes = [{"admitted_source": key} for key in ("Arrival", "Opening")]
    row = {"state": "saved", "payload": {"origin": "Website: " + ROOT,
           "entries": notes, "capture_manifest": MANIFEST}}
    context = {"sources": [{"source": "Opening", "mailbox_id": "box"}], "reviews": [row]}
    assert knowledge_review.website_settings(context)["previous"] is None
    context["sources"].append({"source": "Arrival"})
    state = knowledge_review.website_settings(context)
    assert state["previous"] == {"site": ROOT, "manifest": None}


def test_source_review_requires_capture_before_staging(client, reader, review_store, monkeypatch):
    monkeypatch.setattr(onboarding.settings, "knowledge_source_review_enabled", True)
    response = client.post(READ, data={"url": ROOT}, follow_redirects=False)
    assert response.status_code == 503 and not review_store.rows
    captured = []
    stage = review_store.stage
    def stage_with_capture(*args, evidence_pages, **kwargs):
        captured.extend(evidence_pages)
        return stage(*args, **kwargs)
    async def build(*args, **kwargs):
        return {"site": ROOT, "entries": [ENTRY], "capture_manifest": MANIFEST,
                "evidence_pages": [{"url": ROOT, "text": ENTRY["content"]}]}
    monkeypatch.setattr(knowledge_review, "stage", stage_with_capture)
    monkeypatch.setattr(kb_website, "build", build)
    response = client.post(READ, data={"url": ROOT}, follow_redirects=False)
    assert response.status_code == 303 and captured == [{"url": ROOT, "text": ENTRY["content"]}]
    assert len(review_store.rows) == 1


def test_discard_rejects_stale_version_without_losing_review(client, reader, review_store, monkeypatch):
    link = client.post(READ, data={"url": ROOT}, follow_redirects=False).headers["location"]
    def stale(name, params):
        assert name == "admit_knowledge_review" and params["p_discard"] and not params["p_notes"]
        raise RuntimeError("BLAM8_KNOWLEDGE_REVIEW_STALE")
    from types import SimpleNamespace
    monkeypatch.setattr(db, "db", lambda: SimpleNamespace(rpc=stale))
    response = client.post(link, data={"operation": "discard", "version": "stale"})
    assert response.status_code == 409 and "Reload before discarding" in response.text
    assert review_store.rows[0]["state"] == "pending"


def test_fetch_gets_one_review_destination_and_no_automatic_repost(client, reader, review_store):
    headers = {"Accept": "application/json"}
    response = client.post(READ, data={"url": ROOT}, headers=headers, follow_redirects=False)
    row, = review_store.rows
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.json() == {"location": "/onboarding/knowledge/review/" + row["id"]}
    assert client.post(READ, data={"url": ROOT}, headers=headers).json() == {"location": PAGE + "#website-reader"}
    assert "Review 1 draft" in client.get(PAGE + "?check=website").text
    assert reader == [("t1", ROOT)]


def test_scan_busy_and_interrupted_in_browser(client, reader, tmp_path):
    """Exercise the actual rendered control with a delayed, interrupted POST."""
    import subprocess
    from tests.test_knowledge_guidance_browser import chromium_binary

    html = client.get(PAGE).text
    card = html.index('<section id="website-reader"')
    script = html.index('var reader = document.querySelector("[data-website-reader]")')
    page = tmp_path / "scan.html"
    page.write_text(
        '<!doctype html><meta charset="utf-8"><body>'
        + html[html.rindex("<style>", 0, card):html.index("</section>", card) + len("</section>")]
        + html[html.rindex("<script>", 0, script):html.index("</script>", script) + len("</script>")]
        + """
        <script>
          const form = document.querySelector('[data-website-reader]');
          const field = form.elements.url, button = form.querySelector('button');
          const ring = form.querySelector('[data-scan-spinner]');
          const status = form.querySelector('[role=status]');
          let calls = 0, drop;
          window.fetch = (url, options) => new Promise((resolve, reject) => {
            if (options.method === 'POST' && options.headers.Accept === 'application/json'
                && options.body.get('url') === field.value && options.body.has('csrf_token')) calls++;
            drop = reject;
          });
          button.click();
          form.requestSubmit();
          const busy = calls === 1 && button.disabled && field.readOnly && !ring.hidden
            && button.getAttribute('aria-busy') === 'true' && !status.hidden
            && button.innerText.includes('Reading your website');
          drop(new TypeError('Connection closed'));
          setTimeout(() => {
            if (busy && calls === 1 && ring.hidden && !button.disabled
                && button.innerText.includes('Check for drafts') && !status.hidden
                && !button.hasAttribute('aria-busy')) document.body.dataset.scan = 'recovered';
          }, 10);
        </script>""", encoding="utf-8")
    result = subprocess.run([
        chromium_binary(), "--headless=new", "--no-sandbox", "--disable-gpu",
        "--disable-background-networking", "--no-first-run", "--host-resolver-rules=MAP * ~NOTFOUND",
        "--user-data-dir=" + str(tmp_path / "profile"), "--virtual-time-budget=1000", "--dump-dom", page.as_uri()
    ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    assert result.returncode == 0 and 'data-scan="recovered"' in result.stdout, result.stderr[-900:]


def test_saved_library_browser(client, reader, review_store, monkeypatch, tmp_path):
    """Filter the actual saved rows and verify a clean title still edits the correct key."""
    import subprocess
    from pathlib import Path
    from app import dashboard
    from tests.test_knowledge_guidance_browser import chromium_binary

    key = "Arrival · 12345678"
    review_store.rows.append(dict(state="saved", payload=dict(
        origin="Website: " + ROOT, entries=[dict(id="12345678-abcd", label="Arrival", admitted_source=key)])))
    review_store.sources = [dict(source=name, mailbox_id=None, chunks=1, version="a"*32)
                            for name in (key, "Hours")]
    monkeypatch.setattr(dashboard.knowledge_forms, "read", lambda ctx: review_store.sources)
    html = client.get(PAGE).text
    start = html.index('<div class="max-w-3xl mx-auto px-4 py-4 km"')
    end = html.index('<script defer src="/static/knowledge_library.js', start)
    script = Path("src/app/static/knowledge_library.js").read_text(encoding="utf-8")
    page = tmp_path / "library.html"
    page.write_text('<!doctype html><meta charset="utf-8"><body>' + html[start:end] + """
        <script>
        let calls = 0;
        window.fetch = async url => {
          const source = new URL(url, 'https://example.invalid').searchParams.get('source');
          calls++;
          return {ok:true, json:async () => ({source, content:'<em>Minutes</em>', knowledge_versions:[]})};
        };
        </script><script>""" + script + """</script>
        <script>
        const get = selector => document.querySelector(selector);
        const visible = () => document.querySelectorAll('[data-kb-row]:not([hidden])').length;
        function check(ok) { if (!ok) throw Error('Failed library check'); }
        check(!calls && visible() === 2 && get('[data-title]').textContent === 'Arrival');
        get('[data-add]').click();
        for (const mode of ['file','paste','url','website']) {
          get('[data-open="'+mode+'"]').click();
          check(get('dialog[open] [data-panel="'+mode+'"]:not([hidden])'));
          if (mode === 'website') get('#website-address').value = 'https://different.invalid';
          get('[data-back]').click();
        }
        get('[data-close]').click();
        check(get('#website-address').value === 'https://example.invalid/');
        const search = get('[data-search] input');
        search.value = 'ARR'; search.dispatchEvent(new Event('input'));
        get('[data-filter=Manual]').click();
        check(!visible());
        get('[data-filter=Website]').click();
        check(visible() === 1);
        get('[data-kb-row] summary').click();
        setTimeout(() => {
          check(calls === 1 && get('[data-preview]').textContent === '<em>Minutes</em>');
          get('[data-kb-edit]').click();
          const form = get('[data-kb-form]');
          check(form.elements.label.value === 'Arrival');
          check(new FormData(form).get('label') === 'Arrival · 12345678');
          form.elements.label.value = 'Updated';
          check(new FormData(form).get('label') === 'Updated');
          document.body.dataset.libraryPassed = 'yes';
        }, 100);
        </script>""", encoding="utf-8")
    result = subprocess.run([
        chromium_binary(), "--headless=new", "--no-sandbox", "--disable-gpu",
        "--disable-background-networking", "--no-first-run", "--host-resolver-rules=MAP * ~NOTFOUND",
        "--user-data-dir=" + str(tmp_path / "profile"), "--virtual-time-budget=1000", "--dump-dom", page.as_uri()
    ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    assert result.returncode == 0 and 'data-library-passed="yes"' in result.stdout, result.stderr[-900:]


def test_owner_remit_drives_settings_even_in_the_same_industry(client, reader, review_store, monkeypatch):
    from app import knowledge_collection, onboarding_routes, onboarding_state
    cfg = {"industry": "Studio", "goals": "Answer enquiries"}
    monkeypatch.setattr(db, "get_tenant_config", lambda *a, **kw: cfg)
    monkeypatch.setattr(onboarding_routes, "require_manager", lambda ctx: None)
    monkeypatch.setattr(onboarding_state, "save", lambda ctx, before, after: cfg.update(onboarding_state=after))
    review_store.sources = [{"source": "Unrelated guide", "content": "Our collection dates."},
                            {"source": "Private title", "content": "Secret", "mailbox_id": "other"}]

    def plan():
        return knowledge_collection.subject_plan(cfg, review_store.load("t1"))

    def submit(**data):
        result = client.post("/onboarding/knowledge/scope", data={"from_settings": "1", **data},
                             follow_redirects=False)
        assert result.status_code == 303 and result.headers["location"].startswith(PAGE)
        return result.headers["location"]

    page = client.get(PAGE).text
    assert "Choose what BLAM8 should answer" in page and "of 8" not in page
    assert "Private title" not in page and not plan()["items"]
    assert "msg=" in submit(token=plan()["token"], subjects="Collection times")
    first = plan()
    assert "0 of 1 linked" in client.get(PAGE).text
    assert "msg=" in submit(token=first["token"], subject=first["items"][0]["key"], source=first["notes"][0]["id"])
    assert "1 of 1 linked" in client.get(PAGE).text
    review_store.sources[0]["content"] = "Amended wording."
    assert "0 of 1 linked" in client.get(PAGE).text
    assert "err=" in submit(token=first["token"], subject=first["items"][0]["key"], source=first["notes"][0]["id"])
    cfg.update(goals="Manage bookings", onboarding_state={})
    page = client.get(PAGE).text
    assert "0 of 2 linked" in page and "Collection times" not in page
    assert "How is a booking time agreed and confirmed?" in page


def test_partial_website_is_distinct_from_topic_links(client, reader, review_store):
    manifest = MANIFEST + [{"url": ROOT+"next", "status": "page_limit_omitted"},
                           {"url": ROOT+"busy", "status": "failed"}]
    row = review_store.stage("t1", [ENTRY], origin="Website: " + ROOT, capture_manifest=manifest)
    row["state"] = "saved"
    row["payload"]["entries"][0]["admitted_source"] = "Arrival"
    review_store.sources = [{"source": "Arrival", "content": ENTRY["content"]}]
    page = client.get(PAGE).text
    assert "1 page read in full · 1 unfinished · 1 skipped" in page
    assert "Continue scan" in page and ROOT+"busy" in page
    assert "Choose what BLAM8 should answer" in page
