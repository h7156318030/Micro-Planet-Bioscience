"""WeChat voice messages: the words WeChat heard are the message (marked as spoken). A voice message WeChat did not turn into words is
downloaded, decrypted, decoded and heard on this computer, and its words are handled as a spoken instruction; when it cannot be heard, the
reply says why and what to do."""

import base64
import unittest
from unittest import mock

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from biomni_ui.connect import channels, wechat_ilink
from biomni_ui.voice import service, silk


def voice(said=""):
    item = {"type": wechat_ilink.ITEM_VOICE, "voice_item": {"media": {"encrypt_query_param": "x"}}}
    if said:
        item["voice_item"]["text"] = said
    return item


def text(s):
    return {"type": wechat_ilink.ITEM_TEXT, "text_item": {"text": s}}


class Sync:
    """A stand-in for threading.Thread that runs its work at once, so the test can read what was sent."""

    def __init__(self, target, args=(), name=None, daemon=None):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


class VoiceText(unittest.TestCase):
    def test_a_voice_message_with_wechats_words_is_its_text_marked_as_spoken(self):
        self.assertEqual(wechat_ilink.text_of({"item_list": [voice("帮我查一下文献")]}), "[语音] 帮我查一下文献")
        self.assertFalse(wechat_ilink.voice_without_text({"item_list": [voice("帮我查一下文献")]}))

    def test_a_voice_message_without_words_is_flagged_and_gives_no_text(self):
        msg = {"item_list": [voice()]}
        self.assertEqual(wechat_ilink.text_of(msg), "")
        self.assertTrue(wechat_ilink.voice_without_text(msg))

    def test_text_and_voice_together_keep_both_in_order(self):
        msg = {"item_list": [text("看这个"), voice("那个数据表")]}
        self.assertEqual(wechat_ilink.text_of(msg), "看这个\n[语音] 那个数据表")

    def test_a_picture_is_still_left_out(self):
        msg = {"item_list": [{"type": 2, "image_item": {}}]}
        self.assertEqual(wechat_ilink.text_of(msg), "")
        self.assertFalse(wechat_ilink.voice_without_text(msg))


