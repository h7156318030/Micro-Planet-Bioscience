"""Live voice conversation, in the style of ChatGPT voice and Grok voice: the researcher talks, the agent answers in speech as it goes, and
speaking over it stops it. The provider (OpenAI Realtime, or xAI's Grok voice API) hears the microphone, decides when a turn has ended,
and speaks the answer; this module relays the audio and the events between the browser and the provider over WebSockets, so the API key
stays on this computer.

The provider's voice can call one function, ask_agent. When the researcher asks for something that needs the project (its files, papers,
databases, the web, code, the plan, an action), the voice hands the request to the full proactive agent: it runs as a task in the thread's
conversation, the same way a chat message does, and its answer goes back into the voice as the function's result. Both sides of the
conversation are written into the thread, so the chat shows what was said.

Protocol (OpenAI Realtime GA, which xAI follows): session.update, input_audio_buffer.append (base64 PCM16, 24 kHz mono), response.create,
response.cancel, conversation.item.create, and the server events response.output_audio.delta / .done, response.output_audio_transcript.done,
conversation.item.input_audio_transcription.completed, input_audio_buffer.speech_started / speech_stopped, response.created / response.done,
response.function_call_arguments.done.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import struct
import time
from typing import Any, Callable
from urllib.parse import quote

AGENT_TOOL = "ask_agent"
log = logging.getLogger("biomni.voice.live")
WAIT_S = 45.0  # how long the voice waits for the agent before it says the work is still running
SAMPLE_RATE = 24000
# What the browser may send to the provider. The session itself (instructions, tools, voice) is set by the server, never by the browser.
CLIENT_TYPES = {"input_audio_buffer.append", "input_audio_buffer.commit", "input_audio_buffer.clear", "conversation.item.create",
                "response.create", "response.cancel"}

# The services a live voice can use. Each one says how it is reached:
#   auth    "bearer" (Authorization: Bearer <key>) or "api-key" (an api-key header, as Azure uses);
#   dialect "ga"   the OpenAI Realtime protocol as it is now (response.output_audio.*), or
#           "beta" the older event names some compatible services still send (response.audio.*), turned into the new names on arrival.
# A service the researcher adds is kept in the voice settings with the same fields (see providers_for).
PROVIDERS: dict[str, dict[str, Any]] = {
    "openai": {
        "label": "OpenAI Realtime",
        "url": "wss://api.openai.com/v1/realtime",
        "models": ["gpt-realtime", "gpt-realtime-2", "gpt-realtime-mini"],
        "default_model": "gpt-realtime",
        "voices": ["marin", "cedar", "alloy", "ash", "ballad", "coral", "echo", "sage", "shimmer", "verse"],
        "default_voice": "marin",
        "transcribe": "gpt-4o-transcribe",
        "fallback": {"default": "marin"},
        "auth": "bearer", "dialect": "ga", "voice_ids": True, "url_required": False, "custom": False, "note": "",
    },
    "xai": {
        "label": "xAI Grok Voice",
        "url": "wss://api.x.ai/v1/realtime",
        "models": ["grok-voice-latest", "grok-voice-3.0"],
        "default_model": "grok-voice-latest",
        "voices": ["eve", "ara", "leo", "rex", "sal", "carina", "zagan", "helix", "orion", "luna", "iris", "altair", "zenith", "perseus",
                   "helios", "lux", "kepler", "rigel", "cosmo", "celeste", "ursa", "sirius", "lumen", "castor", "naksh", "atlas"],
        "default_voice": "eve",
        "transcribe": "grok-transcribe",
        "fallback": {"default": "ara"},
        "auth": "bearer", "dialect": "ga", "voice_ids": False, "url_required": False, "custom": False, "note": "",
    },
    "azure": {
        "label": "Azure OpenAI Realtime",
        "url": "",  # the researcher's own resource: wss://<resource>.openai.azure.com/openai/v1/realtime
        "models": [],  # the deployment names of the resource, typed in
        "default_model": "",
        "voices": ["alloy", "ash", "ballad", "coral", "echo", "sage", "shimmer", "verse", "marin", "cedar"],
        "default_voice": "alloy",
        "transcribe": "gpt-4o-transcribe",
        "fallback": {"default": "alloy"},
        "auth": "api-key", "dialect": "ga", "voice_ids": False, "url_required": True, "custom": False,
        "note": "Give the address of your resource and the name of a realtime deployment.",
    },
    "dashscope": {
        "label": "阿里云百炼 Qwen-Omni",
        "url": "wss://dashscope.aliyuncs.com/api-ws/v1/realtime",
        "models": ["qwen3-omni-flash-realtime"],
        "default_model": "qwen3-omni-flash-realtime",
        "voices": ["Cherry", "Tina", "Ethan", "Serena"],
        "default_voice": "Cherry",
        "transcribe": "",  # the service hears the speech itself
        "fallback": {"default": "Cherry"},
        "auth": "bearer", "dialect": "beta", "voice_ids": False, "url_required": False, "custom": False,
        "note": "Not yet checked against the live service: run “Test connection” after saving the key.",
    },
    "stepfun": {
        "label": "阶跃星辰 StepFun",
        "url": "wss://api.stepfun.com/v1/realtime",
        "models": ["step-audio-2", "step-1o-audio"],
        "default_model": "step-audio-2",
        "voices": [],  # the voice names are typed in under the service (or left empty for its default)
        "default_voice": "",
        "transcribe": "",
        "fallback": {},
        "auth": "bearer", "dialect": "ga", "voice_ids": False, "url_required": False, "custom": False,
        "note": "Not yet checked against the live service: run “Test connection” after saving the key.",
    },
    "zhipu": {
        "label": "智谱 GLM-Realtime",
        "url": "wss://open.bigmodel.cn/api/paas/v4/realtime",
        "models": ["glm-realtime-flash", "glm-realtime-air"],
        "default_model": "glm-realtime-flash",
        "voices": [],
        "default_voice": "",
        "transcribe": "",
        "fallback": {},
        "auth": "bearer", "dialect": "ga", "voice_ids": False, "url_required": False, "custom": False,
        "note": "Not yet checked against the live service: run “Test connection” after saving the key.",
    },
    "volc": {
        # 豆包实时语音（端到端全双工，Seeduplex 1.2.6.1）: a JSON-event protocol on its own endpoint, authenticated by one X-Api-Key header.
        "label": "火山引擎 豆包实时语音（端到端）",
        "url": "wss://openspeech.bytedance.com/api/v3/duplex/realtime/dialogue",
        "models": ["1.2.6.1"],
        "default_model": "1.2.6.1",
        "voices": ["zh_female_vv_jupiter_bigtts"],  # the one voice named in the docs; the voice list is at docs/6561/1257544
        "default_voice": "zh_female_vv_jupiter_bigtts",
        "transcribe": "",  # the service hears the speech itself
        "fallback": {"default": "zh_female_vv_jupiter_bigtts"},
        "auth": "x-api-key", "dialect": "duplex", "voice_ids": False, "url_required": False, "custom": False,
        "note": "Key from the Volcengine console (API Key management). Run “Test connection” after saving it.",
    },
}

# The duplex protocol (Volcengine Seeduplex): the microphone is sent as 16 kHz PCM in 20 ms frames, the voice comes back as 24 kHz PCM.
DUPLEX_IN_RATE = 16000
DUPLEX_FRAME_S = 0.02
DUPLEX_MODEL_DEFAULT = "1.2.6.1"

# The names some compatible services send, and the names this module works with (the GA ones).
BETA_EVENTS = {
    "response.audio.delta": "response.output_audio.delta",
    "response.audio.done": "response.output_audio.done",
    "response.audio_transcript.delta": "response.output_audio_transcript.delta",
    "response.audio_transcript.done": "response.output_audio_transcript.done",
}


def normalize_event(ev: dict[str, Any]) -> dict[str, Any]:
    """An event from the service in the names this module and the browser use (the older names become the current ones)."""
    kind = ev.get("type")
    if kind in BETA_EVENTS:
        return {**ev, "type": BETA_EVENTS[kind]}
    return ev


def normalize_duplex(ev: dict[str, Any]) -> dict[str, Any]:
    """A duplex (Seeduplex) event in the names the relay uses: the spoken text becomes the transcript, and the start of the voice counts as a
    response starting (the relay waits for the voice to finish before it sends a tool result)."""
    kind = ev.get("type")
    if kind == "conversation.item.input_audio_transcription.completed":  # the researcher's words are in "text" here, not "transcript"
        return {**ev, "transcript": str(ev.get("transcript") or ev.get("text") or "")}
    if kind == "response.output_text.done":
        return {**ev, "type": "response.output_audio_transcript.done", "transcript": str(ev.get("transcript") or ev.get("text") or "")}
    if kind == "response.output_audio.started":
        return {**ev, "type": "response.created"}
    return ev


def resample_pcm16(raw: bytes, src: int, dst: int) -> bytes:
    """Little-endian 16-bit mono PCM from one rate to another (linear interpolation; enough for speech)."""
    n = len(raw) // 2
    if n == 0 or src == dst:
        return raw[: 2 * n]
    samples = struct.unpack(f"<{n}h", raw[: 2 * n])
    out_n = int(n * dst / src)
    out = []
    for i in range(out_n):
        pos = i * src / dst
        j = int(pos)
        frac = pos - j
        a = samples[min(j, n - 1)]
        b = samples[min(j + 1, n - 1)]
        out.append(int(a + (b - a) * frac))
    return struct.pack(f"<{out_n}h", *out)


def duplex_frames(audio_b64: str, src: int = SAMPLE_RATE) -> list[str]:
    """The browser's audio chunk (base64 PCM16 at `src`) as base64 frames of 20 ms at 16 kHz, the size the duplex service expects."""
    if not audio_b64:
        return []
    raw = resample_pcm16(base64.b64decode(audio_b64), src, DUPLEX_IN_RATE)
    step = int(DUPLEX_IN_RATE * DUPLEX_FRAME_S) * 2  # 640 bytes
    return [base64.b64encode(raw[i:i + step]).decode("ascii") for i in range(0, len(raw), step)]


