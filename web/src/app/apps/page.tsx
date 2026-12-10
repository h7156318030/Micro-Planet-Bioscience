"use client";

import { McpStore } from "@/components/library/mcp-store";
import { useI18n } from "@/lib/i18n";

// The vendor apps (remote MCP servers) and how to connect them. The same screen is the "App store" view of Resource center → Connections (MCP); this address stays for old links.
export default function AppsPage() {
  const { t } = useI18n();
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl space-y-6 px-6 py-8">
        <p className="text-sm text-soft">{t("Apps the agent can use once connected. Each is the vendor's own remote server; the key or sign-in stays on this computer.")}</p>
        <McpStore />
      </div>
    </div>
  );
}
