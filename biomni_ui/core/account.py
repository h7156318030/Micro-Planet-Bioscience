"""Real cloud account authentication & researcher profile registry via Supabase Auth + Postgres.

Security & commercialization architecture:
- Real email verification via Supabase Auth (Email + Password with email confirmation link,
  plus optional 6/8-digit OTP verification when Custom SMTP is configured).
- Every verified user's structured researcher profile (email, name, role, institution, research_field,
  app_version, platform) is synced to `public.researcher_profiles` in Supabase Postgres with strict
  Row Level Security (users can only read/write their own row and CANNOT self-upgrade `tier`).
- Authoritative subscription tier (`free` / `pro` / `team`) is read directly from Supabase Postgres.
- Local session cache is integrity-protected with an HMAC-SHA256 seal and grants a 180-day (6-month) offline
  grace window so lab/hospital networks never lock out verified researchers.
- Local PDFs, experimental datasets, and user API keys NEVER leave the user's machine.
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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "ui_data"
ACCOUNT_FILE = DATA_DIR / "account.json"
PENDING_FILE = DATA_DIR / "pending_profile.json"
REGISTRY_CSV = DATA_DIR / "registered_users.csv"
SECRET_FILE = DATA_DIR / "secrets" / "account_hmac.key"

# Public client configuration (Supabase Publishable key is designed to be public; security is enforced by Auth + PostgreSQL RLS).
DEFAULT_SUPABASE_URL = "https://xbtnuytyawwtzzjuekmh.supabase.co"
DEFAULT_SUPABASE_ANON_KEY = "sb_publishable_tjjMrYt-55_Z-EzeIW0dpA_lpPCtxEk"
DEFAULT_EMAIL_REDIRECT_URL = "https://h7156318030.github.io/Micro-Planet-Bioscience/verified.html"
APP_VERSION = "0.2.1"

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
OFFLINE_GRACE_DAYS = 180
_LOCK = threading.Lock()


def supabase_url() -> str:
    return (os.environ.get("MPB_SUPABASE_URL", "").strip() or DEFAULT_SUPABASE_URL).rstrip("/")


def supabase_anon_key() -> str:
    return os.environ.get("MPB_SUPABASE_ANON_KEY", "").strip() or DEFAULT_SUPABASE_ANON_KEY


def _sb_headers(access_token: str | None = None) -> dict[str, str]:
    key = supabase_anon_key()
    h = {
        "apikey": key,
        "Content-Type": "application/json",
    }
    if access_token:
        h["Authorization"] = f"Bearer {access_token}"
    return h


def _hmac_key(secret_file: Path = SECRET_FILE) -> bytes:
    secret_file.parent.mkdir(parents=True, exist_ok=True)
    if secret_file.is_file():
        raw = secret_file.read_bytes().strip()
        if len(raw) >= 16:
            return raw
    key = secrets.token_bytes(32)
    secret_file.write_bytes(key)
    return key


def _sign_payload(payload: dict[str, Any], secret_file: Path = SECRET_FILE) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig = hmac.new(_hmac_key(secret_file), body, hashlib.sha256).hexdigest()
    return f"mpb2.{sig}"


def _verify_payload(payload: dict[str, Any], seal: str, secret_file: Path = SECRET_FILE) -> bool:
    if not seal or not seal.startswith("mpb2."):
        return False
    expected = _sign_payload(payload, secret_file)
    return hmac.compare_digest(expected, seal)


def entitlements_for(tier: str) -> dict[str, Any]:
    t = tier if tier in TIERS else "free"
    return {
        "tier": t,
        "byok_unlimited": True,
        "kilo_free_auto": True,
        "proactive_os_agent": True,
        "live_voice": True,
        "cloud_sync": t in ("pro", "team"),
        "managed_credits": t in ("pro", "team"),
        "team_shared_world_model": t == "team",
    }


def _extract_sb_error(resp: httpx.Response) -> str:
    try:
        data = resp.json()
    except Exception:
        return f"Authentication service error (HTTP {resp.status_code})."
    raw = str(data.get("msg") or data.get("error_description") or data.get("message") or data.get("error") or "").strip()
    code = str(data.get("error_code") or "").strip().lower()
    low = raw.lower()
    if code == "email_not_confirmed" or "email not confirmed" in low:
        return "Email not verified yet. Please click the verification link in your inbox first, then click Sign In."
    if code == "invalid_credentials" or "invalid login credentials" in low:
        return "Incorrect email or password."
    if code == "user_already_exists" or "already registered" in low:
        return "This email is already registered. Please switch to Sign In."
    if code == "over_email_send_rate_limit" or "rate limit" in low:
        return "Too many verification emails sent recently. Please wait a few minutes or sign in if you already received the email."
    if code == "weak_password" or "password" in low and "6" in low:
        return "Password must be at least 6 characters."
    if code == "otp_expired" or "expired" in low:
        return "Verification code or link has expired. Please request a new one."
    return raw or f"Authentication failed (HTTP {resp.status_code})."


def _save_pending(profile: dict[str, Any], pending_file: Path = PENDING_FILE) -> None:
    try:
        pending_file.parent.mkdir(parents=True, exist_ok=True)
        pending_file.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def _load_pending(email: str, pending_file: Path = PENDING_FILE) -> dict[str, Any]:
    if not pending_file.is_file():
        return {}
    try:
        data = json.loads(pending_file.read_text(encoding="utf-8"))
        if isinstance(data, dict) and str(data.get("email") or "").lower() == email.lower():
            return data
    except (OSError, ValueError):
        pass
    return {}


def _clear_pending(pending_file: Path = PENDING_FILE) -> None:
    try:
        pending_file.unlink(missing_ok=True)
    except OSError:
        pass


def _append_registry_csv(record: dict[str, Any], csv_path: Path = REGISTRY_CSV) -> None:
    try:
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        fields = ["user_id", "email", "name", "role", "institution", "research_field", "tier", "os", "registered_at"]
        exists = csv_path.is_file() and csv_path.stat().st_size > 0
        with csv_path.open("a", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields)
            if not exists:
                w.writeheader()
            w.writerow({k: record.get(k, "") for k in fields})
    except OSError:
        pass


def _sync_cloud_profile(
    *,
    access_token: str,
    user_id: str,
    email: str,
    meta: dict[str, Any],
    pending: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    """Fetch or upsert the user's row in `public.researcher_profiles` and return (profile, synced)."""
    base = supabase_url()
    now_iso = datetime.now(timezone.utc).isoformat()
    headers = _sb_headers(access_token)

    name = str(pending.get("name") or meta.get("name") or "").strip()[:80]
    role = str(pending.get("role") or meta.get("role") or "other").strip()
    if role not in ROLES:
        role = "other"
    institution = str(pending.get("institution") or meta.get("institution") or "").strip()[:120]
    research_field = str(pending.get("research_field") or meta.get("research_field") or "").strip()[:120]

    existing: dict[str, Any] | None = None
    try:
        with httpx.Client(timeout=12.0) as client:
            r_get = client.get(
                f"{base}/rest/v1/researcher_profiles",
                params={"id": f"eq.{user_id}", "select": "*"},
                headers=headers,
            )
            if r_get.status_code == 200:
                rows = r_get.json()
                if isinstance(rows, list) and rows:
                    existing = rows[0]

            if existing is None:
                row = {
                    "id": user_id,
                    "email": email,
                    "name": name or email.split("@", 1)[0],
                    "role": role,
                    "institution": institution,
                    "research_field": research_field,
                    "tier": "free",
                    "app_version": APP_VERSION,
                    "platform": platform.system(),
                    "consent_privacy": True,
                    "last_seen_at": now_iso,
                }
                r_ins = client.post(
                    f"{base}/rest/v1/researcher_profiles",
                    headers={**headers, "Prefer": "return=representation"},
                    json=row,
                )
                if r_ins.status_code in (200, 201):
                    ins_rows = r_ins.json()
                    if isinstance(ins_rows, list) and ins_rows:
                        return ins_rows[0], True
                return row, r_ins.status_code in (200, 201, 204)
            else:
                patch: dict[str, Any] = {
                    "last_seen_at": now_iso,
                    "app_version": APP_VERSION,
                    "platform": platform.system(),
                }
                if name and not existing.get("name"):
                    patch["name"] = name
                if institution and not existing.get("institution"):
                    patch["institution"] = institution
                if research_field and not existing.get("research_field"):
                    patch["research_field"] = research_field
                if role != "other" and (not existing.get("role") or existing.get("role") == "other"):
                    patch["role"] = role
                r_upd = client.patch(
                    f"{base}/rest/v1/researcher_profiles",
                    params={"id": f"eq.{user_id}"},
                    headers={**headers, "Prefer": "return=representation"},
                    json=patch,
                )
                if r_upd.status_code == 200:
                    upd_rows = r_upd.json()
                    if isinstance(upd_rows, list) and upd_rows:
                        return upd_rows[0], True
                return {**existing, **patch}, True
    except Exception:
        return {
            "id": user_id,
            "email": email,
            "name": name or email.split("@", 1)[0],
            "role": role,
            "institution": institution,
            "research_field": research_field,
            "tier": "free",
        }, False


