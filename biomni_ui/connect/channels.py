"""Messaging apps the researcher can reach the proactive agent from, and the short messages the agent sends back (pushes and replies).

Telegram works from this computer alone: the app asks Telegram for new messages (a long poll), so no public address is needed. Feishu
delivers its messages to an address the app must be reachable at from the internet, so the researcher has to expose that address
themselves. Feishu and WeCom group bots can take the app's pushes and replies, but a WeCom group bot cannot receive messages from the
phone. Personal WeChat has no official bot API, so it is not offered.

A phone is paired with a six-digit code shown in Settings → Messaging apps. A chat that is not paired gets one line and nothing else. A
paired chat's message is answered by the proactive agent, in the project that chat chose (quick tasks by default), under the same
permissions as in the app. Tokens and webhook addresses live in the encrypted store and are never shown in full.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets as pysecrets
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable

import requests

from biomni_ui.connect import wechat_ilink
from biomni_ui.core import secrets_store
from biomni_ui.store import files as store_files
from biomni_ui.store import notes, plans

STORE_NAME = "messaging"
BASE: Path | None = None  # the folder of the encrypted file; None is the app's own folder (tests point it at a temporary one)
PROVIDERS = ("telegram", "feishu", "wecom", "wechat")
LABELS = {"telegram": "Telegram", "feishu": "飞书（Feishu）", "wecom": "企业微信群机器人（WeCom）", "wechat": "微信（扫码绑定）"}
INBOUND = {"telegram": True, "feishu": True, "wecom": False, "wechat": True}  # can a message from the phone reach the app?
PAIR_TTL = 600  # seconds a pairing code is good for
CHUNK = 1800  # characters per message (the apps take a few thousand; short parts read better on a phone)
MAX_REPLY = 3500
TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")
FEISHU_HOOK_RE = re.compile(r"^https://open\.(?:feishu\.cn|larksuite\.com)/open-apis/bot/v2/hook/[A-Za-z0-9-]{8,}$")
WECOM_HOOK_RE = re.compile(r"^https://qyapi\.weixin\.qq\.com/cgi-bin/webhook/send\?key=[A-Za-z0-9-]{8,}$")
PAIRED_REPLY = "已配对。直接发消息即可和主动代理对话，发送 /help 查看命令。"
UNPAIRED_REPLY = "这个聊天还没有配对。请在研究桌面应用的「连接 → 即时通讯」里看到 6 位配对码后，把它发给我。"
HELP = "\n".join(
    [
        "直接发消息，主动代理会回答。",
        "/status 或 进度：当前项目的进度与运行中的任务",
        "/projects：列出项目",
        "/project 序号或名称：切换这个聊天的项目",
        "确认 / 取消：处理代理等待你同意的操作",
        "/unpair：取消这个聊天的配对",
    ]
)

# The app's side, set by server.py: answer(project_id, text, on_done, on_files) runs the proactive agent (on_done gets a later answer, on_files the files it made); projects()
# lists {id, name}.
_hooks: dict[str, Callable[..., Any]] = {}
_lock = threading.Lock()


def set_hooks(answer: Callable[[str, str], str], projects: Callable[[], list[dict[str, str]]]) -> None:
    _hooks["answer"] = answer
    _hooks["projects"] = projects


# ------------------------------------------------------------------------------------------------ storage

def _load() -> dict[str, Any]:
    data = secrets_store.load_json(STORE_NAME, BASE) or {}
    data.setdefault("providers", {})
    data.setdefault("chats", [])
    data.setdefault("push", True)
    data.setdefault("errors", {})
    return data


def _save(data: dict[str, Any]) -> None:
    secrets_store.save_json(STORE_NAME, data, BASE)


def _read() -> dict[str, Any]:
    with _lock:
        return _load()


def _record_error(provider: str, error: Exception | str) -> None:
    with _lock:
        data = _load()
        data["errors"][provider] = f"{time.strftime('%H:%M')} {error}"[:200]
        _save(data)


def _project_list() -> list[dict[str, str]]:
    fn = _hooks.get("projects")
    if fn is None:
        return []
    try:
        return [{"id": p["id"], "name": p["name"]} for p in fn()]
    except Exception:
        return []


def _hint(secret: str) -> str:
    if not secret:
        return ""
    return f"••••{secret[-4:]}" if len(secret) > 8 else "••••"


# ------------------------------------------------------------------------------------------------ settings

def state(now: float | None = None) -> dict[str, Any]:
    """What the settings page shows. Tokens and webhook addresses are masked; the pairing code only while it is good."""
    now = time.time() if now is None else now
    data = _read()
    names = {p["id"]: p["name"] for p in _project_list()}
    providers = []
    for name in PROVIDERS:
        p = data["providers"].get(name, {})
        secret = p.get("token") or p.get("webhook") or ""
        providers.append(
            {
                "id": name,
                "label": LABELS[name],
                "enabled": bool(p.get("enabled")),
                "configured": bool(secret or (p.get("app_id") and p.get("app_secret"))),
                "hint": _hint(secret),
                "inbound": INBOUND[name],
                "verify_set": bool(p.get("verify_token")),
                "app_saved": bool(p.get("app_id") and p.get("app_secret")),
                "app_id_hint": _hint(p.get("app_id", "")),
                "secret_saved": bool(p.get("secret")),
                "error": data["errors"].get(name, ""),
                "paired": sum(1 for c in data["chats"] if c["provider"] == name),
            }
        )
    live = bool(data.get("pair_code")) and float(data.get("pair_until", 0)) > now
    return {
        "providers": providers,
        "pair_code": data.get("pair_code", "") if live else "",
        "pair_expires": float(data.get("pair_until", 0)) if live else 0,
        "chats": [
            {
                "provider": c["provider"],
                "chat": c["chat"],
                "name": c.get("name", ""),
                "project": names.get(c.get("project", "quick"), c.get("project", "quick")),
                "paired": c.get("paired", 0),
            }
            for c in data["chats"]
        ],
        "push": bool(data.get("push", True)),
    }


def save_provider(
    name: str,
    enabled: bool | None = None,
    token: str | None = None,
    webhook: str | None = None,
    verify_token: str | None = None,
    secret: str | None = None,
    clear: bool = False,
    app_id: str | None = None,
    app_secret: str | None = None,
) -> dict[str, Any]:
    if name not in PROVIDERS:
        raise ValueError("Unknown messaging app")
    if name != "feishu" and (app_id or app_secret):
        raise ValueError("Only Feishu takes an app ID and secret")
    with _lock:
        data = _load()
        if clear:
            data["providers"][name] = {}
            data["chats"] = [c for c in data["chats"] if c["provider"] != name]
        p = data["providers"].setdefault(name, {})
        if app_id is not None:  # Feishu app: replies go to the chat the message came from
            p["app_id"] = app_id.strip()[:64]
        if app_secret is not None:
            p["app_secret"] = app_secret.strip()[:200]
        if token and token.strip():
            if name != "telegram":
                raise ValueError("Only Telegram uses a bot token; this app takes its group bot address")
            if not TOKEN_RE.match(token.strip()):
                raise ValueError("That does not look like a Telegram bot token (BotFather gives it to you)")
            p["token"] = token.strip()
        if webhook and webhook.strip():
            url = webhook.strip()
            rule = {"feishu": FEISHU_HOOK_RE, "wecom": WECOM_HOOK_RE}.get(name)
            if rule is None or not rule.match(url):
                raise ValueError("That does not look like this app's group bot address")
            p["webhook"] = url
        if verify_token is not None:
            p["verify_token"] = verify_token.strip()[:100]
        if secret is not None:  # the group bot's signing secret ("签名校验"); empty turns signing off
            p["secret"] = secret.strip()[:100]
        if enabled is not None:
            if enabled and not (p.get("token") or p.get("webhook") or (p.get("app_id") and p.get("app_secret"))):
                raise ValueError("Paste the bot token or the group bot address first")
            p["enabled"] = bool(enabled)
        data["errors"].pop(name, None)
        _save(data)
    return state()


def set_push(on: bool) -> dict[str, Any]:
    with _lock:
        data = _load()
        data["push"] = bool(on)
        _save(data)
    return state()


def new_pair_code(now: float | None = None) -> dict[str, Any]:
    now = time.time() if now is None else now
    with _lock:
        data = _load()
        data["pair_code"] = f"{pysecrets.randbelow(1_000_000):06d}"
        data["pair_until"] = now + PAIR_TTL
        _save(data)
    return state(now)


def unpair(provider: str, chat_id: str) -> dict[str, Any]:
    with _lock:
        data = _load()
        data["chats"] = [c for c in data["chats"] if not (c["provider"] == provider and c["chat"] == str(chat_id))]
        _save(data)
    return state()


# ------------------------------------------------------------------------------------------------ sending

def _chunks(text: str) -> list[str]:
    return [text[i : i + CHUNK] for i in range(0, len(text), CHUNK)] or [""]


def _call(method: str, url: str, provider: str, timeout: float = 20, **kw: Any) -> dict[str, Any]:
    """One request to an app. Its errors say only the status or a generic reason: the address holds the bot token or the webhook key,
    and those must not reach the settings page or the log."""
    try:
        r = requests.request(method, url, timeout=timeout, **kw)
    except requests.RequestException:
        raise RuntimeError(f"Could not reach {LABELS[provider]}") from None
    if r.status_code >= 400:
        raise RuntimeError(f"{LABELS[provider]} answered {r.status_code}")
    try:
        return r.json()
    except ValueError:
        return {}


FEISHU_API = "https://open.feishu.cn/open-apis"
_feishu_token: dict[str, Any] = {}  # the app's tenant token, kept until shortly before Feishu ends it


def _feishu_app_token(app_id: str, app_secret: str) -> str:
    now = time.time()
    if _feishu_token.get("app_id") == app_id and _feishu_token.get("secret") == app_secret and _feishu_token.get("until", 0) > now:
        return _feishu_token["token"]
    out = _call("POST", f"{FEISHU_API}/auth/v3/tenant_access_token/internal", "feishu", json={"app_id": app_id, "app_secret": app_secret})
    if out.get("code", 0) != 0 or not out.get("tenant_access_token"):
        raise RuntimeError(out.get("msg") or "Feishu refused the app ID and secret")
    _feishu_token.clear()
    _feishu_token.update(
        {"app_id": app_id, "secret": app_secret, "token": out["tenant_access_token"], "until": now + int(out.get("expire", 7200)) - 300}
    )
    return out["tenant_access_token"]


def _feishu_app_send(p: dict[str, Any], chat_id: str, part: str) -> None:
    """Replies in the chat the message came from, as the Feishu app (the app must be a member of that chat)."""
    token = _feishu_app_token(p["app_id"], p["app_secret"])
    out = _call(
        "POST",
        f"{FEISHU_API}/im/v1/messages?receive_id_type=chat_id",
        "feishu",
        headers={"Authorization": f"Bearer {token}"},
        json={"receive_id": chat_id, "msg_type": "text", "content": json.dumps({"text": part}, ensure_ascii=False)},
    )
    if out.get("code", 0) != 0:
        raise RuntimeError(out.get("msg") or "Feishu refused the message")


def _feishu_sign(secret: str, timestamp: int) -> dict[str, str]:
    """Feishu's signature for a group bot with 签名校验: HMAC-SHA256 keyed by "timestamp\\nsecret", over an empty message, base64."""
    ts = str(timestamp)
    digest = hmac.new(f"{ts}\n{secret}".encode("utf-8"), digestmod=hashlib.sha256).digest()
    return {"timestamp": ts, "sign": base64.b64encode(digest).decode("ascii")}


