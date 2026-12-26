"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ALL } from "@/components/history/project-switcher";
import {
  getConversation,
  getHealth,
  listConversations,
  listProjects,
  searchSessions,
  setUnread,
  type ConversationSummary,
  type Health,
  type Project,
  type SearchHit,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { greeting } from "@/lib/workspace";

export function useWorkspaceBootstrap(activeId: string | null) {
  const { t } = useI18n();
  const [health, setHealth] = useState<Health | null>(null);
  const [offline, setOffline] = useState(false);
  const [convs, setConvs] = useState<ConversationSummary[]>([]);
  const [search, setSearch] = useState("");
  const [sidebarView, setSidebarView] = useState<"project" | "time">("project");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState("quick");
  const [hello, setHello] = useState("Hello");

  useEffect(() => {
    try {
      const v = localStorage.getItem("sidebarView");
      if (v === "time" || v === "project") setSidebarView(v);
    } catch {}
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => setHello(greeting()), 0);
    return () => clearTimeout(timer);
  }, []);

  const refreshProjects = useCallback(async () => {
    try {
      setProjects(await listProjects());
    } catch {}
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => {
      try {
        setProjectId(localStorage.getItem("project") ?? "quick");
      } catch {}
      refreshProjects();
    }, 0);
    return () => clearTimeout(timer);
  }, [refreshProjects]);

  useEffect(() => {
    if (!projects.length || projectId === ALL || projects.some((p) => p.id === projectId)) return;
    const timer = setTimeout(() => {
      setProjectId("quick");
      try {
        localStorage.setItem("project", "quick");
      } catch {}
    }, 0);
    return () => clearTimeout(timer);
  }, [projects, projectId]);

  useEffect(() => {
    const q = search.trim();
    if (q.length < 2) {
      setHits(null);
      return;
    }
    let current = true;
    const timer = setTimeout(() => {
      searchSessions(q, sidebarView === "project" ? undefined : projectId === ALL ? undefined : projectId)
        .then((r) => current && setHits(r.results))
        .catch(() => current && setHits([]));
    }, 250);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [search, sidebarView, projectId]);

  const selectProject = (id: string) => {
    setProjectId(id);
    try {
      localStorage.setItem("project", id);
    } catch {}
  };

  const refreshList = useCallback(async () => {
    try {
      const next = await listConversations();
      setConvs((prev) => (JSON.stringify(prev) === JSON.stringify(next) ? prev : next));
    } catch {}
  }, []);

  const markRead = useCallback((id: string) => {
    setUnread(id, false)
      .then(() => setConvs((prev) => prev.map((c) => (c.id === id ? { ...c, unread: 0 } : c))))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (activeId && convs.some((c) => c.id === activeId && c.unread)) markRead(activeId);
  }, [convs, activeId, markRead]);

  useEffect(() => {
    let alive = true;
    const poll = async () => {
      try {
        const h = await getHealth();
        if (alive) {
          setHealth((prev) => (JSON.stringify(prev) === JSON.stringify(h) ? prev : h));
          setOffline(false);
        }
      } catch {
        if (alive) setOffline(true);
      }
    };
    const init = async () => {
      await poll();
      await refreshList();
    };
    init();
    const tmr = setInterval(poll, 5000);
    const tmr2 = setInterval(() => {
      if (document.visibilityState !== "hidden") void refreshList();
    }, 3000);
    return () => {
      alive = false;
      clearInterval(tmr);
      clearInterval(tmr2);
    };
  }, [refreshList]);

  const rememberView = (kind: "conv" | "project" | "chat" | null, id: string | null) => {
    try {
      localStorage.removeItem("view.conv");
      localStorage.removeItem("view.project");
      localStorage.removeItem("view.chat");
      if (kind && id) localStorage.setItem(`view.${kind}`, id);
    } catch {}
  };

  const ready = !!health?.agent_ready && !offline && !health?.setup;
  const connection = offline
    ? { dot: "bg-warn", text: t("Backend not connected") }
    : !health
      ? { dot: "bg-soft", text: t("Connecting…") }
      : health.setup
        ? { dot: "bg-warn", text: t(health.setup) }
        : health.agent_error
          ? { dot: "bg-warn", text: t("Agent failed to load: {error}", { error: health.agent_error }) }
          : !health.agent_ready
            ? { dot: "bg-soft pulse", text: t("Agent loading…") }
            : health.busy
              ? { dot: "bg-accent pulse", text: t("Running") }
              : { dot: "bg-accent", text: t("Ready") };

  return {
    health,
    offline,
    convs,
    search,
    setSearch,
    sidebarView,
    setSidebarView,
    hits,
    projects,
    projectId,
    selectProject,
    refreshProjects,
    refreshList,
    markRead,
    rememberView,
    hello,
    ready,
    connection,
  };
}

