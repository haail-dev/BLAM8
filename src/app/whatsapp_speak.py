"""Single-use English speech synthesis, plain text in and mono PCM out."""
import ctypes as c
from pathlib import Path
import re
import sys


def speak(text):
    import espeakng_loader

    lib = c.CDLL(espeakng_loader.get_library_path())
    data = str(Path(espeakng_loader.get_data_path()).parent).encode()
    # AUDIO_OUTPUT_SYNCHRONOUS. No playback device or filesystem output.
    rate = lib.espeak_Initialize(2, 0, data, 0)
    if rate != 22050 or lib.espeak_SetVoiceByName(b"en") != 0:
        raise RuntimeError("English speech unavailable")
    audio = bytearray()

    @c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_int, c.c_void_p)
    def capture(ptr, count, events):
        if ptr and count > 0:
            audio.extend(c.string_at(ptr, count * 2))
        return int(len(audio) > 22050 * 2 * 95)

    lib.espeak_SetSynthCallback(capture)
    # Plain UTF-8 only. Disable embedded commands and phoneme markup.
    text = re.sub(r"[\x00-\x1f<>\[\]*#]", " ", text[:1400])
    text = re.sub(r"\bBLAM8\b", "Blam Eight", text, flags=re.I)
    raw = text.encode("utf-8")
    if lib.espeak_Synth(raw, c.c_size_t(len(raw) + 1), 0, 1, 0, 1, None, None) or not audio:
        raise RuntimeError("Speech unavailable")
    return audio


if __name__ == "__main__":
    sys.stdout.buffer.write(speak(sys.stdin.buffer.read(5600).decode("utf-8")))