MD_LINK = re.compile(r"\[([^\]\n]*)\]\(([^)\s]*)\)")
URL = re.compile(r"(?:https?|file)://[^\s<>\"')\]]+")
LOCAL_PATH = re.compile(r"(?<![\w/:])(?:[A-Za-z]:[\\/]|/(?:mnt|home|Users|root|tmp|var|data)/)[^\s<>\"')\]]*")


def _reachable(url: str) -> bool:
    """A link a phone can open: a real public host. Addresses of this computer, a bare name and a private network are not."""
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if "." not in host or host.startswith(("127.", "10.", "192.168.", "0.")) or re.match(r"172\.(1[6-9]|2\d|3[01])\.", host):
        return False
    return True


def _wechat_text(text: str) -> str:
    """The text as a phone can use it: links to this computer or to no real host, and local file paths, are taken out (the label of a link stays).
    The files themselves are sent as file messages."""
    def link(m: re.Match) -> str:
        target = m.group(2)
        if target.startswith(("http://", "https://")) and _reachable(target):
            return m.group(0)
        return re.sub(r"^(?:下载|download)\s*", "", m.group(1), flags=re.I) or m.group(1)  # no link, so no "download" either

    text = MD_LINK.sub(link, text)
    text = URL.sub(lambda m: m.group(0) if _reachable(m.group(0)) else "", text)
    text = LOCAL_PATH.sub("", text)
    return "\n".join(line.rstrip() for line in text.splitlines()).strip()


