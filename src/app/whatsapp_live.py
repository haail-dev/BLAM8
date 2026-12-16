"""One GPT-Live call. No signed-in session, transcript archive or owner tools."""
import asyncio
import base64
import contextlib
import json
import logging
import re
import time
import uuid

import httpx

from app.whatsapp_call_ending import CallEnding, courtesy, signoff
from app.whatsapp_concierge import ASK, public_reply

log = logging.getLogger("uvicorn.error")
URL = "wss://api.openai.com/v1/live/sessions"
# Leave room for explicit shutdown within the two-minute pilot.
LIVE_SECONDS = 114
PROMPT = """You are Blam Eight's AI receptionist for a short WhatsApp test.
Speak warm, natural British English. Keep replies short and let the caller interrupt.
Delegate every product question or follow-up to the client backend. Never guess
facts, prices, availability or policies. Speak only from its current result.
You cannot access private accounts, change records, book, send or call anyone.
Acknowledge a request briefly as you delegate. If a lookup takes time, stay
responsive to the caller. Never invent progress.
When the caller clearly finishes, including "thank you, that'll do", respond
warmly and finish with the word goodbye. Do not delegate a farewell. Thank
you alone is not a sign-off. Keep listening and resume if they interrupt.
Never say goodbye while a lookup is outstanding or the caller is continuing."""
GREETING = ("Greet the caller immediately in English. Say 'Hi, I’m Blam Eight’s AI "
            "receptionist. How can I help?' Then pause and listen.")


def session_config(receipt=None):
    ask_name = receipt and receipt.caller and receipt.caller.ask_name
    prompt = PROMPT + ("\nOnly ask for a first name as described below. Never ask for other personal details."
                       if ask_name else "\nDon't ask for personal data.")
    if receipt and receipt.service.grant.opted_in_at:
        prompt += """
Delegate each explicit booking request separately. The business must approve
requests. Never claim a booking or a change is complete. Report only the
backend's response. Do not ask for contact details or reference numbers."""
    greeting = GREETING
    if receipt and receipt.caller:
        greeting = ("Greet the caller immediately. Say 'Hi, I’m Blam Eight’s AI receptionist. "
                    "We save your number and a short enquiry note. Say “don’t save this” "
                    "to skip that. How can I help?' Then pause and listen.")
        prompt += """
Never identify the caller from their number or reveal saved details.
Respect any refusal to save details. Never promise a record has been saved."""
        if ask_name:
            prompt += """
Only if a name would help with a substantive enquiry and none was offered,
you may ask once, after helping, 'What first name should I put on the enquiry, if any?'
Skip this for quick questions, refusals and farewells. Never require a name.
Do not delegate a name or repeat it to the backend."""
    return {"model": "gpt-live-1.1", "store": False, "instructions": prompt,
            "input": [{"type": "message", "role": "developer",
                       "content": [{"type": "input_text", "text": greeting}]}],
            "audio": {"format": {"type": "audio/pcm", "rate": 24000},
                      "output": {"voice": "marin"}},
            "delegation": {"type": "client"}}


