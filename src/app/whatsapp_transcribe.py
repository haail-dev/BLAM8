"""Single-use CPU decoder. Receive bounded Ogg Opus bytes on stdin, return plain text."""
import io
from pathlib import Path
import sys

MODEL = Path("data/ggml-tiny.en-q5_1.bin")
MAX_BYTES = 1024 * 1024
MAX_SECONDS = 30


def _load():
    from pywhispercpp.model import Model

    return Model(str(MODEL.resolve(strict=True)), context_params={"use_gpu": False},
                 n_threads=1, language="en", no_context=True, temperature_inc=0.0,
                 print_progress=False, print_realtime=False, print_timestamps=False,
                 redirect_whispercpp_logs_to=None)


def transcribe(raw):
    import numpy as np
    import soundfile as sf

    if len(raw) > MAX_BYTES or not raw.startswith(b"OggS") or raw[28:36] != b"OpusHead":
        return ""
    with sf.SoundFile(io.BytesIO(raw)) as stream:
        if (stream.format != "OGG" or stream.subtype != "OPUS" or stream.channels != 1
                or stream.samplerate not in (16000, 48000)):
            return ""
        rate = stream.samplerate
        frames = stream.read(MAX_SECONDS * rate + 1, dtype="float32")
    if not rate // 2 <= len(frames) <= MAX_SECONDS * rate:
        return ""
    if rate == 48000:
        frames = frames[:len(frames) // 3 * 3].reshape(-1, 3).mean(axis=1)
    return recognize(frames)


def recognize(frames):
    import numpy as np

    if not np.isfinite(frames).all() or np.max(np.abs(frames)) < 0.005:
        return ""
    segments = _load().transcribe(frames, extract_probability=True)
    if not segments or not all(seg.probability >= 0.4 for seg in segments):
        return ""
    return " ".join(seg.text.strip() for seg in segments).strip()


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        import soundfile
        if "OPUS" not in soundfile.available_subtypes("OGG"):
            raise RuntimeError("Opus decoder unavailable")
        _load()
        print("WhatsApp pilot English speech model and Opus decoder ready")
    elif sys.argv[1:] == ["--pcm"]:
        import numpy as np
        pcm = sys.stdin.buffer.read(MAX_SECONDS * 32000 + 1)
        if 16000 <= len(pcm) <= MAX_SECONDS * 32000 and len(pcm) % 2 == 0:
            sys.stdout.write(recognize(np.frombuffer(pcm, dtype="<i2").astype("float32") / 32768))
    else:
        sys.stdout.write(transcribe(sys.stdin.buffer.read(MAX_BYTES + 1)))
