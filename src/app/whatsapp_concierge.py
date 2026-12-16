"""One test customer talking to BLAM8's public, read-only product assistant."""
import logging
import threading
import time

import httpx

from app import whatsapp_voice
from app.whatsapp import InboundText, InboundVoice, Lookup, Route, mark_read_and_typing, resolve

log = logging.getLogger("uvicorn.error")
ASK = "https://blam8.com/concierge/ask"
UNAVAILABLE = "I couldn't get an answer from BLAM8 just now. Please try the website."
WEB_ONLY = "Please use the chat at https://blam8.com for support tickets. Nothing was submitted here."
LIMIT = "The five-question WhatsApp test has finished. You can still send ping."
HISTORY_SECONDS = 1800

# Only an existing, successfully exercised pilot can enrol. A lost/empty store
# must not renew the paid allowance. The pre-activation claim is never renewable
# by a new message (timestamps come from Redis). No message content is stored.
_ALLOW = """
local now = tonumber(redis.call('TIME')[1])
local start = tonumber(ARGV[1])
if now < start or now >= start + 86400 then return 0 end
local left = redis.call('GET', KEYS[2])
if not left then
    if redis.call('ZCOUNT', KEYS[1], '-inf', '(' .. ARGV[1]) == 0 then return 0 end
    redis.call('SET', KEYS[2], ARGV[3], 'EXAT', start + 86500)
end
if ARGV[2] == 'stop' then
    redis.call('SET', KEYS[2], -1, 'KEEPTTL')
    return -1
end
local remaining = tonumber(redis.call('GET', KEYS[2]))
if remaining <= 0 then return remaining end
local state = KEYS[3] and redis.call('GET', KEYS[3])
-- An explicit probe revision can run once across workers and restarts.
-- Only an already failed check with all three answers untouched is eligible.
local attempt = string.match(ARGV[2], '^probe:([12])$')
if attempt then
    local previous = attempt == '1' and 'verifying' or 'probe:1'
    if state ~= previous or remaining ~= 3 then return 0 end
    redis.call('SET', KEYS[3], ARGV[2], 'KEEPTTL')
    return 1
end
local verified = string.match(ARGV[2], '^verified:([12])$')
if verified then
    if state ~= 'probe:' .. verified or remaining ~= 3 then return 0 end
    redis.call('SET', KEYS[3], 'ready', 'KEEPTTL')
    return 1
end
if ARGV[2] == 'check' then
    if state and state ~= 'ready' then return 0 end
    return remaining
end
if ARGV[2] == 'live' then
    if state == 'ready' then
        redis.call('SET', KEYS[3], 'spent', 'KEEPTTL')
        return remaining
    end
    if not KEYS[3] or not redis.call('SET', KEYS[3], 1, 'NX', 'EXAT', start + 86500) then return 0 end
    return remaining
end
if ARGV[2] ~= 'ask' then return 0 end
return redis.call('DECR', KEYS[2]) + 1
"""


def allowance(url, scope, start, *, calls=False):
    from redis import Redis
    store = Redis.from_url(url, socket_connect_timeout=3, socket_timeout=3)

    counter = ("wa:call-questions:" if calls else "wa:questions:") + scope

    keys = ["wa:pilot:" + scope, counter]
    if calls:
        keys.append("wa:live-used:" + scope)

    def reserve(command):
        return store.eval(_ALLOW, len(keys), *keys, start, command, 3 if calls else 5)

    return reserve


def demo_access(url, scope, *, calls=False):
    """Standing permission for the one configured tester, separate from trial counters."""
    if calls:
        # IncomingCalls checks the signed offer and claims its ID in Redis.
        # Each conversation has its own three-question and audio limits.
        return lambda command: int(command in ("check", "live", "ask"))

    from redis import Redis
    store = Redis.from_url(url, socket_connect_timeout=3, socket_timeout=3)
    stopped = "wa:demo-stop:" + scope
    trial = "wa:questions:" + scope

    def reserve(command):
        if command == "stop":
            store.set(stopped, "1")
            return -1
        if command == "start":
            store.set(stopped, "0")
            return 1
        if command not in ("check", "ask"):
            return 0
        state, previous = store.mget(stopped, trial)
        if state is None and previous == b"-1":
            store.set(stopped, "1", nx=True)
            return -1
        return -1 if state == b"1" else 1

    return reserve


def _begin_reply(lookup, message):
    """A changed grant stops the turn. Indicator failures alone never block the answer."""
    try:
        response = mark_read_and_typing(lookup, message)
        if response is None:
            return False
        if response.is_success and response.json() == {"success": True}:
            log.info("WhatsApp test read and typing accepted by Graph")
            return True
    except (httpx.HTTPError, ValueError, RecursionError):
        pass
    log.warning("WhatsApp test read and typing unconfirmed")
    return True


