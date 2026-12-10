"use client";

import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKeyboardEvent, type PointerEvent as ReactPointerEvent } from "react";
import Link from "next/link";
import { PersonalizationSection } from "@/components/settings/prefs-sections";
import { AppearanceSection } from "@/components/settings/appearance-section";
import { ProfileCard } from "@/components/settings/profile-card";
import { ProjectsSection } from "@/components/settings/projects-section";
import { ComputeSection } from "@/components/settings/compute-section";
import { CredentialsSection } from "@/components/settings/credentials-section";
import { ClassificationSection } from "@/components/settings/classification-section";
import { NetworkSection } from "@/components/settings/network-section";
import { MessagingSection } from "@/components/settings/messaging-section";
import { VoiceSection } from "@/components/settings/voice-section";
import { RemoteSection } from "@/components/settings/remote-section";
import { ArchiveSection } from "@/components/settings/archive-section";
import { NotificationsCard } from "@/components/settings/notifications-card";
import { AgentPage, DataPage, GeneralPage, MemoryPage, ModelsPage, PermissionsPage, RuntimePage, UsagePage } from "@/components/settings/pages";
import { SECTION_PURPOSE, filterSettings, groupOf, labelOf, navGroups, pageOf, resolveSection, searchSettings } from "@/lib/settings-nav";
import { useI18n } from "@/lib/i18n";

/** The navigation column's width, in px: the user drags the divider beside it. Kept in this browser. */
const NAV_KEY = "biomni.settingsNav";
const NAV_DEFAULT = 220;
const navClamp = (w: number) => Math.min(480, Math.max(160, Math.round(w)));

function Section({ id }: { id: string }) {
  switch (id) {
    case "general":
      return <GeneralPage />;
    case "compute":
      return <ComputeSection />;
    case "notifications":
      return <NotificationsCard />;
    case "profile":
      return <ProfileCard />;
    case "personalization":
      return <PersonalizationSection />;
    case "appearance":
      return <AppearanceSection />;
    case "models":
      return <ModelsPage />;
    case "agent":
      return <AgentPage />;
    case "memory":
      return <MemoryPage />;
    case "projects":
      return <ProjectsSection />;
    case "permissions":
      return <PermissionsPage />;
    case "runtime":
      return <RuntimePage />;
    case "remote":
      return <RemoteSection />;
    case "archived":
      return <ArchiveSection />;
    case "network":
      return <NetworkSection />;
    case "messaging":
      return <MessagingSection />;
    case "voice":
      return <VoiceSection />;
    case "credentials":
      return <CredentialsSection />;
    case "classification":
      return <ClassificationSection />;
    case "usage":
      return <UsagePage />;
    default:
      return <DataPage />;
  }
}

/**
 * The settings, as AIPOCH's settings window: a centred sheet with a navigation column and the section beside it. `embedded` lays it
 * over the workspace (a dimmed backdrop; Esc, the backdrop and ✕ close it) so opening it does not leave the task; otherwise it is the
 * page at /settings. Back and forward move through the sections visited.
 */