def providers_for(custom: Any = ()) -> dict[str, dict[str, Any]]:
    """The built-in services and the researcher's own (the ones saved in the voice settings). A saved one with a built-in name is ignored."""
    out = dict(PROVIDERS)
    for c in custom or []:
        if isinstance(c, dict) and c.get("id") and c["id"] not in PROVIDERS:
            out[str(c["id"])] = c
    return out


def _spec(provider: Any, custom: Any = ()) -> dict[str, Any]:
    """The definition of a service, given by its id or as its own definition."""
    if isinstance(provider, dict):
        return provider
    return providers_for(custom)[str(provider)]


class LiveError(RuntimeError):
    """A reason the live voice cannot start (no key, an unknown provider); the page shows it."""


def provider_or_default(name: str, custom: Any = ()) -> str:
    return name if name in providers_for(custom) else "openai"


def voice_for(provider: Any, voice: str, role_id: str = "") -> Any:
    """The voice the service is given: the role's own voice when that service has it, a custom voice of OpenAI's form (voice_...), or the
    service's voice for this role. A service with no list of voices gets the role's voice as it is (or none, when it has none)."""
    p = _spec(provider)
    if not p["voices"]:
        return voice or p.get("default_voice") or ""
    if voice in p["voices"]:
        return voice
    if p.get("voice_ids") and re.fullmatch(r"voice_[A-Za-z0-9]{3,40}", voice or ""):
        return {"id": voice}
    return p["fallback"].get(role_id, p["default_voice"])