def _persist_verified_session(
    *,
    sb_user: dict[str, Any],
    access_token: str,
    refresh_token: str,
    expires_in: int = 3600,
    account_file: Path = ACCOUNT_FILE,
    pending_file: Path = PENDING_FILE,
    csv_path: Path = REGISTRY_CSV,
    secret_file: Path = SECRET_FILE,
) -> dict[str, Any]:
    user_id = str(sb_user.get("id") or "").strip()
    email = str(sb_user.get("email") or "").strip().lower()
    if not user_id or not email:
        raise ValueError("Invalid authentication response from cloud server.")

    meta = sb_user.get("user_metadata") or {}
    pending = _load_pending(email, pending_file=pending_file)
    profile, cloud_synced = _sync_cloud_profile(
        access_token=access_token,
        user_id=user_id,
        email=email,
        meta=meta if isinstance(meta, dict) else {},
        pending=pending,
    )

    now = int(time.time())
    tier = str(profile.get("tier") or "free")
    if tier not in TIERS:
        tier = "free"

    user = {
        "user_id": user_id,
        "email": email,
        "email_verified": True,
        "name": str(profile.get("name") or meta.get("name") or email.split("@", 1)[0]),
        "role": str(profile.get("role") or meta.get("role") or "other"),
        "institution": str(profile.get("institution") or meta.get("institution") or ""),
        "research_field": str(profile.get("research_field") or meta.get("research_field") or ""),
        "tier": tier,
        "os": platform.system(),
        "registered_at": now,
        "last_verified_at": now,
        "grace_until": now + OFFLINE_GRACE_DAYS * 86400,
        "provider": "supabase",
        "cloud_synced": cloud_synced,
    }
    seal = _sign_payload(user, secret_file)
    stored = {
        "provider": "supabase",
        "user": user,
        "seal": seal,
        "session": {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_at": now + max(300, int(expires_in or 3600)),
        },
    }
    with _LOCK:
        account_file.parent.mkdir(parents=True, exist_ok=True)
        account_file.write_text(json.dumps(stored, ensure_ascii=False, indent=2), encoding="utf-8")
        _append_registry_csv(user, csv_path)
    _clear_pending(pending_file=pending_file)
    return status(account_file=account_file, secret_file=secret_file)


