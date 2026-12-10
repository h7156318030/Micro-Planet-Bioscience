/** One site per line: an address or a host, then (optionally) a name after a space, a comma or a tab. Blank lines and "#" comments are skipped; a host gets https://. */
export function parseSiteLines(text: string): { url: string; title: string }[] {
  const out: { url: string; title: string }[] = [];
  const seen = new Set<string>();
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    const m = /^(\S+?)(?:[\s,\t]+(.*))?$/.exec(line);
    if (!m) continue;
    let url = m[1].replace(/[,;]+$/, "");
    if (!/^https?:\/\//i.test(url)) url = `https://${url}`;
    let host = "";
    try {
      host = new URL(url).hostname;
    } catch {
      continue;
    }
    if (!host.includes(".") || seen.has(url)) continue;
    seen.add(url);
    out.push({ url, title: (m[2] ?? "").trim() || host });
  }
  return out;
}