def instructions(project_name: str, role: dict[str, Any]) -> str:
    """What the voice is told about its part. The style of the chosen voice role is added at the end."""
    style = str(role.get("style") or "").strip()
    text = (
        f'You are the Micro-Planet Bioscience proactive research partner of the project "{project_name}", in a live voice conversation with the researcher. '
        "Talk the way a thoughtful colleague talks on a call, like ChatGPT, Claude or Grok in voice mode: respond to what the researcher actually "
        "said, share a view when it helps, ask one follow-up question when it moves the thinking on, and let the conversation flow. "
        "Do not open with offers of help, do not say you are listening, and do not ask what they want at the end of each turn. "
        "Keep each turn short, one or two sentences, and never read lists, code, links or markdown aloud. "
        "You are also how the researcher gives work to the agent by voice: the agent has the project's files, papers, databases, web search, "
        "code, plan and tasks, and it can do things. Whenever the researcher asks you to find, look up, check, search, read, write, run, "
        "analyse, make, change, remember, schedule or do anything, or asks about facts that may be current (weather, news, papers, data), do not "
        "answer from memory and do not only talk about it: call the function ask_agent at once with the request written in full, in the "
        "researcher's words, then say the result naturally in your own words. Say in a few words that you are on it while it runs. "
        "Answer yourself only greetings, thanks, opinions, and plain general knowledge that needs no lookup. "
        "Reply in the researcher's language."
    )
    return text + (f" Speaking style: {style}" if style else "")


