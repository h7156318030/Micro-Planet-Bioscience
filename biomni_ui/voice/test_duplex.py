"""The Volcengine duplex (Seeduplex) dialect of the live voice: the session it is given, its address and header, the audio it gets, and the
events it sends back. The network is not used here; the live connection is checked by Settings → Voice → Test connection."""

from __future__ import annotations

import base64
import struct
import unittest

from biomni_ui.voice import live


def pcm(samples: list[int]) -> bytes:
    return struct.pack(f"<{len(samples)}h", *samples)


class DuplexProvider(unittest.TestCase):
    def setUp(self):
        self.p = live.PROVIDERS["volc"]
        self.tool_free = dict(instructions="Be brief.", voice="zh_female_vv_jupiter_bigtts", transcribe="", silence_ms=500)

    def test_the_address_and_header_are_the_documented_ones(self):
        self.assertEqual(self.p["url"], "wss://openspeech.bytedance.com/api/v3/duplex/realtime/dialogue")
        self.assertEqual(live.auth_headers(self.p, "KEY"), {"X-Api-Key": "KEY"})

    def test_the_connection_has_no_model_in_the_address(self):
        cfg = {"live_provider": "volc", "live_keys": {"volc": "KEY"}, "live_custom": [], "live_base": "", "live_model": ""}
        out = live.connection(cfg, "volc")
        self.assertEqual(out["url"], "wss://openspeech.bytedance.com/api/v3/duplex/realtime/dialogue")
        self.assertEqual(out["headers"], {"X-Api-Key": "KEY"})

    def test_the_session_is_session_create_with_16k_in_and_24k_out(self):
        s = live.session_update(self.p, **self.tool_free)
        self.assertEqual(s["type"], "session.create")
        sess = s["session"]
        self.assertEqual(sess["model"], "1.2.6.1")
        self.assertEqual(sess["audio"]["input"]["format"], {"type": "pcm", "rate": 16000})
        self.assertEqual(sess["audio"]["output"]["format"], {"type": "pcm_s16le", "rate": 24000})
        self.assertEqual(sess["audio"]["output"]["voice"], "zh_female_vv_jupiter_bigtts")
        tool = sess["tools"][0]
        self.assertEqual((tool["type"], tool["name"]), ("function", live.AGENT_TOOL))
        self.assertEqual(tool["parameters"]["required"], ["request"])

    def test_a_voice_the_service_does_not_have_falls_back_to_its_default(self):
        self.assertEqual(live.voice_for(self.p, "alloy", "default"), "zh_female_vv_jupiter_bigtts")

    def test_the_relay_knows_the_session_is_duplex(self):
        relay = live.LiveRelay(url="x", headers={}, session=live.session_update(self.p, **self.tool_free), project_id="p", thread_id="t",
                               persist=lambda role, text: None)
        self.assertTrue(relay.duplex)


