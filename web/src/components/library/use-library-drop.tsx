"use client";

import { useCallback, useRef, useState, type DragEvent } from "react";
import { uploadToLibrary } from "@/lib/api";
import { carriesFiles, collectDropped, type Dropped } from "@/lib/drop-files";
import { useI18n } from "@/lib/i18n";

/**
 * Drag files or folders onto the library and they are added to a category at once: no form, no path to type. The returned `props` go on the element that takes the drop,
 * `over` is true while something is dragged over it (for the overlay), and `add` is the same upload for a file chosen with a button.
 */
export function useLibraryDrop(category: string, onDone: (summary: { ok: boolean; text: string }) => void) {
  const { t } = useI18n();
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const depth = useRef(0);

  const add = useCallback(
    async (items: Dropped[]) => {
      if (items.length === 0) return;
      setBusy(true);
      let done = 0;
      let again = 0;
      const failed: string[] = [];
      for (const it of items) {
        try {
          const r = await uploadToLibrary(category, it.file, it.subdir);
          if (r.existing) again += 1;
          else done += 1;
        } catch (e) {
          failed.push(`${it.file.name}: ${e instanceof Error ? e.message : String(e)}`);
        }
      }
      setBusy(false);
      const parts = [done ? t("{n} files added", { n: done }) : "", again ? t("{n} were already there", { n: again }) : ""].filter(Boolean).join(" · ");
      onDone(failed.length ? { ok: false, text: `${parts ? parts + " · " : ""}${t("{n} failed", { n: failed.length })}: ${failed.slice(0, 2).join("; ")}` } : { ok: true, text: parts || t("Nothing new") });
    },
    [category, onDone, t],
  );

  const props = {
    onDragEnter: (e: DragEvent) => {
      if (!carriesFiles(e.dataTransfer)) return;
      e.preventDefault();
      depth.current += 1;
      setOver(true);
    },
    onDragOver: (e: DragEvent) => {
      if (!carriesFiles(e.dataTransfer)) return;
      e.preventDefault(); // without this the browser opens the file instead
    },
    onDragLeave: (e: DragEvent) => {
      if (!carriesFiles(e.dataTransfer)) return;
      depth.current = Math.max(0, depth.current - 1);
      if (depth.current === 0) setOver(false);
    },
    onDrop: (e: DragEvent) => {
      if (!carriesFiles(e.dataTransfer)) return;
      e.preventDefault();
      depth.current = 0;
      setOver(false);
      void collectDropped(e.dataTransfer).then(add);
    },
  };
  return { over, busy, props, add };
}

/** The sheet over the page while files are dragged onto it. */
export function DropOverlay({ show, label }: { show: boolean; label: string }) {
  if (!show) return null;
  return (
    <div className="pointer-events-none absolute inset-0 z-30 grid place-items-center rounded-lg border-2 border-dashed border-accent bg-accent-soft/70 text-lg font-medium text-accent" role="status">
      {label}
    </div>
  );
}