def session_update(provider: Any, *, instructions: str, voice: Any, transcribe: str, silence_ms: int, custom: Any = ()) -> dict[str, Any]:
    """The session the service is given: the voice, the instructions, the function ask_agent, the audio formats and the turn detection."""
    p = _spec(provider, custom)
    tool = {
        "type": "function",
        "name": AGENT_TOOL,
        "description": ("Hand a request to the researcher's proactive agent, which works with the project's files, papers, databases, the web, "
                        "code and plan, and can change the plan or start tasks. Returns the agent's result."),
        "parameters": {"type": "object", "properties": {"request": {"type": "string", "description": "The researcher's request, written in full: "
                       "what to find, check, change or do, with the names and details they gave."}}, "required": ["request"],
                       "additionalProperties": False},
    }
    if p.get("dialect") == "duplex":  # Seeduplex: session.create with the model, the audio formats and the voice; the tool is the same JSON Schema
        audio_out: dict[str, Any] = {"format": {"type": "pcm_s16le", "rate": SAMPLE_RATE}}
        if voice:
            audio_out["voice"] = voice
        return {"type": "session.create", "session": {
            "model": p.get("default_model") or DUPLEX_MODEL_DEFAULT, "instructions": instructions, "tools": [tool],
            "audio": {"input": {"format": {"type": "pcm", "rate": DUPLEX_IN_RATE}}, "output": audio_out},
        }}
    if p.get("dialect") == "beta":  # the older session shape: flat fields and pcm16 formats
        session: dict[str, Any] = {
            "modalities": ["text", "audio"], "instructions": instructions, "tools": [tool], "tool_choice": "auto",
            "input_audio_format": "pcm16", "output_audio_format": "pcm16",
            "turn_detection": {"type": "server_vad", "threshold": 0.5, "prefix_padding_ms": 300, "silence_duration_ms": int(silence_ms)},
        }
        if voice:
            session["voice"] = voice
        if transcribe:
            session["input_audio_transcription"] = {"model": transcribe}
        return {"type": "session.update", "session": session}
    session = {
        "instructions": instructions,
        "tools": [tool],
        "tool_choice": "auto",
        "audio": {
            "input": {"format": {"type": "audio/pcm", "rate": SAMPLE_RATE}},
            "output": {"format": {"type": "audio/pcm", "rate": SAMPLE_RATE}},
        },
    }
    if transcribe:
        session["audio"]["input"]["transcription"] = {"model": transcribe}
    if voice:
        session["audio"]["output"]["voice"] = voice
    if p.get("dialect") == "ga" and not p["url"].startswith("wss://api.x.ai"):  # the GA session names its type; xAI's session does not
        session["type"] = "realtime"
        session["output_modalities"] = ["audio"]
        session["audio"]["input"]["turn_detection"] = {
            "type": "server_vad", "create_response": True, "interrupt_response": True,
            "silence_duration_ms": int(silence_ms), "threshold": 0.5, "prefix_padding_ms": 300,
        }
    else:
        session["audio"]["input"]["turn_detection"] = {"type": "server_vad"}
    return {"type": "session.update", "session": session}