def public_reply(response):
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError()
    if data.get("ticket") is not None or data.get("ticket_status") is not None:
        return WEB_ONLY
    reply = data.get("reply")
    if (not isinstance(reply, str) or not 1 <= len(reply.strip()) <= 1400
            or reply.strip().startswith(("{", "[", "```"))):
        raise ValueError()
    reply.encode("utf-8")
    return reply.strip()


class PilotChat:
    """One server-selected test grant and sender per instance, with no owner tools."""

    def __init__(self, route: Route, tester: str, start: int, reserve, *, demo=False):
        self.route = route
        self.tester = tester
        self.start = start
        self.reserve = reserve
        self.demo = demo
        self.lock = threading.Lock()
        self.history = {}
        self.session = httpx.Client(timeout=50, follow_redirects=False, trust_env=False)

    def check(self):
        try:
            left = self.reserve("check")
        except Exception:
            log.warning("WhatsApp test allowance unavailable")
            return
        if self.demo:
            log.info("WhatsApp private demo chat %s", "enabled" if left > 0 else "paused")
        else:
            log.info("WhatsApp test Concierge allowance checked, %d attempts left", max(left, 0))

    def accepts(self, message):
        now = time.time()
        return (message.route == self.route and message.sender == self.tester
                and self.start <= min(message.timestamp, now)
                and (self.demo or max(message.timestamp, now) < self.start + 86400))

    def _forget(self, stamp):
        with self.lock:
            self.history.pop(stamp, None)

    def _remember(self, question, reply):
        stamp = time.monotonic()
        self.history[stamp] = (question, reply)
        if len(self.history) > 4:
            del self.history[min(self.history)]
        expiry = threading.Timer(HISTORY_SECONDS, self._forget, args=(stamp,))
        expiry.daemon = True
        expiry.start()

    def _ask(self, question):
        turns = []
        for stamp, (prompt, reply) in self.history.items():
            if time.monotonic() - stamp < HISTORY_SECONDS:
                turns.extend([{"role": "user", "content": prompt},
                              {"role": "assistant", "content": reply}])
        if self.demo and not turns:
            # The anonymous website session ends with the conversation (reset or inactivity).
            self.session.cookies.clear()
        response = self.session.post(ASK, json={"question": question, "history": turns})
        return public_reply(response)

    def respond(self, lookup: Lookup, message: InboundText | InboundVoice, send):
        # Serialize reads, public calls and receipts on this one test conversation.
        with self.lock:
            if not self.accepts(message) or time.time() - message.timestamp > 900:
                return
            route = message.route
            current = resolve(lookup, route.waba_id, route.phone_number_id)
            if current is None or current.route != route:
                return
            if isinstance(message, InboundVoice):
                try:
                    left = self.reserve("check")
                except Exception:
                    log.warning("WhatsApp test allowance unavailable")
                    return
                if left <= 0:
                    if left == 0:
                        send(lookup, message, LIMIT)
                    return
                question = whatsapp_voice.transcript(current, message)
                if not question:
                    send(lookup, message, "I couldn't transcribe that. Please try a clear English "
                         "voice note under 30 seconds, or type your question.")
                    return
                # Control commands must be deliberately typed, never inferred from speech.
                command = ""
            else:
                question = message.body.strip()
                command = question.casefold()
            if self.demo and command == "start":
                try:
                    self.reserve("start")
                except Exception:
                    log.warning("WhatsApp demo chat resume unavailable")
                    return
                send(lookup, message, "Demo chat is on.")
                return
            if command in ("stop", "reset"):
                self.history.clear()
                if command == "reset":
                    send(lookup, message, "Chat history cleared." if self.demo else
                         "Chat history cleared. Your test allowance stays the same.")
                    return
            if len(question) > 1000:
                send(lookup, message, "Please keep your question to 1,000 characters or fewer.")
                return
            try:
                remaining = self.reserve("stop" if command == "stop" else "ask")
            except Exception:
                log.warning("WhatsApp test allowance unavailable")
                return
            if remaining < 0:
                return
            if not remaining:
                send(lookup, message, LIMIT)
                return
            if not _begin_reply(lookup, message):
                return
            try:
                answer = self._ask(question)
            except (httpx.HTTPError, ValueError, RecursionError):
                log.warning("WhatsApp test Concierge unavailable")
                send(lookup, message, UNAVAILABLE)
                return
            if self.demo:
                log.info("WhatsApp private demo Concierge returned text")
            else:
                log.info("WhatsApp test Concierge returned text, %d attempts left", remaining - 1)
            if send(lookup, message, answer) and answer != WEB_ONLY:
                self._remember(question, answer)