def signup(
    *,
    email: str,
    password: str,
    name: str,
    role: str = "other",
    institution: str = "",
    research_field: str = "",
    consent_privacy: bool = False,
    redirect_to: str = "",
    account_file: Path = ACCOUNT_FILE,
    pending_file: Path = PENDING_FILE,
    csv_path: Path = REGISTRY_CSV,
    secret_file: Path = SECRET_FILE,
) -> dict[str, Any]:
    """Create a real Supabase account with mandatory email verification."""
    clean_email = (email or "").strip().lower()
    if not EMAIL_RE.match(clean_email):
        raise ValueError("Please enter a valid email address.")
    if not password or len(password) < 6:
        raise ValueError("Password must be at least 6 characters.")
    clean_name = " ".join((name or "").split())[:80]
    if not clean_name:
        raise ValueError("Please enter your name.")
    if not consent_privacy:
        raise ValueError("Please confirm the privacy & terms consent before continuing.")

    clean_role = role if role in ROLES else "other"
    clean_inst = " ".join((institution or "").split())[:120]
    clean_field = " ".join((research_field or "").split())[:120]

    meta = {
        "name": clean_name,
        "role": clean_role,
        "institution": clean_inst,
        "research_field": clean_field,
        "app_version": APP_VERSION,
        "platform": platform.system(),
        "consent_privacy": True,
    }
    final_redirect = (redirect_to or "").strip() or DEFAULT_EMAIL_REDIRECT_URL
    url = f"{supabase_url()}/auth/v1/signup?redirect_to={quote(final_redirect, safe='')}"

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                url,
                headers=_sb_headers(),
                json={"email": clean_email, "password": password, "data": meta},
            )
    except httpx.HTTPError as e:
        raise ValueError(f"Could not reach authentication server. Please check your internet connection. ({e})") from e

    if resp.status_code not in (200, 201):
        raise ValueError(_extract_sb_error(resp))

    data = resp.json()
    # Supabase returns identities: [] when the email is already registered (anti-enumeration behavior).
    user_obj = data.get("user") if isinstance(data.get("user"), dict) else (data if data.get("id") else {})
    identities = user_obj.get("identities")
    if isinstance(identities, list) and len(identities) == 0:
        raise ValueError("This email is already registered. Please switch to Sign In.")

    access_token = str(data.get("access_token") or "").strip()
    refresh_token = str(data.get("refresh_token") or "").strip()
    if access_token and user_obj.get("id"):
        return _persist_verified_session(
            sb_user=user_obj,
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=int(data.get("expires_in") or 3600),
            account_file=account_file,
            pending_file=pending_file,
            csv_path=csv_path,
            secret_file=secret_file,
        )

    # Normal secure path: email verification link was sent!
    _save_pending({"email": clean_email, **meta}, pending_file=pending_file)
    return {
        "status": "verification_required",
        "registered": False,
        "email": clean_email,
        "message": "Verification email sent! Please click the confirmation link in your inbox (on this PC or your phone), then sign in.",
    }