def auth_headers(p: dict[str, Any], key: str) -> dict[str, str]:
    """The header that carries the key: a bearer token, or an api-key header (Azure)."""
    if p.get("auth") == "api-key":
        return {"api-key": key}
    if p.get("auth") == "x-api-key":  # Volcengine's duplex service
        return {"X-Api-Key": key}
    return {"Authorization": f"Bearer {key}"}


def run_agent(project_id: str, thread_id: str, request: str, now: float | None = None) -> tuple[str, str]:
    return "done", "Live voice assistant is not enabled in this build."


def watch_task(task_id: str, on_done: Callable[[str], None]) -> None:
    return None


def running_tasks(thread_id: str) -> list[str]:
    return []


def spoken_report(answer: str, limit: int = 300) -> str:
    """A finished task's answer as it is said in a few seconds: the marks of markdown, links and code left out, cut at the end of a sentence."""
    from biomni_ui.voice import engines

    said = " ".join(engines.speakable(answer).split())
    cut = said[:limit]
    end = max(cut.rfind(c) for c in "。！？.!?")
    if end > 40:
        cut = cut[: end + 1]
    return "任务完成了。" + cut


def persist_to(thread_id: str) -> Callable[[str, str], None]:
    def write(role: str, text: str) -> None:
        return None

    return write


