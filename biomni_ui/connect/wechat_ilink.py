"""Personal WeChat through Tencent's iLink Bot API, the same one the official openclaw-weixin plugin uses (no OpenClaw needed).

The researcher scans a QR code shown in Settings → Messaging apps; the scan binds that WeChat account to this app. Messages are fetched
with a long poll (no public address), and replies go back with the context token WeChat gives with each message.

The API is not documented by Tencent. The request shapes below follow the plugin's source (openclaw-weixin, MIT). Tokens are never
logged or shown in full. Errors carry only the status or a generic reason, as in channels.py.
"""

from __future__ import annotations

import base64
import hashlib
import secrets as pysecrets
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

BASE = "https://ilinkai.weixin.qq.com"
BOT_TYPE = "3"  # the plugin's default bot_type
APP_ID = "bot"  # the plugin's ilink_appid
CLIENT_VERSION = 0x030000  # the plugin's version "3.0.0" as 0x00MMNNPP
CHANNEL_VERSION = "3.0.0-beta-0"
LONG_POLL_S = 35
API_TIMEOUT_S = 15
MSG_USER = 1
MSG_BOT = 2
ITEM_TEXT = 1
ITEM_VOICE = 3  # a voice message: WeChat gives its own speech-to-text in voice_item.text when it has one
STATE_FINISH = 2
SESSION_EXPIRED = -14  # the token is no longer valid: the researcher scans again
CDN = "https://novac2c.cdn.weixin.qq.com/c2c"  # where the media of a message is kept, encrypted
MAX_MEDIA = 8 * 1024 * 1024  # a voice message is small; anything larger is not one


class WeChatError(RuntimeError):
    pass


def _headers(token: str | None) -> dict[str, str]:
    uin = str(pysecrets.randbelow(2**32))
    h = {
        "Content-Type": "application/json",
        "AuthorizationType": "ilink_bot_token",
        "X-WECHAT-UIN": base64.b64encode(uin.encode("utf-8")).decode("ascii"),
        "iLink-App-Id": APP_ID,
        "iLink-App-ClientVersion": str(CLIENT_VERSION),
    }
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def _request(method: str, base: str, path: str, token: str | None = None, body: dict[str, Any] | None = None,
             params: dict[str, str] | None = None, timeout: float = API_TIMEOUT_S) -> dict[str, Any]:
    url = f"{base.rstrip('/')}/{path.lstrip('/')}"
    try:
        r = requests.request(method, url, headers=_headers(token), json=body, params=params, timeout=timeout)
    except requests.Timeout:
        raise
    except requests.RequestException:
        raise WeChatError("Could not reach WeChat") from None
    if r.status_code >= 400:
        raise WeChatError(f"WeChat answered {r.status_code}")
    try:
        return r.json()
    except ValueError:
        return {}


def start_login() -> dict[str, str]:
    """A new login QR. Returns the qrcode to poll and the URL the QR encodes."""
    out = _request("POST", BASE, f"ilink/bot/get_bot_qrcode?bot_type={BOT_TYPE}", body={"local_token_list": []})
    qrcode, img = str(out.get("qrcode") or ""), str(out.get("qrcode_img_content") or "")
    if not qrcode or not img:
        raise WeChatError("WeChat did not give a login code")
    return {"qrcode": qrcode, "url": img}


def poll_login(qrcode: str, base: str = BASE) -> dict[str, Any]:
    """One status check. The server holds the request for up to a while; a timeout means still waiting. Returns {status, ...}; on
    confirmed it has bot_token, ilink_bot_id, ilink_user_id and baseurl. A scaned_but_redirect carries redirect_host (the base to poll)."""
    try:
        out = _request("GET", base, "ilink/bot/get_qrcode_status", params={"qrcode": qrcode}, timeout=LONG_POLL_S + 5)
    except requests.Timeout:
        return {"status": "wait"}
    return out


def get_updates(token: str, buf: str, base: str) -> dict[str, Any]:
    """The long poll for new messages. A timeout is normal and returns no messages."""
    try:
        return _request("POST", base, "ilink/bot/getupdates", token=token,
                        body={"get_updates_buf": buf, "base_info": {"channel_version": CHANNEL_VERSION}}, timeout=LONG_POLL_S + 5)
    except requests.Timeout:
        return {"ret": 0, "msgs": [], "get_updates_buf": buf}


def send_text(token: str, base: str, to_user_id: str, text: str, context_token: str = "") -> None:
    msg: dict[str, Any] = {
        "from_user_id": "",
        "to_user_id": to_user_id,
        "client_id": f"biomni-{pysecrets.token_hex(8)}",
        "message_type": MSG_BOT,
        "message_state": STATE_FINISH,
        "item_list": [{"type": ITEM_TEXT, "text_item": {"text": text}}],
    }
    if context_token:
        msg["context_token"] = context_token
    out = _request("POST", base, "ilink/bot/sendmessage", token=token,
                   body={"msg": msg, "base_info": {"channel_version": CHANNEL_VERSION}})
    if out.get("ret") not in (None, 0) or out.get("errcode") not in (None, 0):
        raise WeChatError(str(out.get("errmsg") or "WeChat refused the message"))


