"""Paced mono PCM bridge between WhatsApp WebRTC and GPT-Live. No recording."""
import asyncio
import time
from fractions import Fraction

from aiortc import AudioStreamTrack
from av import AudioFrame, AudioResampler

RATE = 24000
SAMPLES = RATE // 50
SIZE = 2 * SAMPLES
SILENCE = bytes(SIZE)


class Speaker(AudioStreamTrack):
    def __init__(self):
        super().__init__()
        self.buffer = bytearray()
        self.clock = None
        self.pts = 0
        self.voiced_bytes = 0
        self.last_played = 0.0

    def playback(self):
        # Live also streams silence. Only outstanding speech holds the line open.
        return self.voiced_bytes > 0, self.last_played

    def enqueue(self, pcm):
        if len(pcm) % 2 or len(self.buffer) + len(pcm) > 4 * RATE * 2:
            raise ValueError("Invalid or backed up audio")
        self.buffer.extend(pcm)
        if any(abs(x) > 160 for x in memoryview(pcm).cast("h")):
            self.voiced_bytes = len(self.buffer)

    async def recv(self):
        now = asyncio.get_running_loop().time()
        self.clock = max(self.clock or now, now - 0.02)
        await asyncio.sleep(max(0, self.clock - now))
        self.clock += 0.02
        frame = AudioFrame(format="s16", layout="mono", samples=SAMPLES)
        data = bytes(self.buffer[:SIZE])
        del self.buffer[:SIZE]
        if self.voiced_bytes:
            self.voiced_bytes = max(0, self.voiced_bytes - SIZE)
            self.last_played = time.monotonic() + 0.02
        frame.planes[0].update(data.ljust(SIZE, b"\0"))
        frame.pts, frame.sample_rate, frame.time_base = self.pts, RATE, Fraction(1, RATE)
        self.pts += SAMPLES
        return frame


async def microphone(track, send):
    """Keep the audio clock running even when the caller sends no packets."""
    resample = AudioResampler(format="s16", layout="mono", rate=RATE, frame_size=SAMPLES)
    frames = asyncio.Queue(maxsize=15)

    async def receive():
        while True:
            for frame in resample.resample(await track.recv()):
                if frames.full():
                    frames.get_nowait()
                frames.put_nowait(bytes(frame.planes[0])[:SIZE])

    reader = asyncio.create_task(receive())
    loop = asyncio.get_running_loop()
    clock = loop.time()
    try:
        while True:
            await asyncio.sleep(max(0, clock - loop.time()))
            if reader.done():
                return reader.result()
            await send(frames.get_nowait() if not frames.empty() else SILENCE)
            clock = max(clock + 0.02, loop.time())
    finally:
        reader.cancel()
        await asyncio.gather(reader, return_exceptions=True)