def signin(
    *,
    email: str,
    password: str,
    account_file: Path = ACCOUNT_FILE,
    pending_file: Path = PENDING_FILE,
    csv_path: Path = REGISTRY_CSV,
    secret_file: Path = SECRET_FILE,
) -> dict[str, Any]:
    """Sign in with a verified Supabase email + password."""
    clean_email = (email or "").strip().lower()
    if not EMAIL_RE.match(clean_email):
        raise ValueError("Please enter a valid email address.")
    if not password:
        raise ValueError("Please enter your password.")

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                f"{supabase_url()}/auth/v1/token?grant_type=password",
                headers=_sb_headers(),
                json={"email": clean_email, "password": password},
            )
    except httpx.HTTPError as e:
        raise ValueError(f"Could not reach authentication server. Please check your internet connection. ({e})") from e

    if resp.status_code != 200:
        raise ValueError(_extract_sb_error(resp))

    data = resp.json()
    sb_user = data.get("user") or {}
    access_token = str(data.get("access_token") or "").strip()
    refresh_token = str(data.get("refresh_token") or "").strip()
    if not access_token or not sb_user.get("id"):
        raise ValueError("Authentication response missing session token.")

    return _persist_verified_session(
        sb_user=sb_user,
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=int(data.get("expires_in") or 3600),
        account_file=account_file,
        pending_file=pending_file,
        csv_path=csv_path,
        secret_file=secret_file,
    )


def resend_verification(*, email: str, redirect_to: str = "") -> dict[str, Any]:
    clean_email = (email or "").strip().lower()
    if not EMAIL_RE.match(clean_email):
        raise ValueError("Please enter a valid email address.")
    payload: dict[str, Any] = {"type": "signup", "email": clean_email}
    final_redirect = (redirect_to or "").strip() or DEFAULT_EMAIL_REDIRECT_URL
    url = f"{supabase_url()}/auth/v1/resend?redirect_to={quote(final_redirect, safe='')}"
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(url, headers=_sb_headers(), json=payload)
    except httpx.HTTPError as e:
        raise ValueError(f"Could not reach authentication server: {e}") from e
    if resp.status_code not in (200, 201, 204):
        raise ValueError(_extract_sb_error(resp))
    return {"ok": True, "email": clean_email}


