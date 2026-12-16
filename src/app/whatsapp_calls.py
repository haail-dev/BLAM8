"""Incoming WhatsApp test calls only. No dialling, transfer, or recording API."""
import asyncio
import ipaddress
import logging
import re
import time

import httpx
from fastapi import HTTPException

from app.whatsapp import _objects, resolve

log = logging.getLogger("uvicorn.error")


def offers(payload, route, tester, start):
    if not isinstance(payload, dict) or payload.get("object") != "whatsapp_business_account":
        return
    for entry in _objects(payload.get("entry")):
        if entry.get("id") != route.waba_id:
            continue
        for change in _objects(entry.get("changes")):
            value = change.get("value")
            if change.get("field") != "calls" or not isinstance(value, dict):
                continue
            meta = value.get("metadata")
            if (not isinstance(meta, dict) or meta.get("phone_number_id") != route.phone_number_id
                    or value.get("messaging_product") != "whatsapp" or "group_id" in value):
                continue
            for call in _objects(value.get("calls")):
                cid = call.get("id")
                if (not isinstance(cid, str) or not re.fullmatch(r"wacid\.[!-~]{1,500}", cid)
                        or call.get("direction", "USER_INITIATED") != "USER_INITIATED"
                        or "group_id" in call):
                    continue
                if call.get("event") == "terminate":
                    # Some termination notifications reverse the two participants.
                    yield cid, None, None
                    continue
                stamp, session = call.get("timestamp"), call.get("session")
                if (call.get("from") != tester or call.get("event") != "connect"
                        or not isinstance(stamp, str) or not re.fullmatch(r"[0-9]{1,11}", stamp)
                        or int(stamp) < max(route.active_from, start)
                        or not -5 <= time.time() - int(stamp) <= 30
                        or not isinstance(session, dict) or session.get("sdp_type") != "offer"):
                    continue
                sdp = session.get("sdp")
                if isinstance(sdp, str) and 0 < len(sdp) <= 32768:
                    yield cid, sdp, int(stamp)


def audio_offer(sdp):
    """Only accept single-track audio and public UDP endpoints from signed offers."""
    lines = []
    candidates = 0
    for line in sdp.splitlines():
        if line.startswith("a=candidate:"):
            fields = line.split()
            if len(fields) < 8 or fields[2].lower() != "udp":
                continue
            addr = ipaddress.ip_address(fields[4])
            if not addr.is_global or addr.is_multicast or not (fields[5] == "443" or 1024 <= int(fields[5]) <= 65535):
                continue
            candidates += 1
        lines.append(line)
    media = [line for line in lines if line.startswith("m=")]
    if len(media) != 1 or not media[0].startswith("m=audio ") or not candidates:
        raise ValueError()
    return "\r\n".join(lines) + "\r\n"


class IncomingCalls:
    def __init__(self, route, tester, start, lookup, reserve, live_key, *, receipts=None, demo=False):
        self.route, self.tester, self.start = route, tester, start
        self.lookup, self.reserve = lookup, reserve
        self.live_key = live_key
        self.receipts = receipts
        self.demo = demo
        self.active = None
        self.task = None
        self.lock = asyncio.Lock()

    def check(self):
        try:
            if self.demo:
                log.info("WhatsApp private demo calls enabled, one at a time")
                return
            log.info("WhatsApp test call allowance checked, %d attempts left", self.reserve("check"))
        except Exception:
            log.warning("WhatsApp test call allowance unavailable")

    def connection(self):
        current = resolve(self.lookup, self.route.waba_id, self.route.phone_number_id)
        if current is None or current.route != self.route:
            return None
        return current

    async def receive(self, payload, claim):
        for cid, offer, stamp in offers(payload, self.route, self.tester, self.start):
            async with self.lock:
                if offer is None:
                    if self.active == cid and self.task:
                        self.task.cancel()
                    continue
                now = time.time()
                if self.active or now < self.start or (not self.demo and now >= self.start + 86400):
                    continue
                try:
                    if self.connection() is None:
                        continue
                    if await asyncio.to_thread(self.reserve, "check") <= 0:
                        continue
                    if not await asyncio.to_thread(claim, self.route, cid):
                        continue
                except Exception:
                    raise HTTPException(503) from None
                self.active = cid
                self.call_stamp = stamp
                self.task = asyncio.create_task(self._run(cid, offer))
                self.task.add_done_callback(self._finished)
                log.info("WhatsApp test call received")

    def _finished(self, task):
        if task is self.task:
            self.active, self.task = None, None

    async def signal(self, cid, action, answer=None):
        if action not in {"pre_accept", "accept", "terminate"} or self.active != cid:
            raise ValueError()
        connection = self.connection()
        if connection is None:
            raise ValueError()
        body = {"messaging_product": "whatsapp", "call_id": cid, "action": action}
        if answer:
            body["session"] = {"sdp_type": "answer", "sdp": answer}
        async with httpx.AsyncClient(timeout=6, trust_env=False, follow_redirects=False) as client:
            result = await client.post(
                f"https://graph.facebook.com/v27.0/{self.route.phone_number_id}/calls",
                headers={"Authorization": "Bearer " + connection.token.get_secret_value()}, json=body)
            if not result.is_success:
                log.warning("WhatsApp test call %s rejected HTTP %d", action, result.status_code)
                raise ValueError()
            if result.json().get("success") is not True:
                raise ValueError()

    async def _run(self, cid, offer):
        peer = None
        receipt = None
        signalled = False
        stage = "offer"
        try:
            from aiortc import RTCConfiguration, RTCPeerConnection, RTCSessionDescription
            from app.whatsapp_call_audio import Speaker, microphone
            from app.whatsapp_live import converse

            peer = RTCPeerConnection(RTCConfiguration(iceServers=[]))
            connected = asyncio.Event()

            @peer.on("connectionstatechange")
            def on_state():
                if peer.connectionState == "connected":
                    connected.set()
                elif peer.connectionState == "failed" and self.active == cid:
                    self.task.cancel()

            async with asyncio.timeout(26):
                await peer.setRemoteDescription(RTCSessionDescription(audio_offer(offer), "offer"))
                speaker = Speaker()
                peer.addTrack(speaker)
                await peer.setLocalDescription(await peer.createAnswer())
                answer = peer.localDescription.sdp
                stage = "pre_accept"
                await self.signal(cid, "pre_accept", answer)
                signalled = True
                stage = "media connection"
                await asyncio.wait_for(connected.wait(), 12)
                stage = "live reservation"
                if await asyncio.to_thread(self.reserve, "live") <= 0:
                    return
                stage = "accept"
                await self.signal(cid, "accept", answer)
            log.info("WhatsApp test call connected")
            stage = "conversation"
            track = peer.getReceivers()[0].track
            if self.receipts:
                receipt = self.receipts.begin(self.route, self.tester, cid, self.call_stamp)
            await converse(self.live_key, self.reserve, speaker.enqueue,
                           lambda send: microphone(track, send), playback=speaker.playback, receipt=receipt)
        except asyncio.CancelledError:
            log.info("WhatsApp test call disconnected")
            raise
        except Exception as error:
            log.warning("WhatsApp test call failed at %s (%s)", stage, type(error).__name__)
        finally:
            try:
                if peer:
                    await peer.close()
                if signalled and not asyncio.current_task().cancelling():
                    try:
                        await self.signal(cid, "terminate")
                    except Exception:
                        log.warning("WhatsApp test call termination unconfirmed")
                log.info("WhatsApp test call closed")
            finally:
                if receipt:
                    await asyncio.to_thread(receipt.finish)
