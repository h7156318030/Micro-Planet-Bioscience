"""P2-2: the tool registry with JSON Schemas, and the check that runs before a tool is called.

Each tool in the catalog (biomni_tools.catalog(): Biomni's stock tools and ours) lists its parameters as name, type and default in text,
for example "List[str]" or "str|list[str]". This turns that list into a JSON Schema for the tool's arguments, and `check_arguments`
uses it before the tool runs: an argument the tool does not have, a missing required one, or a value of the wrong kind is refused with
the reason, and the model corrects the call, instead of the tool failing deep inside with a TypeError.

Two guards keep the check from refusing calls that would have worked:
- when the function itself is at hand, its real signature decides what is accepted and what is required (a description that calls a
  parameter required while the function gives it a default does not make it required), and a function with **kwargs accepts any name;
- when the type in the description and the function's own annotation disagree, the schema accepts either.

Output: the stock tools declare no output schema. Every tool's output is declared the same way (`OUTPUT_SCHEMA`): a value that is text, or
can be written as JSON, which is what run_tool turns it into. `audit()` checks every tool in the catalog and says which are not clean.
"""

from __future__ import annotations

import difflib
import inspect
import re
from typing import Any

# What a tool returns, as run_tool delivers it: text, or a value that is written out as JSON text.
OUTPUT_SCHEMA: dict[str, Any] = {"description": "Text, or a value that is written as JSON text.", "type": ["string", "number", "boolean", "array", "object", "null"]}

_SIMPLE = {"str": "string", "string": "string", "int": "integer", "integer": "integer", "float": "number", "number": "number",
           "bool": "boolean", "boolean": "boolean", "dict": "object", "mapping": "object", "none": "null", "nonetype": "null"}
_ARRAY = {"list", "tuple", "set", "sequence", "iterable", "list of", "array"}
_NOT_JSON = {"numpy.ndarray", "np.ndarray", "ndarray", "array-like", "pd.dataframe", "pandas.dataframe", "dataframe", "callable", "any", "object", "path", "pathlib.path"}
# A value of these kinds cannot be written in a JSON call; the schema accepts anything for them and marks the parameter.


def _split_top(text: str, seps: tuple[str, ...]) -> list[str]:
    """Split at the top level (outside brackets) on any of the separators."""
    parts, depth, cur, i = [], 0, "", 0
    while i < len(text):
        ch = text[i]
        if ch in "[(":
            depth += 1
        elif ch in "])":
            depth -= 1
        hit = next((s for s in seps if depth == 0 and text.startswith(s, i)), None)
        if hit:
            parts.append(cur.strip())
            cur, i = "", i + len(hit)
            continue
        cur += ch
        i += 1
    parts.append(cur.strip())
    return [p for p in parts if p]


def type_schema(text: str | None) -> dict[str, Any]:
    """JSON Schema for a type written in text: 'str', 'List[str]', 'str|list[str]', 'int or float', 'Optional[dict]', 'Tuple[int, int]'.
    A type that cannot be given in JSON (an array object, a data frame, a function) or is not recognised gives {} (anything)."""
    t = (text or "").strip().replace("typing.", "").replace("<class '", "").replace("'>", "")
    if not t:
        return {}
    alts = _split_top(t, ("|", " or "))
    if len(alts) > 1:
        schemas = [type_schema(a) for a in alts]
        return {} if any(s == {} for s in schemas) else {"anyOf": schemas}
    low = t.lower()
    if m := re.fullmatch(r"(?:optional|union)\[(.+)\]", t, re.IGNORECASE):
        inner = _split_top(m.group(1), (",",))
        schemas = [type_schema(a) for a in inner]
        if low.startswith("optional"):
            schemas.append({"type": "null"})
        return {} if any(s == {} for s in schemas) else {"anyOf": schemas}
    if low in _SIMPLE:
        return {"type": _SIMPLE[low]}
    if low in _NOT_JSON:
        return {}
    if m := re.fullmatch(r"(?:list|set|sequence|iterable)\s*(?:\[(.*)\]|of\s+(.+))", t, re.IGNORECASE):
        inner = (m.group(1) or m.group(2) or "").strip()
        item = type_schema(inner) if inner else {}
        return {"type": "array", **({"items": item} if item else {})}
    if low in _ARRAY:
        return {"type": "array"}
    if m := re.fullmatch(r"tuple\[(.*)\]", t, re.IGNORECASE):
        parts = _split_top(m.group(1), (",",))
        if parts and parts[-1] != "...":
            return {"type": "array", "prefixItems": [type_schema(p) for p in parts], "minItems": len(parts), "maxItems": len(parts)}
        return {"type": "array"}
    if re.fullmatch(r"(?:dict|mapping)\[.*\]", low):
        return {"type": "object"}
    return {}


