"""One short, half-duplex English audio session. All buffers are transient."""
import asyncio
from fractions import Fraction
import logging
from pathlib import Path
import re
import subprocess
import sys

from aiortc import AudioStreamTrack
from av import AudioFrame, AudioResampler
import numpy as np

from app import whatsapp_speak, whatsapp_transcribe
from app.whatsapp_concierge import PilotChat

log = logging.getLogger("uvicorn.error")
HELLO = ("Hello, I'm the Blam Eight AI assistant. I transcribe your questions to answer them. "
         "This test call isn't recorded. Please ask a short question about Blam Eight now.")


def _run(module, data, *args):
    return subprocess.run([sys.executable, "-I", str(Path(module.__file__).resolve()), *args],
                          input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          check=True, timeout=60, env={"OPENBLAS_NUM_THREADS": "1"}).stdout


class Speaker(AudioStreamTrack):
    """Send uninterrupted 20 millisecond frames, including silence between turns."""

    def __init__(self):
        super().__init__()
        self.audio = b""
        self.offset = 0
        self.done = asyncio.Event()
        self.clock = None
        self.pts = 0

    async def say(self, text):
        pcm = await asyncio.to_thread(_run, whatsapp_speak, text.encode("utf-8"))
        if not pcm:
            raise ValueError()
        self.done.clear()
        self.offset = 0
        self.audio = pcm
        await self.done.wait()
        await asyncio.sleep(0.28)
        self.audio = b""

    async def recv(self):
        now = asyncio.get_running_loop().time()
        self.clock = max(self.clock or now, now - 0.02)
        await asyncio.sleep(max(0, self.clock - now))
        self.clock += 0.02
        frame = AudioFrame(format="s16", layout="mono", samples=441)
        data = self.audio[self.offset:self.offset + 882]
        self.offset += len(data)
        frame.planes[0].update(data.ljust(882, b"\0"))
        if self.offset >= len(self.audio):
            self.done.set()
        frame.pts, frame.sample_rate, frame.time_base = self.pts, 22050, Fraction(1, 22050)
        self.pts += 441
        return frame


class Listener:
    """Drain incoming frames continuously and retain only an active question."""

    def __init__(self):
        self.frames = None

    async def pump(self, track):
        resample = AudioResampler(format="s16", layout="mono", rate=16000, frame_size=320)
        while True:
            packet = await track.recv()
            for frame in resample.resample(packet):
                if self.frames is not None and not self.frames.full():
                    self.frames.put_nowait(frame.to_ndarray().reshape(-1))

    async def listen(self):
        self.frames = asyncio.Queue(maxsize=50)
        audio = bytearray()
        voiced = quiet = 0
        try:
            async with asyncio.timeout(24):
                while len(audio) < 20 * 32000:
                    frame = await self.frames.get()
                    audio.extend(frame.tobytes())
                    if np.mean(np.abs(frame.astype("float32"))) > 240:
                        voiced += 1
                        quiet = 0
                    else:
                        quiet += 1
                    if voiced < 10 and quiet > 500:
                        return b""
                    if voiced >= 10 and quiet >= 55:
                        break
            return bytes(audio) if voiced >= 10 else b""
        except TimeoutError:
            return b""
        finally:
            self.frames = None


def spoken(answer):
    text = re.sub(r"\s+", " ", answer).strip()
    text = re.sub(r"https?://\S+", "the website", text)
    if len(text) <= 520:
        return text
    cut = max(text.rfind(end, 0, 520) for end in (". ", "! ", "? "))
    return text[:cut + 1] if cut > 0 else "Please ask that in the chat so I can send the full answer."


async def converse(speaker, listener, route, tester, start, reserve):
    chat = PilotChat(route, tester, start, reserve)
    try:
        await speaker.say(HELLO)
        for _ in range(5):
            log.info("WhatsApp test call listening")
            audio = await listener.listen()
            if not audio:
                await speaker.say("I couldn't hear a question. Please try again.")
                continue
            await speaker.say("One moment, please.")
            question = (await asyncio.to_thread(_run, whatsapp_transcribe, audio, "--pcm")).decode().strip()
            del audio
            if not question or len(question) > 1000 or not any(c.isalpha() for c in question):
                await speaker.say("Sorry, I missed that. Could you ask again?")
                continue
            if question.lower().strip(" .!?") in {"stop", "goodbye", "end call", "hang up"}:
                break
            remaining = await asyncio.to_thread(reserve, "ask")
            if remaining <= 0:
                break
            log.info("WhatsApp test call question reserved, %d attempts left", remaining - 1)
            answer = spoken(await asyncio.to_thread(chat._ask, question))
            await speaker.say(answer)
            log.info("WhatsApp test call answer played")
            if remaining == 1:
                await speaker.say("That was the last question in this test. Goodbye.")
                return
            chat._remember(question, answer)
            await speaker.say("What else would you like to know?")
        await speaker.say("Thanks for calling. Goodbye.")
    finally:
        chat.history.clear()
        chat.session.close()