export function SettingsShell({
  embedded = false,
  initialSection,
  initialTab,
  onClose,
}: {
  embedded?: boolean;
  initialSection?: string;
  initialTab?: string;
  onClose?: () => void;
}) {
  const { t } = useI18n();
  // The sections visited, for the back and forward buttons.
  const [trail, setTrail] = useState<{ id: string; tab?: string }[]>([]);
  const [at, setAt] = useState(-1);
  const [section, setSection] = useState("models");
  const [query, setQuery] = useState("");
  const [nonce, setNonce] = useState(0); // every visit to a section, even to the one open, mounts its page again so its tab is read from the address
  const searchRef = useRef<HTMLInputElement>(null);
  const [navW, setNavW] = useState(NAV_DEFAULT);
  const drag = useRef<{ x: number; w: number } | null>(null);
  const groups = filterSettings(query, navGroups());
  const hits = searchSettings(query, (s) => t(s));

  // The address (?section=…) names the section, so a link can open a specific one. Old names still resolve.
  useEffect(() => {
    const timer = setTimeout(() => {
      const params = new URLSearchParams(window.location.search);
      const s = resolveSection(initialSection ?? params.get("section"));
      if (s) {
        setSection(s);
        if (initialSection) {
          // the tab is read from the address by the section's own page
          window.history.replaceState(null, "", initialTab ? `?section=${s}&tab=${initialTab}` : `?section=${s}`);
          setNonce((n) => n + 1);
        }
        setTrail([{ id: s, tab: initialSection ? initialTab : (params.get("tab") ?? undefined) }]);
        setAt(0);
      } else {
        setTrail([{ id: "models" }]);
        setAt(0);
      }
    }, 0);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Embedded over the workspace: the address is put back as it was, and Escape closes the sheet.
  useEffect(() => {
    if (!embedded) return;
    const original = window.location.href;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.defaultPrevented) onClose?.();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      window.history.replaceState(null, "", original);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [embedded]);

  // The width the user last chose for the navigation column.
  useEffect(() => {
    try {
      const v = Number(localStorage.getItem(NAV_KEY));
      if (v) setNavW(navClamp(v));
    } catch {
      // storage blocked: the default width
    }
  }, []);

  const saveNav = (w: number) => {
    try {
      localStorage.setItem(NAV_KEY, String(w));
    } catch {
      // not kept: the width still applies until the page is closed
    }
  };
  const onSplitDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    drag.current = { x: e.clientX, w: navW };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const onSplitMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (d) setNavW(navClamp(d.w + e.clientX - d.x));
  };
  const onSplitUp = () => {
    if (!drag.current) return;
    drag.current = null;
    saveNav(navW);
  };
  const onSplitKey = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const w = navClamp(navW + (e.key === "ArrowRight" ? 16 : -16));
    setNavW(w);
    saveNav(w);
  };

  // Ctrl+K (or ⌘K) moves the cursor to the search box, as in AIPOCH Open-Science.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        searchRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  /** Opens a section, and its tab when one is named (search results name one). */
  const show = (id: string, tab?: string) => {
    setSection(id);
    setNonce((n) => n + 1);
    window.history.replaceState(null, "", tab ? `?section=${id}&tab=${tab}` : `?section=${id}`);
  };
  const go = (id: string, tab?: string) => {
    show(id, tab);
    const next = [...trail.slice(0, at + 1), { id, tab }];
    setTrail(next);
    setAt(next.length - 1);
  };
  const step = (dir: -1 | 1) => {
    const i = at + dir;
    if (i < 0 || i >= trail.length) return;
    setAt(i);
    show(trail[i].id, trail[i].tab);
  };

  // Enter in the search box opens the first match.
  const onSearchKey = (e: ReactKeyboardEvent<HTMLInputElement>) => {
    if (e.key !== "Enter") return;
    if (query.trim()) {
      const first = hits[0];
      if (first) go(first.section, first.tab);
      return;
    }
    const first = groups.flatMap((g) => g.items)[0];
    if (first) go(first.id);
  };

  return (
    // The header is fixed at the top; the navigation and the content are two columns that scroll on their own, so a long page does not move the list of sections.
    <div
      className={embedded ? "fixed inset-0 z-50 bg-black/40 md:p-6" : "h-full bg-paper-2 md:p-6"}
      onMouseDown={(e) => {
        if (embedded && e.target === e.currentTarget) onClose?.();
      }}
    >
    <div role={embedded ? "dialog" : undefined} aria-modal={embedded ? true : undefined} aria-label={t("Settings")} className="mx-auto flex h-full max-w-[1240px] flex-col overflow-y-auto bg-panel md:overflow-hidden md:rounded-2xl md:border md:border-line md:shadow-xl">
      {/* The window's own bar: back and forward through what was visited, the name, and close. */}
      <div className="flex shrink-0 items-center gap-1 border-b border-line px-3 py-2">
        <button type="button" onClick={() => step(-1)} disabled={at <= 0} aria-label={t("Back")} title={t("Back")} className="disabled:opacity-30 grid size-8 place-items-center rounded-lg text-soft hover:bg-card hover:text-ink">
          <span aria-hidden="true">←</span>
        </button>
        <button type="button" onClick={() => step(1)} disabled={at >= trail.length - 1} aria-label={t("Forward")} title={t("Forward")} className="disabled:opacity-30 grid size-8 place-items-center rounded-lg text-soft hover:bg-card hover:text-ink">
          <span aria-hidden="true">→</span>
        </button>
        <span className="mx-2 h-4 w-px bg-line" />
        <span className="text-sm font-medium">{t("Settings")}</span>
        {embedded ? (
          <button type="button" onClick={onClose} aria-label={t("Close settings")} title={t("Back to the workspace")} className="ml-auto grid size-8 place-items-center rounded-lg text-soft hover:bg-card hover:text-ink">
            <span aria-hidden="true">✕</span>
          </button>
        ) : (
          <Link href="/" aria-label={t("Close settings")} title={t("Back to the workspace")} className="ml-auto grid size-8 place-items-center rounded-lg text-soft hover:bg-card hover:text-ink">
            <span aria-hidden="true">✕</span>
          </Link>
        )}
      </div>
      <div className="mx-auto w-full max-w-[1200px] shrink-0 px-6 pt-6">
        {/* Settings redesign: the header names the section, its group, and what the page is for. */}
        <p className="text-xs text-soft">
          {t("Settings")}
          {groupOf(section) && <> / {t(groupOf(section) as string)}</>}
        </p>
        <h1 className="mt-1 font-serif text-3xl font-semibold">{t(labelOf(section) ?? "Settings")}</h1>
        {SECTION_PURPOSE[section] && <p className="mt-1 text-sm text-soft">{t(SECTION_PURPOSE[section])}</p>}
      </div>
      <div
        className="mx-auto grid min-h-0 w-full max-w-[1200px] flex-1 px-6 pb-8 pt-6 md:grid-cols-[var(--nav-w,15rem)_12px_minmax(0,1fr)]"
        style={{ "--nav-w": `${navW}px` } as CSSProperties}
      >
          <nav aria-label={t("Settings sections")} className="min-h-0 space-y-4 md:overflow-y-auto md:pr-1">
            <Link href="/" className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm text-soft hover:bg-card hover:text-ink">
              <span aria-hidden="true">←</span>
              {t("Back to the workspace")}
            </Link>
            <input
              ref={searchRef}
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={onSearchKey}
              placeholder={t("Search settings")}
              aria-label={t("Search settings")}
              title="Ctrl+K"
              className="w-full rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent"
            />
            {query.trim() &&
              (hits.length === 0 ? (
                <p className="px-2 text-sm text-soft">{t("No settings match your search.")}</p>
              ) : (
                <ul className="space-y-0.5">
                  {hits.map((h) => {
                    const sectionName = t(labelOf(h.section) ?? h.section);
                    return (
                      <li key={`${h.section}:${h.tab ?? ""}`}>
                        <button type="button" onClick={() => go(h.section, h.tab)} className="w-full rounded-lg px-2.5 py-1.5 text-left text-sm text-soft hover:bg-card hover:text-ink">
                          <span className="block text-ink">{t(h.tab ? h.label : (labelOf(h.section) ?? h.section))}</span>
                          {h.tab && (
                            <span className="block text-xs text-soft">
                              {t(groupOf(h.section) ?? "")} › {sectionName}
                            </span>
                          )}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              ))}
            {!query.trim() && groups.map((g) => (
              <div key={g.label}>
                <p className="mb-1 px-2 text-xs tracking-wider text-soft">{t(g.label)}</p>
                <ul className="flex flex-wrap gap-1 md:block md:space-y-0.5">
                  {g.items.map((i) => (
                    <li key={i.id}>
                      <button
                        type="button"
                        aria-current={pageOf(section) === i.id ? "page" : undefined}
                        onClick={() => go(i.id)}
                        className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm ${pageOf(section) === i.id ? "bg-accent-soft font-medium text-accent" : "text-soft hover:bg-card hover:text-ink"}`}
                      >
                        <span className="w-4 text-center" aria-hidden="true">
                          {i.icon}
                        </span>
                        {t(i.label)}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </nav>
          <div
            role="separator"
            aria-orientation="vertical"
            aria-label={t("Resize the columns")}
            aria-valuemin={160}
            aria-valuemax={480}
            aria-valuenow={navW}
            tabIndex={0}
            title={t("Resize the columns")}
            onPointerDown={onSplitDown}
            onPointerMove={onSplitMove}
            onPointerUp={onSplitUp}
            onPointerCancel={onSplitUp}
            onKeyDown={onSplitKey}
            className="group hidden cursor-col-resize touch-none select-none justify-center outline-none md:flex"
          >
            <span className="w-px rounded bg-line group-hover:bg-accent group-focus-visible:bg-accent" />
          </div>
          <main className="min-h-0 min-w-0 space-y-6 md:overflow-y-auto md:pl-2">
            <Section key={`${section}:${nonce}`} id={section} />
          </main>
      </div>
    </div>
    </div>
  );
}