def _send_one(data: dict[str, Any], provider: str, chat_id: str, text: str) -> None:
    """Sends one message through one app. Raises RuntimeError with the app's own reason when it refuses."""
    p = data["providers"].get(provider) or {}
    if not p.get("enabled"):
        raise RuntimeError("This app is switched off")
    for part in _chunks(text):
        if provider == "telegram":
            if not p.get("token"):
                raise RuntimeError("No bot token yet")
            _call("POST", f"https://api.telegram.org/bot{p['token']}/sendMessage", "telegram", json={"chat_id": chat_id, "text": part})
        elif provider == "feishu" and p.get("app_id") and p.get("app_secret") and chat_id:
            _feishu_app_send(p, chat_id, part)
        elif provider == "wechat":
            if not (p.get("token") and chat_id):
                raise RuntimeError("WeChat is not connected")
            safe = _wechat_text(part)
            if safe:
                wechat_ilink.send_text(p["token"], p.get("base_url") or wechat_ilink.BASE, chat_id, safe, _wechat_ctx.get(chat_id, ""))
        else:
            if not p.get("webhook"):
                raise RuntimeError("No group bot address yet")
            if provider == "feishu":
                body: dict[str, Any] = {"msg_type": "text", "content": {"text": part}}
                if p.get("secret"):
                    body.update(_feishu_sign(p["secret"], int(time.time())))
                out = _call("POST", p["webhook"], "feishu", json=body)
                if out.get("code", 0) != 0:
                    raise RuntimeError(out.get("msg") or "Feishu refused the message")
            else:
                out = _call("POST", p["webhook"], "wecom", json={"msgtype": "text", "text": {"content": part}})
                if out.get("errcode", 0) != 0:
                    raise RuntimeError(out.get("errmsg") or "WeCom refused the message")


