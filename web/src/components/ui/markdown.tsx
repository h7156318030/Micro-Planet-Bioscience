import type { ReactNode } from "react";
import ReactMarkdown, { defaultUrlTransform, type Components, type UrlTransform } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import { apiBase } from "@/lib/api";
import remarkCjkBold from "@/lib/remark-cjk-bold";

/** The one Markdown renderer of the app: GitHub tables and task lists, and LaTeX ($...$ and $$...$$) typeset with KaTeX, so an
 *  answer or a manuscript draft shows its formulas (UI kit and manuscript support, 2026-11-13). The plugin lists are fixed here,
 *  so every place renders Markdown the same way. */
const REMARK = [remarkGfm, remarkMath, remarkCjkBold];
const REHYPE = [rehypeKatex];

/** A picture in an answer opens full size in a new tab when it is clicked. */
const OPEN_IMAGE = ({ src, alt }: { src?: unknown; alt?: string }) => {
  const href = typeof src === "string" ? src : undefined;
  return (
    <a href={href} target="_blank" rel="noreferrer" className="inline-block max-w-full">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={href} alt={alt ?? ""} className="max-h-96 max-w-full rounded-lg" />
    </a>
  );
};

export function Markdown({ children, components, urlTransform }: { children: string; components?: Components; urlTransform?: UrlTransform }) {
  return (
    <ReactMarkdown remarkPlugins={REMARK} rehypePlugins={REHYPE} components={{ img: OPEN_IMAGE, ...components }} urlTransform={urlTransform}>
      {children}
    </ReactMarkdown>
  );
}

const WINDOWS_PATH = /^[a-z]:[\\/]/i;

/** In the proactive chat a Windows file path is kept as an address (Markdown would drop it); everything else is filtered as usual. */
const chatUrl: UrlTransform = (url) => (WINDOWS_PATH.test(url) ? url : defaultUrlTransform(url));

/** A link in the proactive chat is only a link when a browser can open it: a web address, a page or file of the app, or a Windows path (which
 *  becomes a download from the app's own files endpoint). A sandbox path ("mnt/data/…") or a bare relative address leads nowhere, so only its
 *  text is shown. */
const CHAT_LINK = ({ href, children }: { href?: string; children?: ReactNode }) => {
  const url = href ?? "";
  if (/^https?:\/\/|^mailto:/i.test(url)) {
    return (
      <a href={url} target="_blank" rel="noreferrer">
        {children}
      </a>
    );
  }
  if (url.startsWith("/") && !url.startsWith("//")) return <a href={url}>{children}</a>;
  if (WINDOWS_PATH.test(url)) return <a href={`${apiBase()}/api/files?p=${encodeURIComponent(url)}&download=true`}>{children}</a>;
  return <span>{children}</span>;
};

/** Markdown for the proactive chat: links that lead nowhere are not shown as links. */
export function ChatMarkdown({ children }: { children: string }) {
  return (
    <Markdown components={{ a: CHAT_LINK }} urlTransform={chatUrl}>
      {children}
    </Markdown>
  );
}
