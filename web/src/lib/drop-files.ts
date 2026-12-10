/** Files and folders dragged onto the page: each file with the folder it sat in ("Study/Run1"), so a dropped folder keeps its own folders. */
export type Dropped = { file: File; subdir: string };

// The parts of the browser's file-system entry API that are used (typed here: the DOM lib does not declare them all).
type Entry = { isFile: boolean; isDirectory: boolean; name: string; file?: (ok: (f: File) => void, fail: (e: unknown) => void) => void; createReader?: () => { readEntries: (ok: (e: Entry[]) => void, fail: (e: unknown) => void) => void } };

const MAX_FILES = 500; // a dropped folder of thousands of files is not uploaded one by one

async function walk(entry: Entry, parent: string, out: Dropped[]): Promise<void> {
  if (out.length >= MAX_FILES) return;
  if (entry.isFile && entry.file) {
    const file = await new Promise<File>((ok, fail) => entry.file!(ok, fail));
    out.push({ file, subdir: parent });
  } else if (entry.isDirectory && entry.createReader) {
    const reader = entry.createReader();
    const here = parent ? `${parent}/${entry.name}` : entry.name;
    for (;;) {
      const batch = await new Promise<Entry[]>((ok, fail) => reader.readEntries(ok, fail));
      if (batch.length === 0) break;
      for (const child of batch) await walk(child, here, out);
    }
  }
}

/** The files of a drop, folders included (read with the browser's entry API; a browser without it gives the plain files). */
export async function collectDropped(dt: DataTransfer): Promise<Dropped[]> {
  const out: Dropped[] = [];
  const items = [...(dt.items ?? [])];
  const entries = items.map((i) => (i as unknown as { webkitGetAsEntry?: () => Entry | null }).webkitGetAsEntry?.() ?? null);
  if (entries.length > 0 && entries.every((e) => e !== null)) {
    for (const e of entries) await walk(e as Entry, "", out);
    return out;
  }
  return [...dt.files].map((file) => ({ file, subdir: "" }));
}

/** Whether a drag carries files (and not text or a link dragged inside the page). */
export function carriesFiles(dt: DataTransfer | null): boolean {
  return !!dt && [...(dt.types ?? [])].includes("Files");
}