def _reply(provider: str, chat_id: str, text: str) -> None:
    try:
        _send_one(_read(), provider, chat_id, text)
    except Exception as e:  # a failed reply is recorded in the settings; it does not stop the poll
        _record_error(provider, e)


MAX_FILES = 5  # the most files one finished task sends to WeChat; the rest are named in the chat


def _reply_files(provider: str, chat_id: str, paths: list[str]) -> None:
    """Sends the files a finished task made to the chat. WeChat takes them as file messages; the other apps get the text only."""
    if provider != "wechat" or not paths:
        return
    data = _read()
    p = data["providers"].get("wechat") or {}
    if not (p.get("enabled") and p.get("token") and chat_id):
        return  # WeChat is off or not connected: there is nothing to send to
    base = p.get("base_url") or wechat_ilink.BASE
    context = _wechat_ctx.get(chat_id, "")
    for raw in paths[:MAX_FILES]:
        path = Path(raw)
        try:
            media = wechat_ilink.upload_file(p["token"], base, chat_id, path)
            wechat_ilink.send_file(p["token"], base, chat_id, path.name, media, context)
        except Exception as e:  # the reason is kept in the settings; the chat is told which file did not go, and the rest still go
            _record_error("wechat", e)
            _reply("wechat", chat_id, f"文件 {path.name} 没有发到微信，原因已记在“消息应用”设置里，请在电脑上查看。")
    if len(paths) > MAX_FILES:
        _reply("wechat", chat_id, f"还有 {len(paths) - MAX_FILES} 个文件没有发送，请在电脑上查看。")


def push(text: str) -> int:
    """Sends a short message to every paired chat of the apps that are switched on. Returns how many messages went out."""
    data = _read()
    sent = 0
    webhooks_done: set[str] = set()
    for chat in data["chats"]:
        provider = chat["provider"]
        if not (data["providers"].get(provider) or {}).get("enabled"):
            continue
        if provider not in ("telegram", "wechat"):
            if provider in webhooks_done:  # a group bot posts to its group once, however many chats are paired
                continue
            webhooks_done.add(provider)
        try:
            _send_one(data, provider, chat["chat"], text)
            sent += 1
        except Exception as e:
            _record_error(provider, e)
    return sent


def send_test() -> dict[str, Any]:
    """One test line to each switched-on app that has somewhere to send it; says what happened for each."""
    data = _read()
    text = "这是研究桌面应用的测试消息，连接正常。"
    results: dict[str, str] = {}
    for name in PROVIDERS:
        if not (data["providers"].get(name) or {}).get("enabled"):
            continue
        targets = [c["chat"] for c in data["chats"] if c["provider"] == name] if name in ("telegram", "wechat") else [""]
        if not targets:
            results[name] = "还没有配对的聊天，请先在手机上完成配对。"
            continue
        try:
            for chat_id in targets:
                _send_one(data, name, chat_id, text)
            results[name] = "ok"
        except Exception as e:
            _record_error(name, e)
            results[name] = str(e) or "failed"
    return {"results": results, "state": state()}


# ------------------------------------------------------------------------------------------------ receiving

def _code_ok(data: dict[str, Any], code: str, now: float) -> bool:
    expected = data.get("pair_code") or ""
    return bool(expected) and code.isascii() and float(data.get("pair_until", 0)) > now and hmac.compare_digest(code, expected)


def _running() -> int:
    db = notes._connect()
    try:
        return int(db.execute("SELECT COUNT(*) FROM tasks WHERE status IN ('running', 'queued')").fetchone()[0])
    finally:
        db.close()