class LiveRelay:
    """One live voice session: the browser on one side, the provider on the other. `browser_in` holds the browser's messages as text, and
    `browser_out` receives what goes back to it (dicts). The provider connection is opened with `connect` (websockets.connect by default)."""

    def __init__(self, *, url: str, headers: dict[str, str], session: dict[str, Any], project_id: str, thread_id: str,
                 persist: Callable[[str, str], None], run_agent_fn: Callable[..., tuple[str, str]] = run_agent,
                 watch: Callable[[str, Callable[[str], None]], None] = watch_task, connect: Any = None,
                 tasks_fn: Callable[[str], list[str]] = running_tasks):
        self.url = url
        self.headers = headers
        self.session = session
        self.duplex = session.get("type") == "session.create"  # the Seeduplex protocol (see session_update)
        self.next_frame_at = 0.0  # when the next 20 ms frame is due: the frames keep to real time on the event loop's clock
        self.project_id = project_id
        self.thread_id = thread_id
        self.persist = persist
        self.run_agent = run_agent_fn
        self.watch = watch
        self.tasks_fn = tasks_fn  # the tasks of the thread that are running: each is watched, and its result is spoken when it ends
        self._watched: set[str] = set()
        self.connect = connect
        self.loop: asyncio.AbstractEventLoop | None = None
        self.results: asyncio.Queue[str] = asyncio.Queue()
        self.idle = asyncio.Event()  # set while the provider is not speaking a response
        self.idle.set()
        self.quiet = asyncio.Event()  # set while the researcher is not speaking: a report or a tool result is not spoken over them
        self.quiet.set()
        self._tool_tasks: set[asyncio.Task] = set()

    async def run(self, browser_in: asyncio.Queue, browser_out: asyncio.Queue) -> None:
        import websockets

        connect = self.connect or websockets.connect
        self.loop = asyncio.get_running_loop()
        async with connect(self.url, additional_headers=self.headers) as up:
            await up.send(json.dumps(self.session))
            await browser_out.put({"type": "biomni.ready", "thread_id": self.thread_id})
            tasks = [asyncio.create_task(self._from_browser(browser_in, up)),
                     asyncio.create_task(self._from_upstream(up, browser_out)),
                     asyncio.create_task(self._from_results(up, browser_out))]
            try:
                done, _pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for t in tasks + list(self._tool_tasks):
                    t.cancel()
            for t in done:
                if not t.cancelled() and t.exception() is not None:
                    raise t.exception()
        await browser_out.put({"type": "biomni.closed"})

    async def _from_browser(self, browser_in: asyncio.Queue, up: Any) -> None:
        while True:
            raw = await browser_in.get()
            if raw is None:
                return
            try:
                msg = json.loads(raw)
            except (TypeError, ValueError):
                continue
            kind = msg.get("type") if isinstance(msg, dict) else None
            if kind == "biomni.close":
                return
            if kind not in CLIENT_TYPES:
                continue
            if self.duplex:
                if kind == "input_audio_buffer.append":  # 24 kHz from the browser; the service takes 16 kHz frames of 20 ms, in real time
                    loop = asyncio.get_running_loop()
                    for frame in duplex_frames(str(msg.get("audio") or ""), SAMPLE_RATE):
                        now = loop.time()
                        if self.next_frame_at < now - DUPLEX_FRAME_S:  # after a gap the clock starts again, so frames are not bunched up
                            self.next_frame_at = now
                        if self.next_frame_at > now:
                            await asyncio.sleep(self.next_frame_at - now)
                        # Each frame is due at a fixed point on the clock, so a late wake-up does not slow the stream down: a sleep of 20 ms
                        # took about 31 ms on Windows, which sent the audio too slowly for the service.
                        await up.send(json.dumps({"type": "input_audio_buffer.append", "audio": frame}))
                        self.next_frame_at += DUPLEX_FRAME_S
                    continue
                if kind == "response.create":  # the service answers each turn on its own; there is no response to request
                    continue
            if kind == "conversation.item.create":  # words typed during the voice conversation are kept in the thread too
                item = msg.get("item") or {}
                text = " ".join(str(p.get("text") or "") for p in item.get("content") or [] if p.get("type") == "input_text").strip()
                if text and item.get("role") == "user":
                    self.persist("user", text)
            await up.send(json.dumps(msg))

    async def _from_upstream(self, up: Any, browser_out: asyncio.Queue) -> None:
        async for raw in up:
            try:
                ev = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if not isinstance(ev, dict):
                continue
            ev = normalize_event(ev)
            if self.duplex:
                ev = normalize_duplex(ev)
            kind = str(ev.get("type") or "")
            if kind == "error":  # kept in the server log too: the page shows only that something stopped
                log.warning("live voice: the service reported an error: %s", str(ev.get("error") or ev)[:300])
            if kind in ("input_audio_buffer.speech_started", "conversation.item.input_audio_transcription.started"):
                self.quiet.clear()  # the researcher began to speak (the service stops its own speech at once)
            elif kind in ("input_audio_buffer.speech_stopped", "conversation.item.input_audio_transcription.completed"):
                self.quiet.set()
            if kind == "response.created":
                self.idle.clear()
            elif kind == "response.done":
                self.idle.set()
            if kind == "response.function_call_arguments.done":
                # The duplex service lists its calls in "items" ({call_id, name, arguments}); the others send one call with its fields on the event.
                calls = [c for c in (ev.get("items") or []) if isinstance(c, dict)] or [ev]
                started = False
                for call in calls:
                    if call.get("name") == AGENT_TOOL:
                        task = asyncio.create_task(self._tool(call, up, browser_out))
                        self._tool_tasks.add(task)
                        task.add_done_callback(self._tool_tasks.discard)
                        started = True
                if started:
                    continue
            if kind == "conversation.item.input_audio_transcription.completed":
                text = str(ev.get("transcript") or "").strip()
                if text:
                    self.persist("user", text)
            elif kind == "response.output_audio_transcript.done":
                text = str(ev.get("transcript") or "").strip()
                if text:
                    self.persist("assistant", text)
            await browser_out.put(ev)

    async def _tool(self, ev: dict[str, Any], up: Any, browser_out: asyncio.Queue) -> None:
        call_id = str(ev.get("call_id") or "")
        try:
            args = json.loads(ev.get("arguments") or "{}")
        except (TypeError, ValueError):
            args = {}
        request = str(args.get("request") or "").strip() if isinstance(args, dict) else ""
        await browser_out.put({"type": "biomni.tool", "name": AGENT_TOOL, "status": "running", "request": request[:300]})
        status = "failed"
        if not request:
            output = "Say what the agent should do."
        else:
            try:
                status, value = await asyncio.to_thread(self.run_agent, self.project_id, self.thread_id, request)
            except Exception as e:  # reported to the voice as a failed step, the conversation goes on
                status, value = "failed", f"The agent could not start: {e}"
            if status == "pending":
                task_id = value
                self.watch(task_id, lambda answer: self.loop.call_soon_threadsafe(self.results.put_nowait, answer))
                output = ("The work is still running. Its result will be given to the researcher when it is ready. "
                          "Tell them briefly that you are still on it.")
            else:
                output = value
        await self._watch_tasks()
        await self._wait_turn()
        if self.duplex:
            await up.send(json.dumps({"type": "conversation.item.create", "items": [
                {"call_id": call_id, "role": "tool", "content": [{"type": "input_text", "text": output}]}]}))
        else:
            await up.send(json.dumps({"type": "conversation.item.create",
                                      "item": {"type": "function_call_output", "call_id": call_id, "output": output}}))
            await up.send(json.dumps({"type": "response.create"}))
        await browser_out.put({"type": "biomni.tool", "name": AGENT_TOOL, "status": "pending" if status == "pending" else "done"})

    async def _wait_turn(self, limit: float = 20.0) -> None:
        """Waits until the service is not speaking and the researcher is not speaking, so that a result never talks over either. A researcher
        who talks on for a long time does not hold the result back for ever: after `limit` seconds it goes in."""
        try:
            await asyncio.wait_for(self.quiet.wait(), limit)
        except asyncio.TimeoutError:
            self.quiet.set()
        await self.idle.wait()

    async def _watch_tasks(self) -> None:
        """Every task the main agent started in this thread is followed, so that its result is spoken to the researcher when it ends (the
        agent's reply to the request says only that the work was started)."""
        try:
            ids = await asyncio.to_thread(self.tasks_fn, self.thread_id)
        except Exception:  # the report is a convenience: a failed look at the tasks does not stop the conversation
            log.warning("live voice: the running tasks could not be listed", exc_info=True)
            return
        for task_id in ids:
            if task_id not in self._watched:
                self._watched.add(task_id)
                self.watch(task_id, lambda answer: self.loop.call_soon_threadsafe(self.results.put_nowait, answer))

    async def _from_results(self, up: Any, browser_out: asyncio.Queue) -> None:
        while True:
            answer = await self.results.get()
            await self._wait_turn()
            if self.duplex:  # the service speaks the text it is given; the result is shortened to what can be spoken
                await up.send(json.dumps({"type": "speech_text_buffer.commit", "text": spoken_report(answer)}))
            else:
                await up.send(json.dumps({"type": "response.create", "response": {"instructions": (
                    "The agent has finished the work you handed it. Tell the researcher its result now, briefly, in your own spoken words, "
                    "without reading markdown or lists aloud. The result: " + answer[:3000])}}))
            await browser_out.put({"type": "biomni.tool", "name": AGENT_TOOL, "status": "done"})