def _annotation_text(ann: Any) -> str:
    if ann is inspect.Parameter.empty:
        return ""
    if isinstance(ann, str):
        return ann
    if isinstance(ann, type):
        return ann.__name__ if ann.__module__ == "builtins" else f"{ann.__module__}.{ann.__name__}"
    return str(ann)


def _signature(fn: Any) -> dict[str, inspect.Parameter] | None:
    try:
        return dict(inspect.signature(fn).parameters)
    except (TypeError, ValueError):
        return None


def schema_for(entry: dict[str, Any], fn: Any = None) -> dict[str, Any]:
    """The JSON Schema of a catalog entry's arguments. With the function, its annotations widen a type the description got differently."""
    sig = _signature(fn) if fn is not None else None
    properties: dict[str, Any] = {}
    required: list[str] = []
    for name, ty in entry.get("required", []):
        properties[name] = type_schema(ty)
        required.append(name)
    for item in entry.get("optional", []):
        name, ty = item[0], item[1]
        schema = dict(type_schema(ty))
        if len(item) > 2 and item[2] is not None and isinstance(item[2], (str, int, float, bool)):
            schema["default"] = item[2]
        properties[name] = schema
    if sig is not None:
        for name, schema in list(properties.items()):
            param = sig.get(name)
            ann = type_schema(_annotation_text(param.annotation)) if param is not None else {}
            core = {k: v for k, v in schema.items() if k != "default"}
            if ann and core and ann != core:  # the description and the function differ: accept either
                properties[name] = {"anyOf": [core, ann], **({"default": schema["default"]} if "default" in schema else {})}
        takes_any = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.values())
        required = [n for n in required if (n in sig and sig[n].default is inspect.Parameter.empty) or (n not in sig and takes_any)]  # only what the function really needs
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


def _coerce(value: Any, schema: dict[str, Any]) -> Any:
    """Numbers and booleans written as text are read as such, and 5.0 is 5 where an integer is wanted. Nothing else is changed."""
    kinds = {schema["type"]} if isinstance(schema.get("type"), str) else set()
    for sub in schema.get("anyOf", []):
        if isinstance(sub.get("type"), str):
            kinds.add(sub["type"])
    if "string" in kinds:
        return value
    if isinstance(value, str):
        text = value.strip()
        if "integer" in kinds and re.fullmatch(r"-?\d+", text):
            return int(text)
        if "number" in kinds and re.fullmatch(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", text):
            return float(text)
        if "boolean" in kinds and text.lower() in ("true", "false"):
            return text.lower() == "true"
    if isinstance(value, float) and "integer" in kinds and "number" not in kinds and value.is_integer():
        return int(value)
    return value


def _kind(value: Any) -> str:
    return {bool: "a boolean", int: "an integer", float: "a number", str: "text", list: "a list", dict: "an object", type(None): "null"}.get(type(value), type(value).__name__)


def _wanted(schema: dict[str, Any]) -> str:
    names = {"string": "text", "integer": "an integer", "number": "a number", "boolean": "true or false", "array": "a list", "object": "an object", "null": "null"}
    if "anyOf" in schema:
        return " or ".join(dict.fromkeys(_wanted(s) for s in schema["anyOf"]))
    t = schema.get("type")
    base = names.get(t, str(t)) if isinstance(t, str) else "a value"
    if t == "array" and isinstance(schema.get("items"), dict) and schema["items"].get("type") in names:
        base = f"a list of {names[schema['items']['type']]}"
    return base


def check_arguments(entry: dict[str, Any], arguments: dict[str, Any] | None, fn: Any = None) -> tuple[dict[str, Any], list[str]]:
    """(arguments to use, problems). A problem is a sentence the model can act on; with any problem the tool is not run."""
    from jsonschema import Draft202012Validator

    args = dict(arguments or {})
    sig = _signature(fn) if fn is not None else None
    takes_any = sig is not None and any(p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.values())
    schema = schema_for(entry, fn)
    props = schema["properties"]
    problems: list[str] = []
    known = set(sig) if sig and not takes_any else set(props) | (set(sig) if sig else set())  # the function's own parameters decide when it is at hand
    cleaned: dict[str, Any] = {}
    for key, value in args.items():
        if key not in known and not takes_any:
            close = difflib.get_close_matches(key, sorted(known), n=1, cutoff=0.6)
            problems.append(f"it has no parameter '{key}'" + (f" (did you mean '{close[0]}'?)" if close else ""))
            continue
        cleaned[key] = _coerce(value, props[key]) if key in props else value
    required = list(schema["required"])
    if sig:  # parameters the function needs that the description did not list
        required += [n for n, p in sig.items() if p.default is inspect.Parameter.empty and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY) and n not in required]
    for name in required:
        if name not in cleaned and name not in args:
            problems.append(f"the required parameter '{name}' is missing")
    validator = Draft202012Validator({"type": "object", "properties": props})
    for err in validator.iter_errors({k: v for k, v in cleaned.items() if k in props}):
        key = str(err.path[0]) if err.path else "?"
        sub = props.get(key, {})
        problems.append(f"parameter '{key}' should be {_wanted(sub)}, but {_kind(cleaned.get(key))} was given")
    return cleaned, list(dict.fromkeys(problems))