def _status_text(project_id: str) -> str:
    p = plans.plan(project_id)
    pr = p["progress"]
    lines = []
    if p["items"] or p["start_date"] or p["end_date"]:
        lines.append(f"总进度 {pr['percent']}%（{pr['done']}/{pr['total']} 项完成，{pr['overdue']} 项逾期）")
        if p["start_date"] or p["end_date"]:
            lines.append(f"时间：{p['start_date'] or '未定'} 至 {p['end_date'] or '未定'}")
        late = []
        pending = list(p["items"])
        while pending and len(late) < 5:
            node = pending.pop(0)
            if node["overdue"]:
                late.append(node["title"])
            pending[0:0] = node["children"]
        if late:
            lines.append("逾期：" + "；".join(late))
        lines.append("已验收" if p["accepted_at"] else f"未验收（验收标准 {pr['criteria_done']}/{pr['criteria_total']}）")
    else:
        lines.append("这个项目还没有计划。可在项目页的「项目管理」里添加目标。")
    lines.append(f"运行中的任务：{_running()} 个")
    return "\n".join(lines)


def _switch_project(data: dict[str, Any], chat: dict[str, Any], projects: list[dict[str, str]], arg: str) -> str:
    pick = None
    if arg.isdigit() and 1 <= int(arg) <= len(projects):
        pick = projects[int(arg) - 1]
    elif arg:
        exact = [p for p in projects if p["name"].lower() == arg.lower()]
        partial = [p for p in projects if arg.lower() in p["name"].lower()]
        pick = (exact or partial or [None])[0]
    if pick is None:
        return "没有找到这个项目。发送 /projects 查看列表。"
    chat["project"] = pick["id"]
    _save(data)
    return f"已切换到项目「{pick['name']}」。"


def _answer(project_id: str, text: str, on_done: Callable[[str], None], on_files: Callable[[list[str]], None] | None = None, files: tuple[str, ...] = ()) -> str:
    """The proactive agent's reply to a phone message. A longer job replies at once and sends its answer through on_done when it ends."""
    answer = _hooks.get("answer")
    if answer is None:
        return "主动代理暂不可用。"
    try:
        reply = (answer(project_id, text, on_done, on_files, files) or "").strip()
    except (RuntimeError, ValueError) as e:  # the agent says why it cannot answer, for example that no model is connected
        return str(e)
    except Exception:
        return "主动代理没能回答，请稍后再试。"
    return (reply or "（没有回复）")[:MAX_REPLY]


def handle_inbound(provider: str, chat_id: str, name: str, text: str, now: float | None = None, files: tuple[str, ...] = ()) -> str:
    """A message from a messaging app. Returns the reply to send back (empty when there is nothing to say)."""
    now = time.time() if now is None else now
    chat_id = str(chat_id)
    text = (text or "").strip()[:MAX_REPLY * 2]
    with _lock:
        data = _load()
        chat = next((c for c in data["chats"] if c["provider"] == provider and c["chat"] == chat_id), None)
        if chat is None:  # not paired yet: only the pairing code gets past this
            code = text[5:].strip() if text.lower().startswith("/pair") else text
            if _code_ok(data, code, now):
                data["chats"].append({"provider": provider, "chat": chat_id, "name": (name or "")[:60], "project": "quick", "paired": now})
                data["pair_code"] = ""
                data["pair_until"] = 0
                _save(data)
                return PAIRED_REPLY
            return UNPAIRED_REPLY
        if not text:
            return ""
        command = text.lower()
        if command == "/unpair":
            data["chats"] = [c for c in data["chats"] if c is not chat]
            _save(data)
            return "已取消这个聊天的配对。"
        if command in ("/help", "帮助"):
            return HELP
        projects = _project_list()
        known = {p["id"] for p in projects}
        if command in ("/status", "进度"):
            return _status_text(chat.get("project", "quick") if chat.get("project") in known else "quick")
        if command == "/projects":
            return "\n".join(f"{i}. {p['name']}" for i, p in enumerate(projects, 1)) or "还没有项目。"
        if command.startswith("/project"):
            return _switch_project(data, chat, projects, text[len("/project") :].strip())
        project = chat.get("project", "quick") if chat.get("project") in known else "quick"
    return _answer(project, text, lambda final: _reply(provider, chat_id, final), lambda paths: _reply_files(provider, chat_id, paths), files)  # outside the lock: the agent can take a while


def _telegram_updates(token: str, offset: int, timeout: int = 25) -> list[dict[str, Any]]:
    body = _call(
        "GET", f"https://api.telegram.org/bot{token}/getUpdates", "telegram", timeout=timeout + 15, params={"offset": offset, "timeout": timeout}
    )
    if not body.get("ok"):
        raise RuntimeError(body.get("description") or "Telegram refused the request")
    return body.get("result") or []


def _set_offset(provider: str, offset: int) -> None:
    with _lock:
        data = _load()
        data["providers"].setdefault(provider, {})["offset"] = offset
        _save(data)


