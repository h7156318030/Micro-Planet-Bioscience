"""High-speed JSON wrapper powered by Rust `orjson` with transparent stdlib fallback."""

from __future__ import annotations

import json as _stdlib_json
from typing import Any

try:
    import orjson as _orjson

    BACKEND = "orjson"

    def dumps(obj: Any) -> str:
        return _orjson.dumps(obj, option=_orjson.OPT_NON_STR_KEYS).decode("utf-8")

    def dumps_bytes(obj: Any) -> bytes:
        return _orjson.dumps(obj, option=_orjson.OPT_NON_STR_KEYS)

    def loads(data: str | bytes | bytearray) -> Any:
        return _orjson.loads(data)

except Exception:  # pragma: no cover - fallback when orjson is absent
    BACKEND = "stdlib_json"

    def dumps(obj: Any) -> str:
        return _stdlib_json.dumps(obj, ensure_ascii=False, separators=(",", ":"))

    def dumps_bytes(obj: Any) -> bytes:
        return dumps(obj).encode("utf-8")

    def loads(data: str | bytes | bytearray) -> Any:
        if isinstance(data, (bytes, bytearray)):
            data = data.decode("utf-8")
        return _stdlib_json.loads(data)