def usage_line(entry: dict[str, Any]) -> str:
    """The parameters of a tool as one short text, shown with a refusal so the next call is right."""
    req = ", ".join(f"{n}: {t}" for n, t in entry.get("required", [])) or "none"
    opt = ", ".join(f"{i[0]}: {i[1]}" + (f" = {i[2]!r}" if len(i) > 2 and i[2] is not None else "") for i in entry.get("optional", [])) or "none"
    return f"Required: {req}. Optional: {opt}."


def refusal(name: str, entry: dict[str, Any], problems: list[str]) -> str:
    return f"Tool {name} was not run: " + "; ".join(problems) + ". " + usage_line(entry)


def audit(catalog: list[dict[str, Any]], load: Any = None) -> dict[str, Any]:
    """Check every catalog entry. `load(entry)` returns the function (or None when it cannot be imported on this machine).
    Reports entries whose schema is not valid, names listed twice, parameters the description lists that the function does not
    have, parameters the function requires that the description omits, and types that could not be read (those accept anything)."""
    from jsonschema import Draft202012Validator

    bad_schema: list[str] = []
    unreadable: list[str] = []
    mismatch: list[str] = []
    seen: dict[str, int] = {}
    checked_with_function = 0
    for entry in catalog:
        name = entry.get("name", "")
        seen[name] = seen.get(name, 0) + 1
        try:
            Draft202012Validator.check_schema(schema_for(entry))
        except Exception as e:
            bad_schema.append(f"{name}: {type(e).__name__}")
        for p, ty in [(r[0], r[1]) for r in entry.get("required", [])] + [(o[0], o[1]) for o in entry.get("optional", [])]:
            if ty and type_schema(ty) == {} and not any(tok in ty.lower() for tok in _NOT_JSON):  # {} is right for a type JSON cannot carry
                unreadable.append(f"{name}.{p}: {ty}")
        fn = load(entry) if load else None
        sig = _signature(fn) if fn is not None else None
        if sig is not None:
            checked_with_function += 1
            takes_any = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.values())
            declared = [r[0] for r in entry.get("required", [])] + [o[0] for o in entry.get("optional", [])]
            for d in declared:
                if d not in sig and not takes_any:
                    mismatch.append(f"{name}: lists '{d}' but the function has no such parameter")
            for n, p in sig.items():
                if p.default is inspect.Parameter.empty and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY) and n not in declared:
                    mismatch.append(f"{name}: needs '{n}' but the description does not list it")
    return {"tools": len(catalog), "with_function": checked_with_function, "bad_schema": bad_schema,
            "duplicates": sorted(n for n, c in seen.items() if c > 1), "mismatch": mismatch, "unreadable_types": unreadable}