def poll_once(now: float | None = None) -> int:
    """Asks Telegram for new messages once, answers each, and remembers where it got to. Returns how many were handled, or -1 when
    Telegram is not switched on."""
    data = _read()
    p = data["providers"].get("telegram") or {}
    if not (p.get("enabled") and p.get("token")):
        return -1
    handled = 0
    for up in _telegram_updates(p["token"], int(p.get("offset", 0))):
        msg = up.get("message") or {}
        chat = msg.get("chat") or {}
        if chat.get("id") is not None and isinstance(msg.get("text"), str):
            who = " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x) or chat.get("title") or str(chat["id"])
            reply = handle_inbound("telegram", str(chat["id"]), who, msg["text"], now)
            if reply:
                _reply("telegram", str(chat["id"]), reply)
            handled += 1
        _set_offset("telegram", int(up["update_id"]) + 1)
    return handled


def start(stop: threading.Event) -> threading.Thread:
    """The background poll for Telegram. It waits longer when Telegram is off, and backs off when the network fails."""

    def run() -> None:
        while not stop.is_set():
            wait = 10.0
            try:
                n = poll_once()
                wait = 10.0 if n < 0 else 0.5
            except Exception as e:
                _record_error("telegram", e)
                wait = 30.0
            stop.wait(wait)

    t = threading.Thread(target=run, name="messaging-poll", daemon=True)
    t.start()
    return t


def feishu_event(body: dict[str, Any], now: float | None = None) -> dict[str, Any]:
    """Feishu's event callback. The address check is answered at once; a message from a chat is answered in the background, since Feishu
    sends the event again when an answer is slow. Raises PermissionError when the verify token does not match."""
    if "challenge" in body:
        return {"challenge": body["challenge"]}
    header = body.get("header") or {}
    p = _read()["providers"].get("feishu") or {}
    token = str(body.get("token") or header.get("token") or "")
    expected = p.get("verify_token") or ""
    if not expected or not token.isascii() or not hmac.compare_digest(token, expected):
        raise PermissionError("The verify token does not match")
    if header.get("event_type") != "im.message.receive_v1":
        return {}
    message = (body.get("event") or {}).get("message") or {}
    try:
        text = str(json.loads(message.get("content") or "{}").get("text", ""))
    except ValueError:
        text = ""
    chat_id = str(message.get("chat_id") or "")
    if chat_id:
        threading.Thread(target=_feishu_reply, args=(chat_id, text, now), name="messaging-feishu", daemon=True).start()
    return {}


def feishu_message(chat_id: str, message_type: str, content: str, now: float | None = None) -> None:
    """A message from the Feishu app's long connection. Text only; the answer is sent in the background, as for the callback."""
    if message_type != "text" or not chat_id:
        return
    try:
        text = str(json.loads(content or "{}").get("text", ""))
    except ValueError:
        text = ""
    threading.Thread(target=_feishu_reply, args=(str(chat_id), text, now), name="messaging-feishu", daemon=True).start()


_feishu_ws: dict[str, Any] = {}


def start_feishu_connection() -> threading.Thread | None:
    """Opens Feishu's long connection for the app (App ID and Secret), so messages reach this computer with no public address. It runs
    once per process; a changed App ID or Secret takes effect after the app restarts."""
    p = _read()["providers"].get("feishu") or {}
    running = _feishu_ws.get("thread")
    if not (p.get("enabled") and p.get("app_id") and p.get("app_secret")) or (running is not None and running.is_alive()):
        return None  # a connection that failed (for example, before its package was installed) can be started again
    t = threading.Thread(target=_run_feishu_connection, args=(p["app_id"], p["app_secret"]), name="messaging-feishu-ws", daemon=True)
    _feishu_ws["thread"] = t
    t.start()
    return t


def _run_feishu_connection(app_id: str, app_secret: str) -> None:
    try:
        # Imported here, in this thread: the SDK makes its event loop when it is first imported, and that loop must belong to this thread.
        import lark_oapi as lark

        def on_message(data: Any) -> None:
            msg = getattr(getattr(data, "event", None), "message", None)
            if msg is not None:
                feishu_message(msg.chat_id or "", msg.message_type or "", msg.content or "")

        handler = lark.EventDispatcherHandler.builder("", "").register_p2_im_message_receive_v1(on_message).build()
        lark.ws.Client(app_id, app_secret, event_handler=handler).start()
    except Exception as e:  # a failed connection is shown in the settings; the rest of the app keeps running
        _record_error("feishu", e)


def _feishu_reply(chat_id: str, text: str, now: float | None) -> None:
    reply = handle_inbound("feishu", chat_id, "", text, now)
    if reply:
        _reply("feishu", chat_id, reply)


# ------------------------------------------------------------------------------------------------ personal WeChat (scan to bind)

_wechat_ctx: dict[str, str] = {}  # chat id -> the context token of its latest message (a reply carries it)
_wechat_login: dict[str, Any] = {}  # the login in progress: its QR code and the host it polls
_wechat_thread: dict[str, Any] = {}


