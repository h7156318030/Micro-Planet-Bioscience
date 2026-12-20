"use client";

import { useMemo } from "react";
import type { Artifact } from "@/lib/api";
import { buildSandboxedMcpHtml, MCP_APP_SANDBOX, validateMcpUiUri } from "@/lib/api/export-v2";
import { useFileText } from "@/components/results/viewers";
import { useI18n } from "@/lib/i18n";

export type McpAppFrameProps = {
  uri: string;
  html: string;
  title?: string;
  className?: string;
};

/** Strictly sandboxed MCP Apps `ui://` iframe renderer (no same-origin, no top-navigation, no forms, no network). */
export function McpAppFrame({ uri, html, title, className }: McpAppFrameProps) {
  const { t } = useI18n();

  const state = useMemo<{ ok: true; uri: string; wrappedHtml: string } | { ok: false; error: string }>(() => {
    try {
      const validUri = validateMcpUiUri(uri);
      const wrappedHtml = buildSandboxedMcpHtml(html);
      return { ok: true, uri: validUri, wrappedHtml };
    } catch (e) {
      return { ok: false, error: e instanceof Error ? e.message : String(e) };
    }
  }, [uri, html]);

  if (!state.ok) {
    return (
      <div className="rounded-xl border border-warn/40 bg-card p-4 text-sm text-warn">
        <p className="font-medium">{t("Blocked unsafe MCP UI resource")}</p>
        <p className="mt-1 text-xs opacity-80">{state.error}</p>
      </div>
    );
  }

  return (
    <div className={`flex h-full min-h-[60vh] flex-col overflow-hidden bg-card ${className ?? ""}`}>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-panel px-3 py-1.5 text-xs text-soft">
        <span className="truncate font-mono" title={state.uri}>
          {title || state.uri}
        </span>
        <span className="rounded-full border border-line bg-card px-2 py-0.5 font-mono text-micro">
          {t("Sandboxed")} · {MCP_APP_SANDBOX} · connect-src &apos;none&apos;
        </span>
      </div>
      <iframe
        title={title || state.uri}
        sandbox={MCP_APP_SANDBOX}
        referrerPolicy="no-referrer"
        srcDoc={state.wrappedHtml}
        className="min-h-[55vh] w-full flex-1 bg-white"
      />
    </div>
  );
}

/** Artifact wrapper for `.mcp-ui.html` or `ui://` result files inside FilePreview. */
export function McpAppFileView({ file }: { file: Artifact }) {
  const { t } = useI18n();
  const isInlineUri = file.path.startsWith("ui://");
  const got = useFileText(isInlineUri ? "" : file.path);

  if (!isInlineUri && !got) return <p className="p-4 text-sm text-soft">{t("Loading…")}</p>;
  if (!isInlineUri && got?.error) return <p className="p-4 text-sm text-warn">{got.error}</p>;

  const mcpUri = isInlineUri ? file.path : `ui://artifact/${encodeURIComponent(file.name)}`;
  const html = isInlineUri
    ? `<p style="font-family:system-ui;padding:16px">MCP App Resource: ${mcpUri.replace(/[<>&"]/g, "")}</p>`
    : (got?.text ?? "");

  return <McpAppFrame uri={mcpUri} html={html} title={file.name} />;
}
