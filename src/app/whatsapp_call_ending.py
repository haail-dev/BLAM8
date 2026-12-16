"""Per-call end_call tool. Only the active WhatsApp bridge can act on its result."""
import asyncio
import re
import time

GRACE = 3.0
CHECK_AFTER = 20.0
WAIT_AFTER_CHECK = 12.0
GOODBYE = ("For this pause only, thank the caller warmly and finish with goodbye. "
           "Keep it short. If the caller resumes, continue helping instead.")
CHECK = "For this pause only, ask briefly if the caller is still there, then listen."
_THANKS = r"(?:thanks(?: a lot)?|thank you(?: very much| so much)?|cheers)"
_CLOSE = (r"(?:good ?bye|bye(?: bye| for now)?|that's (?:it|all|everything)(?: for (?:now|today))?"
          r"|that(?:'ll| will) do(?: (?:me|for now))?|nothing (?:else|more)|i'm (?:all )?done"
          r"|(?:please )?(?:hang up|end (?:the |this )?call)(?: please)?)")
# Match a direct sign-off, not a phrase inside a question, quotation or booking choice.
_SIGNOFF = re.compile(
    r"(?:(?:ok|okay|great|perfect|right|lovely|brilliant|no|well|"
    r"that was (?:very |really )?(?:helpful|informative)|" + _THANKS + r") )*"
    + _CLOSE + r"(?: (?:" + _THANKS + r"|good ?bye|bye|take care|have a (?:good|nice) day))*"
)


def words(text):
    text = re.sub(r"\[[^\]]*\]", " ", text.lower().replace("’", "'"))
    return " ".join(re.sub(r"[.,!…-]", " ", text).split())


def signoff(text):
    return bool(_SIGNOFF.fullmatch(words(text)))


def courtesy(text):
    return bool(re.fullmatch(_THANKS, words(text)))


class CallEnding:
    """A request is revocable until the bridge returns to WhatsApp termination."""

    def __init__(self, playback, clock=time.monotonic):
        self.playback = playback
        self.clock = clock
        self.last_activity = clock()
        self.phase = "talk"
        self.requested = None
        self.caller = self.reply = ""
        self.new_turn = False
        self.last_end = -1
        self.loud_frames = 0
        self.prompted = False

    def interrupt(self):
        self.last_activity = self.clock()
        self.phase = "talk"
        self.requested = None
        self.reply = ""
        self.prompted = False

    def microphone(self, pcm):
        # Catch interruptions before a delayed transcript, including near the deadline.
        loud = sum(abs(x) > 550 for x in memoryview(pcm).cast("h")) >= 24
        self.loud_frames = self.loud_frames + 1 if loud else 0
        if loud:
            self.last_activity = self.clock()
            if self.loud_frames >= 3:
                self.interrupt()

    def end_call(self):
        self.phase = "closing"
        self.requested = self.clock()
        self.reply = ""
        self.prompted = False

    def caller_delta(self, start, end, text):
        if end < self.last_end:
            return
        if not words(text):
            if self.caller and not self.caller.endswith(" "):
                self.caller += " "
            return
        if start - self.last_end > 1600 or self.new_turn:
            self.caller = ""
        self.new_turn = False
        self.last_end = end
        self.caller = (self.caller + text)[:1001]
        self.interrupt()
        if len(self.caller) <= 1000 and signoff(self.caller):
            self.end_call()

    def assistant_delta(self, text):
        if not words(text):
            if self.reply and not self.reply.endswith(" "):
                self.reply += " "
            return
        self.new_turn = True
        self.last_activity = self.clock()
        self.reply = (self.reply + text)[-220:]

    def step(self, busy):
        """Return one instruction, True to disconnect, or None to continue."""
        now = self.clock()
        queued, played = self.playback()
        if busy or queued:
            self.last_activity = now
            return
        quiet = now - max(played, self.last_activity)
        if self.phase == "talk":
            if quiet >= CHECK_AFTER:
                self.phase = "checking"
                self.requested = now
                self.last_activity = now
                self.reply = ""
                return CHECK
            return
        if self.phase == "checking":
            if played > self.requested and quiet >= WAIT_AFTER_CHECK:
                self.end_call()
                self.prompted = True
                return GOODBYE
            return
        if re.search(r"\b(?:good ?bye|bye)\b", words(self.reply)):
            if played > self.requested and quiet >= GRACE:
                return True
        elif not self.prompted and quiet >= 1.5 and now - self.requested >= 2:
            self.prompted = True
            return GOODBYE

    async def monitor(self, questions, send):
        while True:
            await asyncio.sleep(0.05)
            action = self.step(questions.busy or not questions.jobs.empty())
            if action is True:
                return
            if action:
                await send("session.instructions.append", delegation_id=None, content=action)