def complete_callback(
    *,
    access_token: str,
    refresh_token: str = "",
    expires_in: int = 3600,
    account_file: Path = ACCOUNT_FILE,
    pending_file: Path = PENDING_FILE,
    csv_path: Path = REGISTRY_CSV,
    secret_file: Path = SECRET_FILE,
) -> dict[str, Any]:
    """Verify a Supabase callback access_token directly against `/auth/v1/user` and establish the session."""
    tok = (access_token or "").strip()
    if not tok:
        raise ValueError("Missing access token in verification callback.")
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.get(f"{supabase_url()}/auth/v1/user", headers=_sb_headers(tok))
    except httpx.HTTPError as e:
        raise ValueError(f"Could not verify token with cloud server: {e}") from e
    if resp.status_code != 200:
        raise ValueError(_extract_sb_error(resp))
    sb_user = resp.json()
    return _persist_verified_session(
        sb_user=sb_user,
        access_token=tok,
        refresh_token=(refresh_token or "").strip(),
        expires_in=expires_in,
        account_file=account_file,
        pending_file=pending_file,
        csv_path=csv_path,
        secret_file=secret_file,
    )


def verify_otp(
    *,
    email: str,
    token: str,
    account_file: Path = ACCOUNT_FILE,
    pending_file: Path = PENDING_FILE,
    csv_path: Path = REGISTRY_CSV,
    secret_file: Path = SECRET_FILE,
) -> dict[str, Any]:
    """Verify a 6- or 8-digit Supabase email OTP code (for signup or magic-link flows)."""
    clean_email = (email or "").strip().lower()
    clean_code = re.sub(r"\s+", "", token or "")
    if not EMAIL_RE.match(clean_email):
        raise ValueError("Please enter a valid email address.")
    if not clean_code or len(clean_code) < 6:
        raise ValueError("Please enter the verification code from your email.")

    last_err = "Invalid or expired verification code."
    for otp_type in ("signup", "email", "magiclink"):
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    f"{supabase_url()}/auth/v1/verify",
                    headers=_sb_headers(),
                    json={"email": clean_email, "token": clean_code, "type": otp_type},
                )
            if resp.status_code == 200:
                data = resp.json()
                sb_user = data.get("user") or {}
                access_token = str(data.get("access_token") or "").strip()
                refresh_token = str(data.get("refresh_token") or "").strip()
                if access_token and sb_user.get("id"):
                    return _persist_verified_session(
                        sb_user=sb_user,
                        access_token=access_token,
                        refresh_token=refresh_token,
                        expires_in=int(data.get("expires_in") or 3600),
                        account_file=account_file,
                        pending_file=pending_file,
                        csv_path=csv_path,
                        secret_file=secret_file,
                    )
            else:
                last_err = _extract_sb_error(resp)
        except httpx.HTTPError as e:
            raise ValueError(f"Could not reach authentication server: {e}") from e
    raise ValueError(last_err)


def refresh_session(
    *,
    account_file: Path = ACCOUNT_FILE,
    pending_file: Path = PENDING_FILE,
    csv_path: Path = REGISTRY_CSV,
    secret_file: Path = SECRET_FILE,
) -> dict[str, Any]:
    """Refresh Supabase JWT and re-fetch authoritative plan tier from Postgres."""
    data = load(account_file=account_file, secret_file=secret_file)
    if data is None:
        raise ValueError("Not signed in.")
    sess = data.get("session") or {}
    rt = str(sess.get("refresh_token") or "").strip()
    at = str(sess.get("access_token") or "").strip()
    if rt:
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    f"{supabase_url()}/auth/v1/token?grant_type=refresh_token",
                    headers=_sb_headers(),
                    json={"refresh_token": rt},
                )
            if resp.status_code == 200:
                ref = resp.json()
                if ref.get("access_token") and ref.get("user"):
                    return _persist_verified_session(
                        sb_user=ref["user"],
                        access_token=str(ref["access_token"]),
                        refresh_token=str(ref.get("refresh_token") or rt),
                        expires_in=int(ref.get("expires_in") or 3600),
                        account_file=account_file,
                        pending_file=pending_file,
                        csv_path=csv_path,
                        secret_file=secret_file,
                    )
        except httpx.HTTPError:
            pass
    if at:
        return complete_callback(
            access_token=at,
            refresh_token=rt,
            account_file=account_file,
            pending_file=pending_file,
            csv_path=csv_path,
            secret_file=secret_file,
        )
    return status(account_file=account_file, secret_file=secret_file)


