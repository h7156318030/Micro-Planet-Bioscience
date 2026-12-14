"""Lightweight account registration, offline-grace session tokens & optional cloud webhook sync.

Designed for open-core desktop commercialization:
- Captures structured researcher profile on first-time registration (email, name, role, institution, field)
- Issues a locally signed HMAC-SHA256 session token with 14-day offline grace so lab computers never lock out
- Appends registrations to `ui_data/registered_users.csv` for easy export
- When `MPB_AUTH_WEBHOOK_URL` is configured (Supabase Edge Function, Cloudflare Worker, or CRM webhook),
  syncs registration metadata asynchronously without ever sending local research data or user API keys.
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import os
import platform
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "ui_data"
ACCOUNT_FILE = DATA_DIR / "account.json"
REGISTRY_CSV = DATA_DIR / "registered_users.csv"
SECRET_FILE = DATA_DIR / "secrets" / "account_hmac.key"

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
ROLES = (
    "pi",
    "postdoc",
    "phd",
    "biotech_rd",
    "clinician",
    "student",
    "other",
)
TIERS = ("free", "pro", "team")
OFFLINE_GRACE_DAYS = 14
_LOCK = threading.Lock()


def _hmac_key(secret_file: Path = SECRET_FILE) -> bytes:
    secret_file.parent.mkdir(parents=True, exist_ok=True)
    if secret_file.is_file():
        raw = secret_file.read_bytes().strip()
        if len(raw) >= 16:
            return raw
    key = secrets.token_bytes(32)
    secret_file.write_bytes(key)
    return key


def _sign_token(payload: dict[str, Any], secret_file: Path = SECRET_FILE) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig = hmac.new(_hmac_key(secret_file), body, hashlib.sha256).hexdigest()
    return f"mpb1.{sig}"


def _verify_token(payload: dict[str, Any], token: str, secret_file: Path = SECRET_FILE) -> bool:
    if not token or not token.startswith("mpb1."):
        return False
    expected = _sign_token(payload, secret_file)
    return hmac.compare_digest(expected, token)


def entitlements_for(tier: str) -> dict[str, Any]:
    t = tier if tier in TIERS else "free"
    return {
        "tier": t,
        "byok_unlimited": True,
        "kilo_free_auto": True,
        "proactive_os_agent": True,  # Preview unlocked for all registered users in v0.2.0 beta
        "live_voice": True,
        "cloud_sync": t in ("pro", "team"),
        "managed_credits": t in ("pro", "team"),
        "team_shared_world_model": t == "team",
    }


def _webhook_url() -> str:
    return os.environ.get("MPB_AUTH_WEBHOOK_URL", "").strip()


def _post_webhook_async(record: dict[str, Any]) -> None:
    url = _webhook_url()
    if not url:
        return

    def _send() -> None:
        try:
            import httpx

            httpx.post(url, json=record, timeout=10.0)
        except Exception:
            pass

    threading.Thread(target=_send, daemon=True, name="account-webhook").start()


def _append_registry_csv(record: dict[str, Any], csv_path: Path = REGISTRY_CSV) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["user_id", "email", "name", "role", "institution", "research_field", "tier", "os", "registered_at"]
    exists = csv_path.is_file() and csv_path.stat().st_size > 0
    with csv_path.open("a", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        if not exists:
            w.writeheader()
        w.writerow({k: record.get(k, "") for k in fields})


def load(account_file: Path = ACCOUNT_FILE, secret_file: Path = SECRET_FILE) -> dict[str, Any] | None:
    if not account_file.is_file():
        return None
    try:
        data = json.loads(account_file.read_text(encoding="utf-8"))
        user = data.get("user")
        token = str(data.get("token") or "")
        if not isinstance(user, dict) or not _verify_token(user, token, secret_file):
            return None
        return data
    except (OSError, ValueError):
        return None


def register(
    *,
    email: str,
    name: str,
    role: str = "other",
    institution: str = "",
    research_field: str = "",
    consent_privacy: bool = False,
    account_file: Path = ACCOUNT_FILE,
    csv_path: Path = REGISTRY_CSV,
    secret_file: Path = SECRET_FILE,
) -> dict[str, Any]:
    clean_email = (email or "").strip().lower()
    if not EMAIL_RE.match(clean_email):
        raise ValueError("Please enter a valid email address.")
    clean_name = " ".join((name or "").split())[:80]
    if not clean_name:
        raise ValueError("Please enter your name.")
    if not consent_privacy:
        raise ValueError("Please confirm the privacy & terms consent before continuing.")
    clean_role = role if role in ROLES else "other"
    clean_inst = " ".join((institution or "").split())[:120]
    clean_field = " ".join((research_field or "").split())[:120]

    now = int(time.time())
    user_id = "mpb_" + hashlib.sha256(clean_email.encode("utf-8")).hexdigest()[:16]
    user = {
        "user_id": user_id,
        "email": clean_email,
        "name": clean_name,
        "role": clean_role,
        "institution": clean_inst,
        "research_field": clean_field,
        "tier": "free",
        "os": platform.system(),
        "registered_at": now,
        "grace_until": now + OFFLINE_GRACE_DAYS * 86400,
    }
    token = _sign_token(user, secret_file)
    stored = {"user": user, "token": token}
    with _LOCK:
        account_file.parent.mkdir(parents=True, exist_ok=True)
        account_file.write_text(json.dumps(stored, ensure_ascii=False, indent=2), encoding="utf-8")
        _append_registry_csv(user, csv_path)
    _post_webhook_async(user)
    return status(account_file=account_file, secret_file=secret_file)


def sign_out(account_file: Path = ACCOUNT_FILE) -> dict[str, Any]:
    with _LOCK:
        try:
            account_file.unlink(missing_ok=True)
        except OSError:
            pass
    return status(account_file=account_file)


def export_registry_csv(csv_path: Path = REGISTRY_CSV) -> str:
    if not csv_path.is_file():
        buf = io.StringIO()
        csv.writer(buf).writerow(["user_id", "email", "name", "role", "institution", "research_field", "tier", "os", "registered_at"])
        return buf.getvalue()
    return csv_path.read_text(encoding="utf-8")


def status(account_file: Path = ACCOUNT_FILE, secret_file: Path = SECRET_FILE) -> dict[str, Any]:
    data = load(account_file=account_file, secret_file=secret_file)
    dev_skip = os.environ.get("BIOMNI_DEV_SKIP_AUTH", "").strip() in ("1", "true", "yes")
    if data is None:
        return {
            "registered": False,
            "user": None,
            "tier": "free",
            "entitlements": entitlements_for("free"),
            "offline_grace_days": OFFLINE_GRACE_DAYS,
            "webhook_configured": bool(_webhook_url()),
            "dev_skip": dev_skip,
        }
    user = data["user"]
    tier = str(user.get("tier") or "free")
    return {
        "registered": True,
        "user": user,
        "tier": tier,
        "entitlements": entitlements_for(tier),
        "offline_grace_days": OFFLINE_GRACE_DAYS,
        "webhook_configured": bool(_webhook_url()),
        "dev_skip": dev_skip,
    }
