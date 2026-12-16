"""Exercise the per-call end_call decision with synthetic audio and a local clock."""
import asyncio
import base64
import time

import pytest

from app import whatsapp_call_ending as ending, whatsapp_live as live
from test_whatsapp_live import Socket, fragment


class Line:
    def __init__(self):
        self.now = 1
        self.played = 0
        self.queued = False
        self.call = ending.CallEnding(lambda: (self.queued, self.played), lambda: self.now)

    def step(self, seconds, busy=False):
        self.now += seconds
        return self.call.step(busy)

    def say(self, text):
        self.call.assistant_delta(text)
        self.now += 1
        self.played = self.now


@pytest.mark.parametrize("text", [
    "That was very informative. Thank you very much. That’ll do.",
    "Right, that's all for now, cheers", "Bye bye!", "OK. Goodbye.",
    "Thank you, that's everything", "Please hang up", "End the call please",
])
def test_direct_signoff(text):
    assert ending.signoff(text)


@pytest.mark.parametrize("text", [
    "Thank you very much", "Cheers", "Sure.", "Stop", "Don't hang up",
    "If I say goodbye will it end the call?", "Can you say goodbye?",
    "That'll do for Tuesday", "That's all I know", "Goodbye? Actually, wait.",
    "No thanks", "I don't want to end the call", "Goodbye?",
])
def test_keep_listening(text):
    line = Line()
    line.call.caller_delta(0, 20, text)
    line.say("Goodbye")
    assert line.step(5) is None and line.call.phase == "talk"


def test_wait_for_speech_to_drain_then_three_seconds():
    line = Line()
    line.call.assistant_delta("Hi, how can I help?")
    for i, part in enumerate(["That was very informative.", " Thank you very much.",
                              " That", "’ll", " ", "do", "."]):
        line.call.caller_delta(i*100, i*100+80, part)
    assert line.call.phase == "closing"
    line.call.assistant_delta("You're very welcome. Good")
    line.call.assistant_delta("bye!")
    line.queued = True
    assert line.step(6) is None
    line.queued = False
    line.played = line.now
    assert line.step(2.95) is None
    line.call.assistant_delta("[silence]")
    line.call.caller_delta(1200, 1400, "[silence]")
    assert line.step(.06) is True


def test_no_disconnect_on_text_alone_or_previous_audio():
    line = Line()
    line.say("Earlier answer")
    line.call.caller_delta(0, 100, "That'll do")
    line.call.assistant_delta("Goodbye")
    assert line.step(10) is None


def test_nudge_once_when_assistant_only_says_sure():
    line = Line()
    line.call.caller_delta(100, 200, "That's all")
    line.say("Sure.")
    assert line.step(2) == ending.GOODBYE
    assert line.step(4) is None
    line.say("Goodbye!")
    assert line.step(3) is True


def test_continuation_cancels_before_transcript_or_after():
    line = Line()
    line.call.caller_delta(0, 100, "That'll do")
    line.call.caller_delta(100, 250, " for Tuesday")
    assert line.call.phase == "talk"
    line.say("OK")
    line.call.caller_delta(300, 400, "Bye")
    line.say("Goodbye")
    assert line.step(2.99) is None
    for _ in range(3):
        line.call.microphone(b"\x00\x10" * 480)
        assert line.step(.02) is None
    assert line.step(4) is None and line.call.phase == "talk"
    line.call.caller_delta(500, 550, "Actually, one more thing")
    assert line.step(4) is None


def test_lookup_holds_line_and_silence_requires_audible_check_then_goodbye():
    line = Line()
    assert line.step(25, busy=True) is None
    assert line.step(19) is None
    assert line.step(1) == ending.CHECK
    assert line.step(15) is None
    line.say("Are you still there?")
    assert line.step(11) is None
    assert line.step(1) == ending.GOODBYE
    assert line.step(4) is None
    line.say("Thank you for calling, goodbye.")
    assert line.step(3, busy=True) is None
    assert line.step(3) is True


def test_answer_to_check_in_stays_connected():
    line = Line()
    assert line.step(20) == ending.CHECK
    line.say("Still there?")
    line.call.caller_delta(500, 600, "Yes")
    assert line.step(15) is None and line.call.phase == "talk"


def test_social_delegations_do_not_reserve_answers():
    async def run():
        q = live.Questions(None, None, None)
        for i, text in enumerate(["Thanks", "That'll do, thank you"]):
            q.receive(fragment(text, 100 + 100*i))
            assert await q.answer(str(i), 150 + 100*i) is None
        assert not q.history and q.count == 0
    asyncio.run(run())


def test_live_bridge_closes_once_after_audio(monkeypatch, caplog):
    monkeypatch.setattr(ending, "GRACE", .05)

    async def run():
        ws = Socket()
        audio = []

        async def mic(send):
            await asyncio.Event().wait()

        ws.emit({"type": "session.started"})
        ws.emit(fragment("That was very informative. Thank you very much. That'll do."))
        ws.emit({"type": "session.output_transcript.delta", "delta": "You're very welcome. Goodbye!"})
        ws.emit({"type": "session.output_audio.delta", "delta": base64.b64encode(b"xx").decode()})
        await asyncio.wait_for(live.bridge(
            ws, None, lambda pcm: audio.append(time.monotonic()), mic, None,
            playback=lambda: (False, audio[-1] if audio else 0)), 1)
        assert len(audio) == 1
        assert [msg["type"] for msg in ws.sent] == ["session.start", "session.close"]

    caplog.set_level("INFO")
    asyncio.run(run())
    assert "informative" not in caplog.text and "welcome" not in caplog.text


def test_reopened_conversation_starts_with_new_question():
    line = Line()
    q = live.Questions(None, None, None)
    q.ending = line.call
    q.receive(fragment("Goodbye"))
    line.say("Thanks for calling, goodbye!")
    q.receive(fragment("Actually, what does it cost?", 200))
    assert line.step(4) is None
    assert q.pending == [(200, 210, "Actually, what does it cost?")]


def test_pending_answer_cancels_stale_farewell():
    async def run():
        line = Line()
        entered, release, delivered = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def lookup(ident, offset):
            entered.set()
            await release.wait()
            return "Here is the answer."

        async def send(kind, **fields):
            assert fields["content"] == "Here is the answer."
            delivered.set()

        q = live.Questions(None, None, send)
        q.ending = line.call
        q.answer = lookup
        q.jobs.put_nowait(("q", 100))
        task = asyncio.create_task(q.work())
        try:
            await asyncio.wait_for(entered.wait(), 1)
            q.receive(fragment("That's all", 200))
            line.say("Goodbye!")
            assert q.busy and line.step(5, busy=q.busy) is None
            release.set()
            await asyncio.wait_for(delivered.wait(), 1)
            assert not q.busy and line.step(5) is None and line.call.phase == "talk"
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