class Questions:
    """Pair a provider delegation with recent caller speech, never with model output."""

    def __init__(self, reserve, client, send):
        self.reserve, self.client, self.send = reserve, client, send
        self.pending = []
        self.seen = set()
        self.consumed = -1
        self.jobs = asyncio.Queue(maxsize=12)
        self.history = []
        self.count = 0
        self.busy = False
        self.ending = None
        self.receipt = None

    def receive(self, event):
        kind = event.get("type")
        if kind == "session.input_transcript.delta":
            start, end, text = event.get("start_ms"), event.get("end_ms"), event.get("delta")
            if (type(start) is not int or type(end) is not int or not 0 <= start <= end <= 120000
                    or not isinstance(text, str) or len(text) > 2000 or len(self.pending) >= 512):
                raise ValueError("Invalid speech fragment")
            part = (start, end, text)
            if end <= self.consumed or part in self.pending:
                return
            if self.ending:
                if self.ending.new_turn and not self.busy and self.jobs.empty() and self.pending:
                    # A caller can change their mind after the farewell. Keep
                    # the social turn out of their next product question.
                    if signoff(self.ending.caller) or courtesy(self.ending.caller):
                        self.consumed = max(p[1] for p in self.pending)
                        self.pending.clear()
                self.ending.caller_delta(start, end, text)
            if self.receipt and self.receipt.caller:
                self.receipt.caller.input(start, end, text)
            self.pending.append(part)
        elif kind == "session.delegation.created":
            job, offset = event["delegation"], event["offset_ms"]
            ident = job["id"]
            if (job.get("target") != "client" or type(offset) is not int or not 0 <= offset <= 120000
                    or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", ident)):
                raise ValueError("Invalid delegation")
            if ident not in self.seen:
                self.seen.add(ident)
                self.jobs.put_nowait((ident, offset))

    async def answer(self, ident, offset):
        # A delegation can precede the last transcript delta. Never spend on
        # an unanchored request, or repeat the previous words for a retry.
        await asyncio.sleep(0.35)
        for _ in range(8):
            if any(start <= offset for start, _, _ in self.pending):
                break
            await asyncio.sleep(0.10)
        else:
            return "No new question was heard. Ask the caller to repeat if needed."
        parts = sorted(self.pending, key=lambda p: p[0])
        self.pending.clear()
        self.consumed = max(end for _, end, _ in parts)
        question = re.sub(r"\[[^\]]*\]", " ", "".join(p[2] for p in parts)).strip()
        if len(question) > 1000 or not any(c.isalpha() for c in question):
            return "Ask for a shorter, clearer question."
        if self.receipt and self.receipt.caller:
            question = self.receipt.caller.public_question(question)
            if not question:
                return None
        if signoff(question) or courtesy(question):
            # The voice layer handles social turns, even if it delegated one.
            return None
        if question.casefold().strip(" .!?") == "stop":
            return "Pause and listen for the caller to continue."
        if self.receipt:
            result = await asyncio.to_thread(self.receipt.request, question)
            if result is not None:
                return result
        if self.count >= 3 or await asyncio.to_thread(self.reserve, "ask") <= 0:
            return "The test question allowance is finished. Say goodbye."
        self.count += 1
        log.info("WhatsApp test call question reserved, attempt %d", self.count)
        started = time.monotonic()
        try:
            async with asyncio.timeout(12):
                request = asyncio.create_task(self.client.post(
                    ASK, json={"question": question, "history": self.history}))
                try:
                    if not (await asyncio.wait({request}, timeout=4))[0]:
                        await self.send("session.commentary.append", delegation_id=ident,
                                        content="The lookup is still running. Give a brief update.")
                    reply = public_reply(await request)
                finally:
                    request.cancel()
                    await asyncio.gather(request, return_exceptions=True)
        except (httpx.HTTPError, ValueError, TimeoutError, RecursionError):
            log.warning("WhatsApp test call Concierge unavailable")
            return "The lookup failed. Explain that you cannot confirm the answer."
        log.info("WhatsApp test call Concierge returned in %d ms", (time.monotonic() - started) * 1000)
        self.history.extend([{"role": "user", "content": question},
                             {"role": "assistant", "content": reply}])
        return reply

    async def work(self):
        while True:
            ident, offset = await self.jobs.get()
            self.busy = True
            try:
                result = await self.answer(ident, offset)
                if result:
                    if self.ending:
                        # A pending answer takes priority over a stale farewell.
                        self.ending.interrupt()
                    await self.send("session.commentary.append", delegation_id=ident, content=result)
            finally:
                self.busy = False


def rejection(event):
    # Never log messages, provider identifiers, request bodies or arbitrary fields.
    error = event.get("error") or {}
    def label(value):
        return value if isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_.]{0,60}", value) else "unknown"
    reason = str(error.get("message", "")).lower()
    if error.get("code") == "missing_scope":
        # Only report provider scope names. Never emit raw provider errors.
        scopes = re.findall(r"\b(?:api|model|models|live|realtime|organization|project|openai|audio|responses|inference)[.:][a-z._:]{2,65}\b", reason)
        log.warning("WhatsApp test live missing permissions %s",
                    ", ".join(sorted(set(scopes))[:5]) or "unknown")
    hint = next((s for s in ("permission", "scope", "spend limit", "budget", "billing",
                            "quota", "verification", "access", "model", "unsupported",
                            "unknown parameter", "invalid", "expired", "region", "rate limit")
                 if s in reason), "unspecified")
    log.warning("WhatsApp test live rejected event %s code %s param %s hint %s",
                label(event.get("type")), label(error.get("code")), label(error.get("param")), hint)


