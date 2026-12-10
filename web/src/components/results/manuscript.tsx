"use client";

import { useState } from "react";
import { saveFileText, type Artifact } from "@/lib/api";
import { useFileText } from "@/components/results/viewers";
import { Markdown } from "@/components/ui/markdown";
import { useI18n } from "@/lib/i18n";

/** The manuscript editor (2026-11-13, benchmark: Claude Science writes manuscripts beside their analysis with a live preview). A .md or
 *  .txt result is edited on the left and previewed on the right. Saving keeps the text it replaces as a version, so an edit can be
 *  undone from "Details and versions". Ctrl+S saves. */

export const EDITABLE_EXTS = ["md", "txt"];

export function ManuscriptEditor({ file, conversationId }: { file: Artifact; conversationId: string }) {
  const { t } = useI18n();
  const got = useFileText(file.path);
  if (!got) return <p className="p-4 text-sm text-soft">{t("Loading…")}</p>;
  if (got.error) return <p className="p-4 text-sm text-warn">{got.error}</p>;
  return <EditorBody key={file.path} file={file} conversationId={conversationId} initial={got.text ?? ""} />;
}

function EditorBody({ file, conversationId, initial }: { file: Artifact; conversationId: string; initial: string }) {
  const { t } = useI18n();
  const [text, setText] = useState(initial);
  const [base, setBase] = useState(initial); // the text as last saved (or as loaded)
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const dirty = text !== base;

  const save = async () => {
    if (!dirty || busy) return;
    setBusy(true);
    setError(null);
    try {
      const r = await saveFileText(conversationId, file.path, text);
      setBase(text);
      setStatus(r.version ? t("Saved as version {n}", { n: r.version.version }) : t("Saved"));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex h-full min-h-[60vh] flex-col gap-2 p-3">
      <div className="flex items-center gap-3 text-xs text-soft">
        <span>{dirty ? t("Unsaved changes") : status ?? ""}</span>
        {error && <span className="text-warn">{error}</span>}
        <button
          type="button"
          onClick={save}
          disabled={!dirty || busy}
          className="ml-auto rounded-full bg-accent px-3 py-1 text-xs text-white disabled:opacity-40 dark:text-black"
        >
          {busy ? t("Saving…") : t("Save")}
        </button>
      </div>
      <div className="grid min-h-0 flex-1 gap-3 md:grid-cols-2">
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
              e.preventDefault();
              void save();
            }
          }}
          spellCheck={false}
          aria-label={t("Edit {name}", { name: file.name })}
          className="min-h-[50vh] w-full resize-none rounded-md border border-line bg-panel p-3 font-mono text-code outline-none focus:border-accent"
        />
        <div className="md min-h-[50vh] overflow-auto rounded-md border border-line bg-panel p-3">
          <Markdown>{text}</Markdown>
        </div>
      </div>
    </div>
  );
}