def load(account_file: Path = ACCOUNT_FILE, secret_file: Path = SECRET_FILE) -> dict[str, Any] | None:
    if not account_file.is_file():
        return None
    try:
        data = json.loads(account_file.read_text(encoding="utf-8"))
        # Strictly require real Supabase-verified session (ignore legacy unverified local accounts).
        if data.get("provider") != "supabase":
            return None
        user = data.get("user")
        seal = str(data.get("seal") or "")
        if not isinstance(user, dict) or not user.get("email_verified"):
            return None
        if not _verify_payload(user, seal, secret_file):
            return None
        # Enforce 14-day offline grace window.
        now = int(time.time())
        grace_until = int(user.get("grace_until") or 0)
        if grace_until and now > grace_until:
            return None
        return data
    except (OSError, ValueError):
        return None


def sign_out(account_file: Path = ACCOUNT_FILE, pending_file: Path = PENDING_FILE, secret_file: Path = SECRET_FILE) -> dict[str, Any]:
    data = load(account_file=account_file, secret_file=secret_file)
    if data:
        at = str((data.get("session") or {}).get("access_token") or "").strip()
        if at:
            try:
                with httpx.Client(timeout=5.0) as client:
                    client.post(f"{supabase_url()}/auth/v1/logout", headers=_sb_headers(at))
            except Exception:
                pass
    with _LOCK:
        try:
            account_file.unlink(missing_ok=True)
        except OSError:
            pass
    _clear_pending(pending_file=pending_file)
    return status(account_file=account_file, secret_file=secret_file)


def export_registry_csv(csv_path: Path = REGISTRY_CSV) -> str:
    if not csv_path.is_file():
        buf = io.StringIO()
        csv.writer(buf).writerow(["user_id", "email", "name", "role", "institution", "research_field", "tier", "os", "registered_at"])
        return buf.getvalue()
    return csv_path.read_text(encoding="utf-8")


def status(account_file: Path = ACCOUNT_FILE, secret_file: Path = SECRET_FILE) -> dict[str, Any]:
    data = load(account_file=account_file, secret_file=secret_file)
    # Verification-code gate removed: local desktop workspace is always unlocked and uses the first-launch Welcome & Profile setup instead.
    if data is None:
        return {
            "registered": True,
            "provider": "local",
            "cloud_auth": False,
            "email_verified": False,
            "verification_removed": True,
            "user": None,
            "tier": "free",
            "entitlements": entitlements_for("free"),
            "offline_grace_days": OFFLINE_GRACE_DAYS,
            "offline_remaining_days": OFFLINE_GRACE_DAYS,
            "webhook_configured": False,
            "dev_skip": True,
        }
    user = data["user"]
    tier = str(user.get("tier") or "free")
    now = int(time.time())
    grace_until = int(user.get("grace_until") or (now + OFFLINE_GRACE_DAYS * 86400))
    rem_days = max(0, int((grace_until - now + 86399) // 86400))
    return {
        "registered": True,
        "provider": "supabase",
        "cloud_auth": True,
        "email_verified": bool(user.get("email_verified")),
        "verification_removed": True,
        "user": user,
        "tier": tier,
        "entitlements": entitlements_for(tier),
        "offline_grace_days": OFFLINE_GRACE_DAYS,
        "offline_remaining_days": rem_days,
        "webhook_configured": True,
        "dev_skip": True,
    }