async def bridge(ws, reserve, enqueue, microphone, client, *, playback=None, receipt=None):
    ending = CallEnding(playback) if playback else None

    async def send(kind, **fields):
        data = {"type": kind, "event_id": uuid.uuid4().hex, **fields}
        await ws.send(json.dumps(data))

    async def capture(pcm):
        if ending:
            ending.microphone(pcm)
        await send("session.input_audio.append", audio=base64.b64encode(pcm).decode("ascii"))

    questions = Questions(reserve, client, send)
    questions.ending = ending
    questions.receipt = receipt
    started = time.monotonic()
    closed = False

    async def listen():
        nonlocal closed
        first = True
        while True:
            event = json.loads(await ws.recv())
            kind = event["type"]
            if kind == "session.output_audio.delta":
                pcm = base64.b64decode(event["delta"], validate=True)
                if pcm:
                    enqueue(pcm)
                    if first:
                        log.info("WhatsApp test call first audio in %d ms", (time.monotonic() - started) * 1000)
                        first = False
            elif kind == "session.output_transcript.delta":
                if ending:
                    ending.assistant_delta(event["delta"])
                if receipt and receipt.caller:
                    receipt.caller.output(event["delta"])
            elif kind == "session.closed":
                closed = True
                return
            elif kind == "error":
                rejection(event)
                raise ValueError("Live stream rejected")
            else:
                questions.receive(event)

    tasks = []
    try:
        if receipt:
            await receipt.recognise()
        await send("session.start", session=session_config(receipt))
        async with asyncio.timeout(8):
            while True:
                event = json.loads(await ws.recv())
                if event.get("type") == "session.started":
                    break
                if event.get("type") in {"info", "session.usage.updated"}:
                    log.info("WhatsApp test live received startup notice")
                    continue
                rejection(event)
                raise ValueError("Live startup rejected")
        log.info("WhatsApp test call live speech started")
        tasks = [asyncio.create_task(fn) for fn in (listen(), microphone(capture), questions.work())]
        if ending:
            tasks.append(asyncio.create_task(ending.monitor(questions, send)))
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
        if ending and tasks[-1] in done:
            log.info("WhatsApp test call farewell played, closing")
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        questions.pending.clear()
        questions.history.clear()
        if not closed:
            with contextlib.suppress(Exception):
                async with asyncio.timeout(2):
                    await send("session.close")
                    while json.loads(await ws.recv()).get("type") != "session.closed":
                        pass


async def converse(key, reserve, enqueue, microphone, *, playback=None, receipt=None):
    from websockets.asyncio.client import connect

    # One connection only. Never reconnect, replay speech or reuse a session.
    async with asyncio.timeout(LIVE_SECONDS):
        async with connect(URL, additional_headers={"Authorization": "Bearer " + key.get_secret_value()},
                           proxy=None, compression=None, open_timeout=6, close_timeout=1,
                           max_size=1024 * 1024) as ws:
            async with httpx.AsyncClient(timeout=11, trust_env=False, follow_redirects=False) as client:
                await bridge(ws, reserve, enqueue, microphone, client, playback=playback, receipt=receipt)


async def startup_probe(key, reserve, revision=1):
    """One opt-in startup check. No phone media, business endpoint or automatic retry."""
    heard = asyncio.Event()

    async def silence(send):
        while not heard.is_set():
            await send(bytes(960))
            await asyncio.sleep(0.02)

    samples = 0

    def output(pcm):
        nonlocal samples
        samples += sum(abs(level) > 160 for level in memoryview(pcm).cast("h"))
        if samples >= 960:
            heard.set()

    try:
        if not await asyncio.to_thread(reserve, f"probe:{revision}"):
            return
        log.info("WhatsApp test live probe starting")
        async with asyncio.timeout(10):
            await converse(key, None, output, silence)
        if heard.is_set() and await asyncio.to_thread(reserve, f"verified:{revision}"):
            log.info("WhatsApp test live greeting verified, one replacement call ready")
        else:
            log.warning("WhatsApp test live probe did not confirm greeting audio")
    except Exception as exc:
        log.warning("WhatsApp test live probe failed (%s)", type(exc).__name__)
