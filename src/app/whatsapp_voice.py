"""Fetch a signed voice note from its owning business line for local transcription."""
import base64
import hashlib
import logging
from pathlib import Path
import subprocess
import sys

import httpx

from app import whatsapp_transcribe as decoder
from app.whatsapp import Connection, InboundVoice

log = logging.getLogger("uvicorn.error")


def _matches(digest, value):
    return isinstance(value, str) and value in (digest.hex(), base64.b64encode(digest).decode())


def _download(connection: Connection, message: InboundVoice):
    if not connection.active or connection.route != message.route:
        raise ValueError()
    headers = {"Authorization": "Bearer " + connection.token.get_secret_value()}
    with httpx.Client(timeout=8, follow_redirects=False, trust_env=False) as client:
        response = client.get(f"https://graph.facebook.com/v27.0/{message.media_id}",
                              params={"phone_number_id": message.route.phone_number_id}, headers=headers)
        response.raise_for_status()
        meta = response.json()
        if not isinstance(meta, dict) or meta.get("id") != message.media_id:
            raise ValueError()
        size = meta.get("file_size")
        if type(size) is not int or not 0 < size <= decoder.MAX_BYTES:
            raise ValueError()
        # Never trust a link from the inbound message with the connection token.
        url = httpx.URL(meta.get("url", ""))
        if (url.scheme != "https" or url.host != "lookaside.fbsbx.com" or url.port is not None
                or url.userinfo or not url.path.startswith("/whatsapp_business/attachments/")):
            raise ValueError()
        raw = bytearray()
        with client.stream("GET", url, headers=headers) as stream:
            stream.raise_for_status()
            for chunk in stream.iter_raw(chunk_size=16384):
                if len(raw) + len(chunk) > size:
                    raise ValueError()
                raw.extend(chunk)
        digest = hashlib.sha256(raw).digest()
        if (len(raw) != size or not _matches(digest, message.sha256)
                or not _matches(digest, meta.get("sha256"))):
            raise ValueError()
        return bytes(raw)


def _decode(data):
    # Isolate native audio parsing from the webhook process and its credentials.
    result = subprocess.run([sys.executable, "-I", str(Path(decoder.__file__).resolve())],
                            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            env={"OPENBLAS_NUM_THREADS": "1"}, timeout=90, check=True)
    return result.stdout.decode("utf-8").strip()


def transcript(connection, message):
    stage = "media"
    try:
        raw = _download(connection, message)
        stage = "speech"
        text = _decode(raw)
        if 0 < len(text) <= 1000 and any(ch.isalpha() for ch in text):
            log.info("WhatsApp test voice note transcribed")
            return text
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError, OSError,
            subprocess.SubprocessError, RecursionError):
        pass
    log.warning("WhatsApp test voice note unavailable at %s", stage)
    return ""