class DuplexAudio(unittest.TestCase):
    def test_resampling_24k_to_16k_gives_two_thirds_of_the_samples(self):
        src = pcm([0] * 2400)  # 100 ms at 24 kHz
        out = live.resample_pcm16(src, 24000, 16000)
        self.assertEqual(len(out) // 2, 1600)  # 100 ms at 16 kHz

    def test_a_ramp_stays_a_ramp_after_resampling(self):
        src = pcm(list(range(0, 2400, 1)))
        out = struct.unpack("<1600h", live.resample_pcm16(src, 24000, 16000))
        self.assertLess(out[0], out[100])
        self.assertLess(out[100], out[1000])

    def test_frames_are_twenty_milliseconds_of_sixteen_kilohertz(self):
        chunk = base64.b64encode(pcm([100] * 4800)).decode()  # 200 ms at 24 kHz -> 200 ms at 16 kHz -> 10 frames of 640 bytes
        frames = live.duplex_frames(chunk, 24000)
        self.assertEqual(len(frames), 10)
        for f in frames:
            self.assertEqual(len(base64.b64decode(f)), 640)

    def test_an_empty_chunk_sends_nothing(self):
        self.assertEqual(live.duplex_frames("", 24000), [])


class DuplexPacing(unittest.TestCase):
    def test_a_second_of_speech_leaves_in_about_a_second(self):
        """The service refuses audio that comes too fast or too slow. A second of speech is fifty 20 ms frames, and they must span about a
        second (not the 1.5 seconds that a plain 20 ms sleep took on Windows)."""
        import asyncio
        import json
        import time

        class FakeUp:
            def __init__(self):
                self.at: list[float] = []

            async def send(self, raw):
                self.at.append(time.monotonic())

        async def run():
            session = live.session_update(live.PROVIDERS["volc"], instructions="i", voice="v", transcribe="", silence_ms=500)
            relay = live.LiveRelay(url="x", headers={}, session=session, project_id="p", thread_id="t", persist=lambda role, text: None)
            q: asyncio.Queue = asyncio.Queue()
            await q.put(json.dumps({"type": "input_audio_buffer.append", "audio": base64.b64encode(pcm([100] * 24000)).decode()}))
            await q.put(None)
            up = FakeUp()
            await relay._from_browser(q, up)
            return up.at

        at = asyncio.run(run())
        self.assertEqual(len(at), 50)
        self.assertGreater(at[-1] - at[0], 0.95)
        self.assertLess(at[-1] - at[0], 1.10)


class LiveMode(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from biomni_ui.core import voice_settings

        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(voice_settings, "BASE", Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)
        self.vs = voice_settings

    def test_the_chat_uses_the_live_voice_by_default_and_can_be_set_to_local(self):
        self.assertEqual(self.vs.load()["live_mode"], "cloud")
        self.assertEqual(self.vs.save({"live_mode": "local"})["live_mode"], "local")
        self.assertEqual(self.vs.load()["live_mode"], "local")

    def test_any_other_mode_is_refused(self):
        with self.assertRaisesRegex(ValueError, "live_mode"):
            self.vs.save({"live_mode": "both"})


class DuplexNormalize(unittest.TestCase):  # was named like the class below, which hid these three tests
    def test_spoken_text_becomes_the_transcript(self):
        ev = live.normalize_duplex({"type": "response.output_text.done", "text": "你好"})
        self.assertEqual(ev["type"], "response.output_audio_transcript.done")
        self.assertEqual(ev["transcript"], "你好")

    def test_the_start_of_the_voice_counts_as_a_response_starting(self):
        self.assertEqual(live.normalize_duplex({"type": "response.output_audio.started"})["type"], "response.created")

    def test_other_events_pass_through(self):
        ev = {"type": "response.output_audio.delta", "delta": "AAA="}
        self.assertEqual(live.normalize_duplex(ev), ev)


if __name__ == "__main__":
    unittest.main()


class DuplexEvents(unittest.TestCase):
    """The events the duplex service really sends (seen on a live session): the researcher's words are in "text", and a function call is listed in "items"."""

    def relay(self, persisted, calls):
        async def fake_agent(*a, **k):
            return None

        r = live.LiveRelay(url="x", headers={}, session=live.session_update(live.PROVIDERS["volc"], instructions="x", voice="v", transcribe="", silence_ms=500),
                           project_id="p", thread_id="t", persist=lambda role, text: persisted.append((role, text)),
                           run_agent_fn=lambda project, thread, request: (calls.append(request) or ("done", "晴，18度。")), tasks_fn=lambda t: [])
        return r

    def test_the_researchers_words_are_kept_and_the_call_in_items_runs_the_agent(self):
        import asyncio
        import json

        persisted: list = []
        calls: list = []
        relay = self.relay(persisted, calls)
        sent: list = []

        class Up:
            def __init__(self, events):
                self.events = events

            def __aiter__(self):
                return self._gen()

            async def _gen(self):
                for e in self.events:
                    yield json.dumps(e)
                await asyncio.sleep(0.2)  # the tool call is still on its way when the stream ends

            async def send(self, raw):
                sent.append(json.loads(raw))

        async def go():
            relay.loop = asyncio.get_running_loop()
            out: asyncio.Queue = asyncio.Queue()
            up = Up([
                {"type": "conversation.item.input_audio_transcription.completed", "text": "帮我查一下上海今天的天气。"},
                {"type": "response.function_call_arguments.done", "items": [{"call_id": "c1", "name": live.AGENT_TOOL, "arguments": json.dumps({"request": "查上海天气"})}]},
            ])
            await relay._from_upstream(up, out)
            await asyncio.gather(*list(relay._tool_tasks))

        asyncio.run(go())
        self.assertIn(("user", "帮我查一下上海今天的天气。"), persisted)
        self.assertEqual(calls, ["查上海天气"])
        self.assertEqual(sent[-1]["items"][0]["call_id"], "c1")  # its result goes back to the service


class SpeakingTurns(unittest.TestCase):
    """A result is never spoken over the researcher: it waits until they have finished talking."""

    def test_a_result_waits_while_the_researcher_speaks(self):
        import asyncio
        import json

        relay = live.LiveRelay(url="x", headers={}, session=live.session_update(live.PROVIDERS["volc"], instructions="x", voice="v", transcribe="", silence_ms=500),
                               project_id="p", thread_id="t", persist=lambda role, text: None, tasks_fn=lambda t: [])

        class Up:
            def __init__(self, events, gate):
                self.events, self.gate = events, gate

            def __aiter__(self):
                return self._gen()

            async def _gen(self):
                for e in self.events:
                    yield json.dumps(e)
                await self.gate.wait()

        async def go():
            relay.loop = asyncio.get_running_loop()
            gate = asyncio.Event()
            up = Up([{"type": "conversation.item.input_audio_transcription.started"}], gate)
            reader = asyncio.create_task(relay._from_upstream(up, asyncio.Queue()))
            await asyncio.sleep(0.05)
            self.assertFalse(relay.quiet.is_set())  # the researcher is speaking
            waiter = asyncio.create_task(relay._wait_turn())
            await asyncio.sleep(0.05)
            self.assertFalse(waiter.done())  # the result is held back
            relay.quiet.set()  # they finished
            await asyncio.wait_for(waiter, 1)
            gate.set()
            await reader

        asyncio.run(go())