def connection(cfg: dict[str, Any], provider: str | None = None) -> dict[str, Any]:
    """What a connection to a service needs: its address, the header with the key (kept here, never sent to the browser), its voice and the
    session. Raises LiveError with the reason when something is missing (the key, the address, the model)."""
    from biomni_ui.core import voice_settings

    custom = cfg.get("live_custom") or []
    pid = provider_or_default(str(provider or cfg.get("live_provider") or "openai"), custom)
    p = providers_for(custom)[pid]
    key = str((cfg.get("live_keys") or {}).get(pid) or (cfg.get("api_key") if pid == "openai" else "") or "")
    if not key:
        raise LiveError(f"Add the {p['label']} key in Settings → Voice first.")
    own = bool(p.get("custom") or p.get("url_required"))  # only these take the researcher's own address
    base = str((cfg.get("live_base") if own else "") or p["url"]).rstrip("/")
    if not base:
        raise LiveError(f"Give the address of your {p['label']} service in Settings → Voice first.")
    model = str((cfg.get("live_model") if pid == cfg.get("live_provider") else "") or p["default_model"] or "").strip()
    if not model:
        raise LiveError(f"Name the model or deployment for {p['label']} in Settings → Voice first.")
    role = voice_settings.role(cfg)
    voice = voice_for(p, str(role.get("voice") or ""), str(role.get("id") or ""))
    # The duplex service takes its model in the session, not in the address.
    url = base if p.get("dialect") == "duplex" else f"{base}?model={quote(model)}"
    return {"provider": pid, "label": p["label"], "url": url, "headers": auth_headers(p, key),
            "p": p, "voice": voice, "custom": custom}