class VoiceHandler(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.asked = []
        patches = [
            mock.patch.object(channels.threading, "Thread", Sync),
            mock.patch.object(channels, "_reply", side_effect=lambda p, c, t: self.sent.append((p, c, t))),
            mock.patch.object(channels, "_wechat_reply", side_effect=lambda c, t: self.asked.append((c, t))),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def msg(self, *items):
        return {"message_type": wechat_ilink.MSG_USER, "from_user_id": "user-1", "item_list": list(items)}

    def test_a_voice_with_words_goes_to_the_agent_as_that_text(self):
        channels._wechat_message(self.msg(voice("查 CAR-T 最新进展")))
        self.assertEqual(self.asked, [("user-1", "[语音] 查 CAR-T 最新进展")])
        self.assertEqual(self.sent, [])

    def test_a_voice_without_words_is_heard_here_and_goes_to_the_agent_as_spoken_text(self):
        with mock.patch.object(wechat_ilink, "hear_voice", return_value="查一下 CAR-T 的最新文献"):
            channels._wechat_message(self.msg(voice()))
        self.assertEqual(self.asked, [("user-1", "[语音] 查一下 CAR-T 的最新文献")])
        self.assertEqual(self.sent, [])

    def test_with_no_speech_recognition_set_up_the_reply_says_where_to_install_it(self):
        with mock.patch.object(wechat_ilink, "hear_voice", side_effect=service.Unavailable("none")):
            channels._wechat_message(self.msg(voice()))
        self.assertEqual(self.asked, [])
        self.assertEqual(self.sent, [("wechat", "user-1", channels.VOICE_NO_ENGINE)])
        self.assertIn("设置", channels.VOICE_NO_ENGINE)

    def test_a_missing_wechat_decoder_is_named(self):
        with mock.patch.object(wechat_ilink, "hear_voice", side_effect=silk.DecoderMissing("no decoder")):
            channels._wechat_message(self.msg(voice()))
        self.assertEqual(self.sent, [("wechat", "user-1", channels.VOICE_NO_DECODER)])

    def test_a_voice_that_cannot_be_read_is_answered_and_the_poll_goes_on(self):
        with mock.patch.object(wechat_ilink, "hear_voice", side_effect=wechat_ilink.WeChatError("damaged")), \
                mock.patch.object(channels, "_record_error") as record:
            channels._wechat_message(self.msg(voice()))
        self.assertEqual(self.sent, [("wechat", "user-1", channels.VOICE_UNCLEAR)])
        self.assertTrue(record.called)

    def test_a_voice_in_which_nothing_was_heard_is_answered(self):
        with mock.patch.object(wechat_ilink, "hear_voice", return_value=""):
            channels._wechat_message(self.msg(voice()))
        self.assertEqual(self.sent, [("wechat", "user-1", channels.VOICE_UNCLEAR)])

    def test_the_bots_own_messages_are_not_answered(self):
        channels._wechat_message({"message_type": wechat_ilink.MSG_BOT, "from_user_id": "user-1", "item_list": [voice()]})
        self.assertEqual(self.sent, [])
        self.assertEqual(self.asked, [])


if __name__ == "__main__":
    unittest.main()


KEY = bytes(range(16))


def encrypt(plain: bytes, key: bytes = KEY) -> bytes:
    pad = padding.PKCS7(128).padder()
    data = pad.update(plain) + pad.finalize()
    enc = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return enc.update(data) + enc.finalize()


class Media(unittest.TestCase):
    def test_the_key_comes_as_base64_of_the_bytes_or_of_their_hex_text(self):
        self.assertEqual(wechat_ilink.aes_key(base64.b64encode(KEY).decode()), KEY)
        self.assertEqual(wechat_ilink.aes_key(base64.b64encode(KEY.hex().encode()).decode()), KEY)
        with self.assertRaises(wechat_ilink.WeChatError):
            wechat_ilink.aes_key(base64.b64encode(b"short").decode())

    def test_encrypted_media_is_decrypted(self):
        plain = b"#!SILK_V3" + bytes(range(200))
        self.assertEqual(wechat_ilink.decrypt_media(encrypt(plain), KEY), plain)

    def test_damaged_media_is_refused(self):
        with self.assertRaises(wechat_ilink.WeChatError):
            wechat_ilink.decrypt_media(b"not a multiple of sixteen", KEY)
        with self.assertRaises(wechat_ilink.WeChatError):
            wechat_ilink.decrypt_media(encrypt(b"hello")[:-16] + b"\x00" * 16, KEY)  # the padding is wrong

    def test_the_media_is_downloaded_from_the_cdn_and_decrypted(self):
        plain = b"voice bytes " * 20
        reply = mock.Mock(status_code=200, content=encrypt(plain))
        media = {"encrypt_query_param": "abc 123", "aes_key": base64.b64encode(KEY).decode()}
        with mock.patch.object(wechat_ilink.requests, "get", return_value=reply) as get:
            self.assertEqual(wechat_ilink.download_media(media), plain)
        self.assertEqual(get.call_args.args[0], wechat_ilink.CDN + "/download")
        self.assertEqual(get.call_args.kwargs["params"], {"encrypted_query_param": "abc 123"})

    def test_a_full_url_is_used_as_it_is(self):
        reply = mock.Mock(status_code=200, content=encrypt(b"x" * 40))
        with mock.patch.object(wechat_ilink.requests, "get", return_value=reply) as get:
            wechat_ilink.download_media({"full_url": "https://cdn.example/a?b=1", "aes_key": base64.b64encode(KEY).decode()})
        self.assertEqual(get.call_args.args[0], "https://cdn.example/a?b=1")

    def test_a_refused_download_is_an_error_not_silence(self):
        with mock.patch.object(wechat_ilink.requests, "get", return_value=mock.Mock(status_code=403, content=b"")):
            with self.assertRaises(wechat_ilink.WeChatError):
                wechat_ilink.download_media({"encrypt_query_param": "x"})
        with self.assertRaises(wechat_ilink.WeChatError):
            wechat_ilink.download_media({})


class Hearing(unittest.TestCase):
    def msg(self):
        return {"item_list": [{"type": wechat_ilink.ITEM_VOICE, "voice_item": {"media": {"encrypt_query_param": "x", "aes_key": base64.b64encode(KEY).decode()},
                                                                                   "sample_rate": 24000}}]}

    def test_the_voice_is_downloaded_decoded_and_heard(self):
        with mock.patch.object(service, "can_hear", return_value="local"), \
                mock.patch.object(wechat_ilink, "download_media", return_value=b"#!SILK_V3 data") as dl, \
                mock.patch.object(silk, "to_wav", return_value=b"RIFFwav") as to_wav, \
                mock.patch.object(service, "hear_any", return_value=" 总结一下今天的任务 ") as hear:
            self.assertEqual(wechat_ilink.hear_voice(self.msg()), "总结一下今天的任务")
        self.assertEqual(dl.call_args.args[0]["encrypt_query_param"], "x")
        to_wav.assert_called_once_with(b"#!SILK_V3 data", 24000)
        self.assertEqual(hear.call_args.args[0], b"RIFFwav")

    def test_nothing_is_downloaded_when_nothing_can_hear(self):
        with mock.patch.object(service, "can_hear", return_value=""), mock.patch.object(wechat_ilink, "download_media") as dl:
            with self.assertRaises(service.Unavailable):
                wechat_ilink.hear_voice(self.msg())
        dl.assert_not_called()

    def test_a_message_without_a_voice_gives_no_words(self):
        self.assertEqual(wechat_ilink.hear_voice({"item_list": [text("hi")]}), "")


class Silk(unittest.TestCase):
    def test_silk_is_told_by_its_mark(self):
        self.assertTrue(silk.is_silk(b"\x02#!SILK_V3\x00\x01"))
        self.assertTrue(silk.is_silk(b"#!SILK_V3"))
        self.assertFalse(silk.is_silk(b"RIFF....WAVE"))

    def test_without_the_decoder_the_reason_is_clear(self):
        with mock.patch.object(silk, "decoder_ready", return_value=False):
            with self.assertRaises(silk.DecoderMissing):
                silk.decode_to_pcm(b"#!SILK_V3 data")

    def test_a_decoded_stream_becomes_a_wav_and_other_audio_goes_to_ffmpeg(self):
        with mock.patch.object(silk, "decode_to_pcm", return_value=b"\x01\x00" * 5000):
            wav = silk.to_wav(b"\x02#!SILK_V3 data", 24000)
        self.assertEqual(wav[:4], b"RIFF")
        with mock.patch.object(silk.engines, "to_pcm16k", return_value=b"\x02\x00" * 5000) as ff:
            wav = silk.to_wav(b"ID3 an mp3 stream", 24000)
        self.assertEqual(wav[:4], b"RIFF")
        self.assertTrue(ff.called)
