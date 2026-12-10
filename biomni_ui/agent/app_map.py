"""What this app offers, as the proactive agent reads it through the app_status tool: its database connectors and MCP servers, its capabilities
(office files, calendar), its libraries, its messaging apps, and whether a mailbox is connected. It only reads: no switch is changed, and a key
or a token is never shown, only whether one is set.
"""

from __future__ import annotations

from typing import Any

MAILBOX = (
    "Mailbox: no mailbox connector is built in. The office capability writes documents, spreadsheets and calendar files (.ics) that the "
    "researcher opens in their own mail or calendar app; it does not send, read or receive mail. To reach a mailbox, add a mail server with "
    "its https address and key in Settings → Connections (设置 → 连接, MCP), or add a plugin for it."
)


def _titles(items: list[dict[str, Any]]) -> str:
    return ", ".join(sorted(str(i.get("title") or i.get("id")) for i in items)) or "none"


def overview() -> str:
    """The connectors, capabilities, libraries, messaging apps and mailbox status, as short plain lines in English."""
    from biomni_ui.skills import plugins

    lines: list[str] = []
    try:
        items = plugins.status().get("plugins", [])
    except Exception as e:  # the overview still says what it could not read, and the mailbox line is always given
        items = []
        lines.append(f"Connectors: the list could not be read ({type(e).__name__}).")

    db = [i for i in items if i.get("kind") == "database"]
    on = [i for i in db if i.get("enabled")]
    off = [i for i in db if not i.get("enabled")]
    if db:
        lines.append(f"Databases (Settings → Connections, 设置 → 连接): {len(on)} on, {len(off)} off.")
        lines.append("  On: " + _titles(on))
        if off:
            lines.append("  Off: " + _titles(off))

    mcp = sorted((i for i in items if i.get("kind") == "mcp"), key=lambda x: str(x.get("title") or ""))
    if mcp:
        lines.append("MCP servers (Settings → Connections; keys are never shown):")
        for i in mcp:
            state = "on" if i.get("enabled") else "off"
            if not i.get("added"):
                setup = "not added yet"
            else:
                setup = "key set" if i.get("key_set") else "no key"
            lines.append(f"  {i.get('title') or i.get('id')}: {state}, {setup}")

    for i in items:
        if i.get("kind") == "capability":
            state = "on" if i.get("enabled") else "off"
            tools = ", ".join(i.get("tools") or []) or "no tools listed"
            lines.append(f"Capability {i.get('title') or i.get('id')}: {state}. Tools: {tools}.")

    libraries = [i for i in items if i.get("kind") == "knowledge"]
    for i in libraries:
        state = "on" if i.get("enabled") else "off"
        lines.append(f"Library {i.get('title') or i.get('id')}: {state}, {int(i.get('count') or 0)} item(s).")

    try:
        from biomni_ui.connect import channels

        st = channels.state()
        parts = []
        for p in st.get("providers", []):
            state = "on" if p.get("enabled") else "off"
            if not p.get("configured"):
                state += ", not set up"
            parts.append(f"{p.get('label') or p.get('id')}: {state}")
        lines.append("Messaging apps (Settings → Messaging apps, 设置 → 即时通讯): " + "; ".join(parts)
                     + f". Paired chats: {len(st.get('chats') or [])}.")
    except Exception as e:  # the messaging status is optional in this overview
        lines.append(f"Messaging apps: the status could not be read ({type(e).__name__}).")

    try:  # the community connectors the researcher can add with one click (Library → Connectors)
        from biomni_ui.skills import community_connectors

        free = [e["name"] for e in community_connectors.listing()["entries"] if not e.get("added")]
        if free:
            lines.append("Available to add with one click (Library → Connectors, 资料库 → 连接器): " + ", ".join(free) + ".")
    except Exception:  # the catalog is optional in this overview
        pass

    try:  # a life pack (calendar, mail, notes, files) with a member switched on: its line says how the agent uses it (PLAN.md P3-5)
        from biomni_ui.connect import app_store

        for pack in app_store.skills_in_use():
            lines.append(f"Life pack {pack['title']} is connected. How to use it: {pack['skill']}")
    except Exception:  # the packs are optional in this overview
        pass

    lines.append(MAILBOX)
    return "\n".join(lines)