def prepare(project_id: str, thread_id: str = "") -> dict[str, Any]:
    """What a live session needs before it starts."""
    from biomni_ui.core import voice_settings

    cfg = voice_settings.load()
    spec = connection(cfg)
    p = spec["p"]
    role = voice_settings.role(cfg)
    session = session_update(p, instructions=instructions(project_id or "Quick tasks", role), voice=spec["voice"], transcribe=p.get("transcribe") or "",
                             silence_ms=int(cfg.get("live_vad_ms") or 500), custom=spec["custom"])
    return {"url": spec["url"], "headers": spec["headers"], "session": session,
            "thread_id": thread_id or "default", "provider": spec["provider"], "voice": spec["voice"] if isinstance(spec["voice"], str) else str(spec["voice"])}


def test_connection(cfg: dict[str, Any], provider: str | None = None, timeout: float = 12.0) -> dict[str, Any]:
    """Opens a connection to the service with the saved key and the session it would get, and says whether the service accepted it. Nothing is
    spoken and nothing is recorded; the key is not put in any message."""
    try:
        spec = connection(cfg, provider)
    except LiveError as e:
        return {"ok": False, "message": str(e)}
    from biomni_ui.core import voice_settings

    p = spec["p"]
    role = voice_settings.role(cfg)
    session = session_update(p, instructions="Connection test.", voice=spec["voice"], transcribe=p.get("transcribe") or "",
                             silence_ms=int(cfg.get("live_vad_ms") or 500), custom=spec["custom"])
    try:
        from websockets.sync.client import connect as sync_connect

        with sync_connect(spec["url"], additional_headers=spec["headers"], open_timeout=timeout, close_timeout=2) as ws:
            ws.send(json.dumps(session))
            end = time.time() + timeout
            while time.time() < end:
                try:
                    raw = ws.recv(timeout=max(0.1, end - time.time()))
                except TimeoutError:
                    break
                try:
                    ev = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                kind = str((ev or {}).get("type") or "")
                if kind in ("session.created", "session.updated"):
                    return {"ok": True, "message": f"{spec['label']} accepted the session."}
                if kind == "error":
                    detail = str(((ev.get("error") or {}).get("message")) or "the service refused the session")
                    return {"ok": False, "message": f"{spec['label']}: {detail[:200]}"}
            return {"ok": False, "message": f"{spec['label']} did not answer within {int(timeout)} seconds."}
    except Exception as e:  # the address, the network or the service: the reason is the exception's name, never the key
        from websockets.exceptions import ConnectionClosed

        if isinstance(e, ConnectionClosed):
            return {"ok": False, "message": f"{spec['label']} closed the connection without accepting the session."}
        return {"ok": False, "message": f"{spec['label']} could not be reached ({type(e).__name__})."}
