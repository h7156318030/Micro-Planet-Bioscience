"""Unified HTTP request governance + persistent SQLite TTL response cache.

Inspired by Open-Science's `@aipoch/research-sources` request policy:
- Respects upstream `Retry-After` headers (integer seconds or HTTP-date) with bounded exponential backoff (400ms -> 4000ms)
- Per-host 429 cooldown tracking so repeated calls do not hammer rate-limited APIs
- Hard per-request timeout, total deadline budget, and max response byte cap
- Persistent SQLite WAL response cache (`ui_data/http_cache.db`) so repeated lookups of the same
  PMID/DOI/gene/compound across turns or sessions cost 0 network bytes and 0 upstream API calls.
"""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import random
import sqlite3
import threading
import time
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CACHE_DB = ROOT / "ui_data" / "http_cache.db"

RETRYABLE_HTTP_STATUS = frozenset({429, 500, 502, 503, 504})
DEFAULT_TIMEOUT_S = 20.0
DEFAULT_TOTAL_DEADLINE_S = 60.0
DEFAULT_MAX_BYTES = 16 * 1024 * 1024
DEFAULT_RETRIES = 2
DEFAULT_BACKOFF_MS = 400
MAX_BACKOFF_MS = 4000
DEFAULT_UA = "MicroPlanetBioscience/0.2.1 (+https://github.com/h7156318030/Micro-Planet-Bioscience)"

_LOCK = threading.Lock()
_HOST_COOLDOWN: dict[str, float] = {}
_CONNS: dict[str, sqlite3.Connection] = {}
_POOL_CLIENTS: dict[bool, httpx.Client] = {}


def get_client(*, trust_env: bool = True) -> httpx.Client:
    """Return a shared, thread-safe pooled httpx.Client with keep-alive connections."""
    import httpx
    from biomni_ui.core.compat import patch_httpx

    patch_httpx()
    flag = bool(trust_env)
    with _LOCK:
        c = _POOL_CLIENTS.get(flag)
        if c is not None and not c.is_closed:
            return c
        c = httpx.Client(
            limits=httpx.Limits(max_connections=64, max_keepalive_connections=32, keepalive_expiry=30.0),
            timeout=httpx.Timeout(DEFAULT_TIMEOUT_S, connect=10.0),
            headers={"User-Agent": DEFAULT_UA},
            follow_redirects=True,
            trust_env=flag,
        )
        _POOL_CLIENTS[flag] = c
        return c


def close_pool() -> None:
    """Close shared pooled httpx clients cleanly."""
    with _LOCK:
        clients = list(_POOL_CLIENTS.values())
        _POOL_CLIENTS.clear()
    for c in clients:
        try:
            c.close()
        except Exception:
            pass


atexit.register(close_pool)


def _cache_db_path() -> Path:
    env = os.environ.get("MPB_HTTP_CACHE_DB", "").strip()
    return Path(env) if env else DEFAULT_CACHE_DB