def _said(item: dict[str, Any]) -> str:
    return str((item.get("voice_item") or {}).get("text") or "").strip()


def text_of(msg: dict[str, Any]) -> str:
    """The text of an inbound message: its text, and what WeChat heard in a voice message (marked "[语音]" so the agent knows it was spoken).
    Other kinds (pictures, files) are left out."""
    parts = []
    for item in msg.get("item_list") or []:
        if item.get("type") == ITEM_TEXT and (item.get("text_item") or {}).get("text") is not None:
            parts.append(str(item["text_item"]["text"]))
        elif item.get("type") == ITEM_VOICE and _said(item):
            parts.append(f"[语音] {_said(item)}")
    return "\n".join(parts)


def voice_without_text(msg: dict[str, Any]) -> bool:
    """True when the message holds a voice message that WeChat did not turn into text. The app then hears the audio itself (hear_voice)."""
    return any(item.get("type") == ITEM_VOICE and not _said(item) for item in msg.get("item_list") or [])


def aes_key(encoded: str) -> bytes:
    """The 16-byte AES key of a media item. It comes as base64 of the 16 bytes, or as base64 of their 32-character hex text."""
    raw = base64.b64decode(encoded + "=" * (-len(encoded) % 4))
    if len(raw) == 16:
        return raw
    if len(raw) == 32:
        try:
            return bytes.fromhex(raw.decode("ascii"))
        except ValueError:
            pass
    raise WeChatError("The voice message has a key in a form this app does not know")


def decrypt_media(data: bytes, key: bytes) -> bytes:
    """AES-128-ECB with PKCS7 padding, as WeChat stores its media."""
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    if not data or len(data) % 16:
        raise WeChatError("The voice message download is damaged")
    dec = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
    padded = dec.update(data) + dec.finalize()
    try:
        unpad = padding.PKCS7(128).unpadder()
        return unpad.update(padded) + unpad.finalize()
    except ValueError:
        raise WeChatError("The voice message could not be decrypted") from None


def download_media(media: dict[str, Any]) -> bytes:
    """The decrypted bytes of one media item (`media` is the item's own: encrypt_query_param, aes_key, and sometimes full_url)."""
    url = str(media.get("full_url") or "")
    param = str(media.get("encrypt_query_param") or "")
    if not url and not param:
        raise WeChatError("The voice message has no download address")
    try:
        if url:
            r = requests.get(url, timeout=30)
        else:
            r = requests.get(f"{CDN}/download", params={"encrypted_query_param": param}, timeout=30)
    except requests.RequestException:
        raise WeChatError("Could not download the voice message") from None
    if r.status_code >= 400:
        raise WeChatError(f"WeChat's media server answered {r.status_code}")
    body = r.content
    if len(body) > MAX_MEDIA:
        raise WeChatError("The voice message is too large")
    key = str(media.get("aes_key") or "")
    return decrypt_media(body, aes_key(key)) if key else body


def hear_voice(msg: dict[str, Any]) -> str:
    """The words in the voice message of this message: its audio is downloaded, decrypted, decoded and recognised on this computer (or by the
    audio API, whichever is ready). Raises voice.service.Unavailable when nothing can recognise speech here, silk.DecoderMissing when the
    WeChat decoder is not installed, and WeChatError or RuntimeError for a message that cannot be read."""
    from biomni_ui.voice import service, silk

    item = next((i for i in msg.get("item_list") or [] if i.get("type") == ITEM_VOICE and not _said(i)), None)
    if item is None:
        return ""
    voice = item.get("voice_item") or {}
    if not service.can_hear():  # no point downloading what cannot be heard
        raise service.Unavailable("No speech recognition is set up. Install the offline pack, or add an audio API key, in Settings → Voice.")
    audio = download_media(voice.get("media") or {})
    rate = int(voice.get("sample_rate") or silk.SILK_RATE)
    return service.hear_any(silk.to_wav(audio, rate), "voice.wav").strip()


ITEM_FILE = 4  # a file message: its media, its name and its size
MEDIA_FILE = 3  # the upload kind of a file (the plugin's kinds: 1 image, 2 video, 3 file, 4 voice)
MAX_FILE = 20 * 1024 * 1024  # a larger file is not sent; the chat is told


def encrypt_media(data: bytes, key: bytes) -> bytes:
    """AES-128-ECB with PKCS7 padding, the form WeChat's media server takes (the reverse of decrypt_media)."""
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    padder = padding.PKCS7(128).padder()
    padded = padder.update(data) + padder.finalize()
    enc = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return enc.update(padded) + enc.finalize()