def wechat_login_start() -> dict[str, Any]:
    """A new scan-to-bind login. Returns the QR (as SVG when the QR library is installed) and the link it encodes."""
    started = wechat_ilink.start_login()
    _wechat_login.clear()
    _wechat_login.update({"qrcode": started["qrcode"], "base": wechat_ilink.BASE})
    return {"url": started["url"], "svg": wechat_ilink.qr_svg(started["url"]), "status": "wait"}


def wechat_login_poll(now: float | None = None) -> dict[str, Any]:
    """One status check for the login in progress. When the phone confirms, the account is bound (the scanning person is paired) and
    the message loop starts."""
    if not _wechat_login.get("qrcode"):
        return {"status": "none", "message": "还没有开始扫码，请先点击「扫码绑定」。", "state": state(now)}
    out = wechat_ilink.poll_login(_wechat_login["qrcode"], _wechat_login["base"])
    status = str(out.get("status") or "wait")
    if status == "scaned_but_redirect" and out.get("redirect_host"):
        _wechat_login["base"] = f"https://{out['redirect_host']}"  # WeChat moved this login to another host
    elif status == "confirmed":
        _finish_wechat_login(out, now)
        return {"status": status, "state": state(now)}
    elif status == "expired":
        _wechat_login.clear()
        return {"status": status, "message": "二维码已过期，请重新点击「扫码绑定」。", "state": state(now)}
    elif status == "binded_redirect":
        _wechat_login.clear()
        return {"status": status, "message": "这个微信已绑定到另一个实例，请先在那边解绑。", "state": state(now)}
    elif status == "verify_code_blocked":
        _wechat_login.clear()
        return {"status": status, "message": "输入错误次数过多，请稍后再试。", "state": state(now)}
    return {"status": status, "state": state(now)}


def _finish_wechat_login(out: dict[str, Any], now: float | None) -> None:
    token = str(out.get("bot_token") or "")
    user_id = str(out.get("ilink_user_id") or "")
    if not (token and user_id):
        raise RuntimeError("WeChat confirmed the login but did not send the account details")
    base = str(out.get("baseurl") or _wechat_login.get("base") or wechat_ilink.BASE)
    stamp = time.time() if now is None else now
    with _lock:
        data = _load()
        data["providers"]["wechat"] = {
            "token": token,
            "bot_id": str(out.get("ilink_bot_id") or ""),
            "user_id": user_id,
            "base_url": base,
            "buf": "",
            "enabled": True,
        }
        data["chats"] = [c for c in data["chats"] if c["provider"] != "wechat"]
        data["chats"].append({"provider": "wechat", "chat": user_id, "name": "微信", "project": "quick", "paired": stamp})
        data["errors"].pop("wechat", None)
        _save(data)
    _wechat_login.clear()
    start_wechat_loop()


def _set_wechat_buf(buf: str) -> None:
    with _lock:
        data = _load()
        data["providers"].setdefault("wechat", {})["buf"] = buf
        _save(data)


VOICE_NO_TEXT = "这条语音没有转成文字，我暂时听不了语音。请再发一次（确认微信已开启语音转文字），或直接发文字。"
VOICE_NO_ENGINE = "收到语音，但还没有开通语音识别。请在“设置 → 语音”里安装离线语音识别包，或先发文字。"
VOICE_NO_DECODER = "收到语音，但缺少微信语音的解码器。请在“设置 → 语音”里重新安装离线语音识别包，或先发文字。"
VOICE_UNCLEAR = "这条语音没能听清或解码，请再发一次，或直接发文字。"


def _wechat_reply(chat_id: str, text: str) -> None:
    reply = handle_inbound("wechat", chat_id, "", text)
    if reply:
        _reply("wechat", chat_id, reply)


def _wechat_message(msg: dict[str, Any]) -> None:
    if msg.get("message_type") != wechat_ilink.MSG_USER:
        return  # the bot's own messages and other kinds are not answered
    chat_id = str(msg.get("from_user_id") or "")
    if not chat_id:
        return
    if msg.get("context_token"):
        _wechat_ctx[chat_id] = str(msg["context_token"])
    text = wechat_ilink.text_of(msg).strip()
    if wechat_ilink.inbound_files(msg):
        threading.Thread(target=_wechat_files, args=(chat_id, msg), name="messaging-wechat-files", daemon=True).start()
    elif text:
        threading.Thread(target=_wechat_reply, args=(chat_id, text), name="messaging-wechat-reply", daemon=True).start()
    elif wechat_ilink.voice_without_text(msg):
        # a voice message WeChat did not turn into words: its audio is heard here, and the words are handled as a spoken instruction
        threading.Thread(target=_wechat_voice, args=(chat_id, msg), name="messaging-wechat-voice", daemon=True).start()


MAX_INBOUND = 5  # the most pictures or files one WeChat message brings in