def _conn(db_path: Path | None = None) -> sqlite3.Connection:
    p = db_path or _cache_db_path()
    key = str(p.resolve())
    with _LOCK:
        c = _CONNS.get(key)
        if c is not None:
            return c
        p.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(str(p), check_same_thread=False, timeout=10.0)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS http_cache (
                cache_key TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                status INTEGER NOT NULL,
                content_type TEXT NOT NULL,
                body BLOB NOT NULL,
                body_bytes INTEGER NOT NULL,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL
            )
            """
        )
        c.execute("CREATE INDEX IF NOT EXISTS idx_http_cache_exp ON http_cache(expires_at)")
        c.commit()
        _CONNS[key] = c
        return c


def close_cache(db_path: Path | None = None) -> None:
    """Close cached SQLite connection(s) cleanly (helpful on shutdown and Windows temp cleanup)."""
    with _LOCK:
        if db_path is not None:
            key = str(db_path.resolve())
            c = _CONNS.pop(key, None)
            if c is not None:
                c.close()
        else:
            for c in list(_CONNS.values()):
                try:
                    c.close()
                except Exception:
                    pass
            _CONNS.clear()


def cache_key_for(method: str, url: str, params: dict[str, Any] | None = None, json_body: Any = None) -> str:
    payload = {
        "m": method.upper(),
        "u": url,
        "p": sorted((str(k), str(v)) for k, v in (params or {}).items()),
        "b": json_body,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def parse_retry_after_ms(header_val: str | None, attempt: int, base_ms: int = DEFAULT_BACKOFF_MS) -> int:
    if header_val:
        v = header_val.strip()
        if v.isdigit():
            return min(int(v) * 1000, 30_000)
        try:
            dt = parsedate_to_datetime(v)
            delta = int((dt.timestamp() - time.time()) * 1000)
            if delta > 0:
                return min(delta, 30_000)
        except Exception:
            pass
    bounded = min(base_ms * (2**attempt), MAX_BACKOFF_MS)
    return int(bounded + random.random() * base_ms)


def _record_cache_metric(*, hit: bool, saved_bytes: int = 0) -> None:
    try:
        from biomni_ui.core import perf_stats

        perf_stats.record_http_cache(hit=hit, saved_bytes=saved_bytes)
    except Exception:
        pass


def get_cached(key: str, *, db_path: Path | None = None) -> tuple[int, str, bytes] | None:
    now = time.time()
    try:
        c = _conn(db_path)
        with _LOCK:
            row = c.execute(
                "SELECT status, content_type, body, body_bytes, expires_at FROM http_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if not row:
                return None
            status, ctype, body, body_bytes, exp = row
            if exp < now:
                c.execute("DELETE FROM http_cache WHERE cache_key = ?", (key,))
                c.commit()
                return None
        _record_cache_metric(hit=True, saved_bytes=int(body_bytes or len(body)))
        return int(status), str(ctype), bytes(body)
    except Exception:
        return None


def put_cached(
    key: str,
    url: str,
    status: int,
    content_type: str,
    body: bytes,
    ttl_seconds: int,
    *,
    db_path: Path | None = None,
) -> None:
    if ttl_seconds <= 0:
        return
    now = time.time()
    try:
        c = _conn(db_path)
        with _LOCK:
            c.execute(
                """
                INSERT OR REPLACE INTO http_cache
                (cache_key, url, status, content_type, body, body_bytes, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (key, url[:500], int(status), content_type[:120], body, len(body), now, now + ttl_seconds),
            )
            c.commit()
    except Exception:
        pass


def prune_expired(*, db_path: Path | None = None) -> int:
    try:
        c = _conn(db_path)
        with _LOCK:
            cur = c.execute("DELETE FROM http_cache WHERE expires_at < ?", (time.time(),))
            c.commit()
            return cur.rowcount
    except Exception:
        return 0


def cache_stats(*, db_path: Path | None = None) -> dict[str, Any]:
    try:
        c = _conn(db_path)
        with _LOCK:
            row = c.execute(
                "SELECT COUNT(*), COALESCE(SUM(body_bytes), 0) FROM http_cache WHERE expires_at >= ?",
                (time.time(),),
            ).fetchone()
        return {"entries": int(row[0] or 0), "bytes": int(row[1] or 0)}
    except Exception:
        return {"entries": 0, "bytes": 0}