def upload_file(token: str, base: str, to_user_id: str, path: Path) -> dict[str, Any]:
    """Uploads one file, encrypted with a fresh key, to WeChat's media server. Returns what send_file needs: the download parameter, the
    key (as WeChat takes it in a media item) and the size. The request shapes follow the plugin's source, as the rest of this module does."""
    data = path.read_bytes()
    if not data:
        raise WeChatError("The file is empty")
    if len(data) > MAX_FILE:
        raise WeChatError("The file is too large to send through WeChat")
    key = pysecrets.token_bytes(16)
    filekey = pysecrets.token_hex(16)
    cipher = encrypt_media(data, key)
    out = _request("POST", base, "ilink/bot/getuploadurl", token=token, body={
        "filekey": filekey,
        "media_type": MEDIA_FILE,
        "to_user_id": to_user_id,
        "rawsize": len(data),
        "rawfilemd5": hashlib.md5(data).hexdigest(),
        "filesize": len(cipher),
        "no_need_thumb": True,
        "aeskey": key.hex(),
        "base_info": {"channel_version": CHANNEL_VERSION},
    })
    if out.get("ret") not in (None, 0) or out.get("errcode") not in (None, 0):
        raise WeChatError(str(out.get("errmsg") or "WeChat would not take the file"))
    param = str(out.get("upload_param") or "")
    full = str(out.get("upload_full_url") or "")
    if not (full or param):
        raise WeChatError("WeChat gave no upload address")
    url = full or f"{CDN}/upload?encrypted_query_param={quote(param)}&filekey={quote(filekey)}"
    try:
        r = requests.post(url, data=cipher, headers={"Content-Type": "application/octet-stream"}, timeout=120)
    except requests.RequestException:
        raise WeChatError("Could not upload the file") from None
    if r.status_code >= 400:
        raise WeChatError(f"WeChat's media server answered {r.status_code}")
    download = r.headers.get("x-encrypted-param", "")
    if not download:
        raise WeChatError("WeChat gave no address for the file")
    # the key goes as base64 of its 32-character hex text, the form aes_key() reads back
    return {"encrypt_query_param": download, "aes_key": base64.b64encode(key.hex().encode("ascii")).decode("ascii"), "size": len(data)}


def send_file(token: str, base: str, to_user_id: str, name: str, media: dict[str, Any], context_token: str = "") -> None:
    msg: dict[str, Any] = {
        "from_user_id": "",
        "to_user_id": to_user_id,
        "client_id": f"biomni-{pysecrets.token_hex(8)}",
        "message_type": MSG_BOT,
        "message_state": STATE_FINISH,
        "item_list": [{"type": ITEM_FILE, "file_item": {
            "media": {"encrypt_query_param": media["encrypt_query_param"], "aes_key": media["aes_key"], "encrypt_type": 1},
            "file_name": name,
            "len": str(media["size"]),
        }}],
    }
    if context_token:
        msg["context_token"] = context_token
    out = _request("POST", base, "ilink/bot/sendmessage", token=token,
                   body={"msg": msg, "base_info": {"channel_version": CHANNEL_VERSION}})
    if out.get("ret") not in (None, 0) or out.get("errcode") not in (None, 0):
        raise WeChatError(str(out.get("errmsg") or "WeChat refused the file"))


ITEM_IMAGE = 2  # a picture message: its image_item (its media, and sometimes its own hex key)


def inbound_files(msg: dict[str, Any]) -> list[dict[str, Any]]:
    """The pictures and files in an inbound message, each with what it takes to download and decrypt it. Other kinds are left out."""
    out: list[dict[str, Any]] = []
    for n, item in enumerate(msg.get("item_list") or [], 1):
        kind = item.get("type")
        if kind == ITEM_IMAGE:
            img = item.get("image_item") or {}
            media = dict(img.get("media") or {})
            name = f"picture-{n}.jpg"
            hex_key = str(img.get("aeskey") or "")
            key = ""
            if len(hex_key) == 32:
                try:
                    key = base64.b64encode(bytes.fromhex(hex_key)).decode("ascii")
                except ValueError:
                    key = ""
            key = key or str(media.get("aes_key") or "")
        elif kind == ITEM_FILE:
            fi = item.get("file_item") or {}
            media = dict(fi.get("media") or {})
            name = str(fi.get("file_name") or f"file-{n}")
            key = str(media.get("aes_key") or "")
        else:
            continue
        if media.get("encrypt_query_param") or media.get("full_url"):
            out.append({"kind": "picture" if kind == ITEM_IMAGE else "file", "name": name, "media": {**media, "aes_key": key}})
    return out


def download_inbound(entry: dict[str, Any]) -> bytes:
    """The decrypted bytes of one picture or file from inbound_files (the same download as a voice message)."""
    return download_media(entry["media"])


def qr_svg(url: str) -> str:
    """The login QR as an SVG string, when the segno library is installed; empty otherwise (the page then shows the link)."""
    try:
        import segno  # optional: `pip install segno`; without it the page shows the login link instead of the QR picture
    except ImportError:
        return ""
    import io

    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="svg", scale=6, border=2, dark="#111", light="#fff")
    return buf.getvalue().decode("utf-8")