export function useWorkspaceViewRestore(handlers: {
  openConversation: (id: string) => Promise<void>;
  goToProject: (id: string) => void;
  newChat: () => void;
  rememberView: (kind: "conv" | "project" | "chat" | null, id: string | null) => void;
}) {
  const restoredView = useRef(false);
  const [viewReady, setViewReady] = useState(false);
  const handlersRef = useRef(handlers);
  handlersRef.current = handlers;

  useEffect(() => {
    if (restoredView.current) return;
    restoredView.current = true;
    const safety = setTimeout(() => setViewReady(true), 3000);
    let conv: string | null = null;
    let proj: string | null = null;
    let chat: string | null = null;
    const spInit = new URLSearchParams(window.location.search);
    const wantTask = spInit.get("task") === "1";
    const wantOpen = spInit.has("open") || spInit.has("c");
    let reload = false;
    try {
      reload = sessionStorage.getItem("workspace.tab") === "1";
      sessionStorage.setItem("workspace.tab", "1");
      conv = localStorage.getItem("view.conv");
      proj = localStorage.getItem("view.project");
      chat = localStorage.getItem("view.chat");
    } catch {}
    const restore = () => {
      if (conv) {
        const id = conv;
        void getConversation(id)
          .then(() => handlersRef.current.openConversation(id))
          .catch(() => handlersRef.current.rememberView(null, null))
          .finally(() => {
            clearTimeout(safety);
            setViewReady(true);
          });
      } else if (proj) {
        const id = proj;
        setTimeout(() => {
          handlersRef.current.goToProject(id);
          clearTimeout(safety);
          setViewReady(true);
        }, 0);
      } else if (chat) {
        clearTimeout(safety);
        setTimeout(() => {
          handlersRef.current.newChat();
          setViewReady(true);
        }, 0);
      } else {
        clearTimeout(safety);
        setViewReady(true);
      }
    };
    const home = () => {
      clearTimeout(safety);
      handlersRef.current.rememberView(null, null);
      if (wantTask) setTimeout(() => handlersRef.current.newChat(), 0);
      setViewReady(true);
    };
    void getHealth()
      .then((h) => {
        let sameStart = false;
        try {
          sameStart = localStorage.getItem("view.boot") === (h.boot ?? "");
          localStorage.setItem("view.boot", h.boot ?? "");
        } catch {}
        if (wantOpen) {
          clearTimeout(safety);
          setViewReady(true);
        } else if (reload && sameStart && (conv || proj || chat)) restore();
        else home();
      })
      .catch(() => (wantOpen ? setViewReady(true) : reload && (conv || proj || chat) ? restore() : home()));
  }, []);

  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("task") === "1") window.history.replaceState(null, "", "/");
  }, []);

  useEffect(() => {
    const sp = new URLSearchParams(window.location.search);
    const id = sp.get("open") || sp.get("c");
    if (!id) return;
    void handlersRef.current.openConversation(id);
    if (sp.get("open")) window.history.replaceState(null, "", "/");
  }, []);

  return viewReady;
}