class ResearchHttpError(RuntimeError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def fetch(
    url: str,
    *,
    method: str = "GET",
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    json_body: Any = None,
    ttl_seconds: int = 3600,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    total_deadline_s: float = DEFAULT_TOTAL_DEADLINE_S,
    max_bytes: int = DEFAULT_MAX_BYTES,
    retries: int = DEFAULT_RETRIES,
    db_path: Path | None = None,
) -> tuple[int, str, bytes]:
    """Governed HTTP fetch with SQLite TTL cache, Retry-After backoff, host cooldown & byte cap."""
    import httpx

    ckey = cache_key_for(method, url, params, json_body)
    if ttl_seconds > 0:
        hit = get_cached(ckey, db_path=db_path)
        if hit is not None:
            return hit

    host = (urlparse(url).hostname or "").lower()
    deadline = time.monotonic() + total_deadline_s

    # Honor active host cooldown if a prior 429 told us to wait (capped at remaining deadline).
    with _LOCK:
        cool = _HOST_COOLDOWN.get(host, 0.0)
    wait_cool = cool - time.monotonic()
    if wait_cool > 0:
        if wait_cool > max(1.0, deadline - time.monotonic()):
            raise ResearchHttpError(429, f"Host {host} is rate-limited (cooldown active for {wait_cool:.1f}s).")
        time.sleep(min(wait_cool, 5.0))

    req_headers = {"User-Agent": DEFAULT_UA, **(headers or {})}
    last_exc: Exception | None = None

    for attempt in range(retries + 1):
        rem = deadline - time.monotonic()
        if rem <= 0:
            raise ResearchHttpError(408, f"Request exceeded total deadline ({total_deadline_s}s) for {host}.")
        per_timeout = min(timeout_s, rem)
        try:
            client = get_client(trust_env=True)
            with client.stream(method.upper(), url, params=params, headers=req_headers, json=json_body, timeout=per_timeout) as resp:
                    status = resp.status_code
                    ctype = resp.headers.get("content-type", "application/octet-stream")
                    if status in RETRYABLE_HTTP_STATUS and attempt < retries:
                        delay_ms = parse_retry_after_ms(resp.headers.get("retry-after"), attempt)
                        if status == 429 and host:
                            with _LOCK:
                                _HOST_COOLDOWN[host] = time.monotonic() + (delay_ms / 1000.0)
                        if time.monotonic() + (delay_ms / 1000.0) < deadline:
                            time.sleep(delay_ms / 1000.0)
                            continue
                    chunks: list[bytes] = []
                    total = 0
                    for chunk in resp.iter_bytes(65536):
                        total += len(chunk)
                        if total > max_bytes:
                            raise ResearchHttpError(413, f"Response from {host} exceeded {max_bytes} byte limit.")
                        chunks.append(chunk)
                    body = b"".join(chunks)
                    _record_cache_metric(hit=False, saved_bytes=0)
                    if status == 429 and host:
                        delay_ms = parse_retry_after_ms(resp.headers.get("retry-after"), attempt)
                        with _LOCK:
                            _HOST_COOLDOWN[host] = time.monotonic() + (delay_ms / 1000.0)
                    if status >= 400:
                        raise ResearchHttpError(status, f"HTTP {status} from {host}: {body[:240].decode('utf-8', errors='replace')}")
                    if ttl_seconds > 0:
                        put_cached(ckey, url, status, ctype, body, ttl_seconds, db_path=db_path)
                    return status, ctype, body
        except ResearchHttpError:
            raise
        except httpx.HTTPError as e:
            last_exc = e
            if attempt < retries:
                delay_ms = parse_retry_after_ms(None, attempt)
                if time.monotonic() + (delay_ms / 1000.0) < deadline:
                    time.sleep(delay_ms / 1000.0)
                    continue
            raise ResearchHttpError(503, f"Network error reaching {host}: {e}") from e

    raise ResearchHttpError(503, f"Request failed for {host}: {last_exc}")


def fetch_json(url: str, **kwargs: Any) -> Any:
    _, _, body = fetch(url, **kwargs)
    try:
        from biomni_ui.core import fast_json

        return fast_json.loads(body)
    except Exception:
        return json.loads(body.decode("utf-8", errors="replace"))


def fetch_text(url: str, **kwargs: Any) -> str:
    _, _, body = fetch(url, **kwargs)
    return body.decode("utf-8", errors="replace")


class PooledResponse:
    """Thin requests.Response-compatible wrapper around an httpx.Response."""

    def __init__(self, resp: httpx.Response, *, streamed: bool = False) -> None:
        self._resp = resp
        self._streamed = streamed
        self.status_code: int = resp.status_code
        self.headers = resp.headers
        self.url: str = str(resp.url)

    @property
    def ok(self) -> bool:
        return 200 <= self.status_code < 400

    @property
    def content(self) -> bytes:
        return self._resp.content

    @property
    def text(self) -> str:
        return self._resp.text

    def json(self) -> Any:
        return self._resp.json()

    def raise_for_status(self) -> None:
        self._resp.raise_for_status()

    def iter_content(self, chunk_size: int = 8192) -> Iterator[bytes]:
        try:
            yield from self._resp.iter_bytes(chunk_size=chunk_size)
        finally:
            if self._streamed:
                self.close()

    def close(self) -> None:
        try:
            self._resp.close()
        except Exception:
            pass

    def __enter__(self) -> PooledResponse:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()


def _cooldown_for(host: str, header_val: str | None, attempt: int) -> int:
    delay_ms = parse_retry_after_ms(header_val, attempt)
    if host:
        with _LOCK:
            _HOST_COOLDOWN[host] = max(_HOST_COOLDOWN.get(host, 0.0), time.monotonic() + (delay_ms / 1000.0))
    return delay_ms


def _send_with_pool(
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    json: Any = None,
    data: Any = None,
    files: Any = None,
    timeout: float | tuple[float, float] | None = DEFAULT_TIMEOUT_S,
    stream: bool = False,
    trust_env: bool | None = None,
    client: httpx.Client | None = None,
) -> PooledResponse:
    import httpx

    req_timeout: Any = timeout
    if isinstance(timeout, tuple) and len(timeout) == 2:
        req_timeout = httpx.Timeout(timeout[1], connect=timeout[0])
    req_headers = {"User-Agent": DEFAULT_UA, **(headers or {})}
    kw: dict[str, Any] = {"params": params, "headers": req_headers, "timeout": req_timeout}
    if json is not None:
        kw["json"] = json
    if data is not None:
        kw["data"] = data
    if files is not None:
        kw["files"] = files

    def _call(c: httpx.Client) -> PooledResponse:
        if stream:
            req = c.build_request(method.upper(), url, **kw)
            resp = c.send(req, stream=True)
            return PooledResponse(resp, streamed=True)
        resp = c.request(method.upper(), url, **kw)
        return PooledResponse(resp, streamed=False)

    if client is not None:
        return _call(client)
    if trust_env is not None:
        return _call(get_client(trust_env=trust_env))
    try:
        return _call(get_client(trust_env=True))
    except httpx.TransportError:
        return _call(get_client(trust_env=False))


def pooled_request(
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    json: Any = None,
    data: Any = None,
    files: Any = None,
    timeout: float | tuple[float, float] | None = DEFAULT_TIMEOUT_S,
    retries: int = DEFAULT_RETRIES,
    stream: bool = False,
    trust_env: bool | None = None,
    client: httpx.Client | None = None,
) -> PooledResponse:
    """Execute an HTTP request via the shared httpx pool with Retry-After + 429 cooldown governance."""
    import httpx

    host = (urlparse(url).hostname or "").lower()
    with _LOCK:
        cool = _HOST_COOLDOWN.get(host, 0.0)
    wait_cool = cool - time.monotonic()
    if wait_cool > 0:
        time.sleep(min(wait_cool, 5.0))

    last_exc: Exception | None = None
    for attempt in range(max(0, retries) + 1):
        try:
            resp = _send_with_pool(
                method,
                url,
                params=params,
                headers=headers,
                json=json,
                data=data,
                files=files,
                timeout=timeout,
                stream=stream,
                trust_env=trust_env,
                client=client,
            )
            if resp.status_code == 429:
                delay_ms = _cooldown_for(host, resp.headers.get("retry-after"), attempt)
                if attempt < retries:
                    resp.close()
                    time.sleep(delay_ms / 1000.0)
                    continue
            elif resp.status_code in RETRYABLE_HTTP_STATUS and attempt < retries:
                delay_ms = parse_retry_after_ms(resp.headers.get("retry-after"), attempt)
                resp.close()
                time.sleep(delay_ms / 1000.0)
                continue
            return resp
        except httpx.TransportError as e:
            last_exc = e
            if attempt < retries:
                delay_ms = parse_retry_after_ms(None, attempt)
                time.sleep(delay_ms / 1000.0)
                continue
            raise
    if last_exc is not None:
        raise last_exc
    raise ResearchHttpError(503, f"Request failed for {host}")


def pooled_get(url: str, **kwargs: Any) -> PooledResponse:
    return pooled_request("GET", url, **kwargs)


def pooled_post(url: str, **kwargs: Any) -> PooledResponse:
    return pooled_request("POST", url, **kwargs)