def _wechat_folder() -> Path:
    """Where pictures and files sent from WeChat are kept: the uploads folder, in its own wechat folder."""
    from biomni.config import default_config

    return Path(default_config.path) / "uploads" / "wechat"


def _wechat_files(chat_id: str, msg: dict[str, Any]) -> None:
    """Pictures and files sent from WeChat: each is downloaded, decrypted and kept in the uploads folder, then given to the proactive agent with
    the words that came with it. A picture the agent reads from its description; a file it can open by its place."""
    saved: list[str] = []
    problems = 0
    for entry in wechat_ilink.inbound_files(msg)[:MAX_INBOUND]:
        try:
            data = wechat_ilink.download_inbound(entry)
            name = store_files.safe_upload_name(entry["name"])
            folder = _wechat_folder()
            folder.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(data)
            saved.append(f"wechat/{name}")
        except Exception as e:  # the reason is kept in the settings; the chat is told that one did not arrive
            _record_error("wechat", e)
            problems += 1
    if not saved:
        _reply("wechat", chat_id, "这个文件没有收到，原因已记在“消息应用”设置里，请再发一次。")
        return
    caption = wechat_ilink.text_of(msg).strip() or "（微信发来的文件）"
    reply = handle_inbound("wechat", chat_id, "", caption, files=tuple(saved))
    if reply:
        _reply("wechat", chat_id, reply)
    if problems:
        _reply("wechat", chat_id, f"有 {problems} 个文件没有收到，原因已记在设置里。")


def _wechat_voice(chat_id: str, msg: dict[str, Any]) -> None:
    """Hears a voice message and answers it like text marked as spoken. When it cannot be heard, the reply says why and what to do."""
    from biomni_ui.voice import service, silk

    try:
        words = wechat_ilink.hear_voice(msg)
    except service.Unavailable:
        _reply("wechat", chat_id, VOICE_NO_ENGINE)
        return
    except silk.DecoderMissing:
        _reply("wechat", chat_id, VOICE_NO_DECODER)
        return
    except Exception as e:  # a damaged or unreadable message: say so, keep the poll going
        _record_error("wechat", e)
        _reply("wechat", chat_id, VOICE_UNCLEAR)
        return
    if not words:
        _reply("wechat", chat_id, VOICE_UNCLEAR)
        return
    _wechat_reply(chat_id, f"[语音] {words}")


def start_wechat_loop() -> threading.Thread | None:
    """Starts the long poll for new WeChat messages, once per process, while a WeChat account is bound and switched on."""
    t = _wechat_thread.get("t")
    if t is not None and t.is_alive():
        return t
    p = _read()["providers"].get("wechat") or {}
    if not (p.get("enabled") and p.get("token")):
        return None
    t = threading.Thread(target=_wechat_loop, name="messaging-wechat", daemon=True)
    _wechat_thread["t"] = t
    t.start()
    return t


def _wechat_loop() -> None:
    fails = 0
    while True:
        p = _read()["providers"].get("wechat") or {}
        if not (p.get("enabled") and p.get("token")):
            return  # switched off or unbound: the loop ends
        try:
            out = wechat_ilink.get_updates(p["token"], p.get("buf", ""), p.get("base_url") or wechat_ilink.BASE)
            code = out.get("errcode") or out.get("ret") or 0
            if code == wechat_ilink.SESSION_EXPIRED:
                _record_error("wechat", "登录已过期，请在设置里重新扫码绑定")
                return
            if code:
                raise RuntimeError(str(out.get("errmsg") or "WeChat refused the request"))
            for msg in out.get("msgs") or []:
                _wechat_message(msg)
            if out.get("get_updates_buf") is not None:
                _set_wechat_buf(str(out["get_updates_buf"]))
            fails = 0
        except Exception as e:  # shown in the settings; the loop backs off and tries again
            try:
                _record_error("wechat", e)
            except Exception:  # noqa: BLE001  the note could not be saved: that must not end the loop that receives the messages
                pass
            fails += 1
            time.sleep(min(30.0, 2.0**fails))


# ------------------------------------------------------------------------------------------------ pushes

def task_finished(task_id: str, status: str) -> None:
    """Called when a task ends (see store.set_status): a short push to the paired chats, when pushes are on."""
    head = {"done": "✅ 任务完成", "error": "⚠️ 任务出错", "cancelled": "⏹ 任务已停止"}.get(status)
    if head is None:
        return
    data = _read()
    if not data.get("push", True) or not data["chats"]:
        return
    db = notes._connect()
    try:
        row = db.execute("SELECT prompt FROM tasks WHERE id = ?", (task_id,)).fetchone()
    finally:
        db.close()
    title = " ".join(((row["prompt"] if row else "") or "").split())[:60]
    message = f"{head}：{title}" if title else head
    threading.Thread(target=push, args=(message,), name="messaging-push", daemon=True).start()
