"use client";

import { useEffect, useState } from "react";
import { AppStorePanel } from "@/components/library/app-store";
import { ConnectorsPanel } from "@/components/library/connectors-panel";
import { getAppStore } from "@/lib/api";

/**
 * Where an outside service is connected to the agent: the catalogue of vendor apps (each one is the vendor's own MCP server, connected in the way it allows: one click, a client, a key,
 * or none), then the servers already connected and the way to add an address by hand. An app that the catalogue shows is not repeated below it. MCP is the way the connection is made;
 * the service behind it can be a database, documents, notes, patents or anything else.
 */
export function McpStore() {
  const [hide, setHide] = useState<string[]>([]);
  useEffect(() => {
    getAppStore()
      .then((s) => setHide(s.items.flatMap((i) => [i.id, i.url])))
      .catch(() => undefined);
  }, []);
  return (
    <div className="space-y-6">
      <AppStorePanel />
      <ConnectorsPanel kind="connectors" hide={hide} />
    </div>
  );
}
