"use client";

import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { DEFAULT_PANELS, readPanels, type PanelId } from "@/components/shell/layout-menu";
import type { Artifact } from "@/lib/api";

export function useWorkspaceLayout(activeId: string | null, homeMode: "projects" | "project" | "chat", turnsLength: number) {
  const [showRight, setShowRight] = useState(false);
  const [showLeft, setShowLeft] = useState(true);
  const [drawer, setDrawer] = useState<"left" | "right" | null>(null);
  const [panels, setPanels] = useState<Record<PanelId, boolean>>(() => ({ ...DEFAULT_PANELS }));
  const [openFiles, setOpenFiles] = useState<Artifact[]>([]);
  const [panelTab, setPanelTab] = useState<string>("files");
  const [leftW, setLeftW] = useState(264);
  const [rightW, setRightW] = useState(440);
  const [swapped, setSwapped] = useState(false);
  const gridRef = useRef<HTMLDivElement>(null);
  const searchBox = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const t = setTimeout(() => setPanels(readPanels()), 0);
    return () => clearTimeout(t);
  }, []);

  useEffect(() => {
    const t = setTimeout(() => {
      try {
        setShowRight(localStorage.getItem("showRight") === "1");
        setShowLeft(localStorage.getItem("showLeft") !== "0");
      } catch {}
    }, 0);
    return () => clearTimeout(t);
  }, []);

  useEffect(() => {
    try {
      const l = Number(localStorage.getItem("layout.leftW"));
      const r = Number(localStorage.getItem("layout.rightW"));
      if (l) setLeftW(Math.min(640, Math.max(180, l)));
      if (r) setRightW(Math.min(1000, Math.max(240, r)));
      setSwapped(localStorage.getItem("layout.swapped") === "1");
    } catch {}
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem("layout.leftW", String(leftW));
      localStorage.setItem("layout.rightW", String(rightW));
      localStorage.setItem("layout.swapped", swapped ? "1" : "0");
    } catch {}
  }, [leftW, rightW, swapped]);

  useEffect(() => {
    setOpenFiles([]);
    setPanelTab("files");
  }, [activeId]);

  const openInPanel = (a: Artifact) => {
    setOpenFiles((prev) => (prev.some((f) => f.path === a.path) ? prev : [...prev, a]));
    setPanelTab("file:" + a.path);
    setShowRight(true);
    if (typeof window !== "undefined" && window.matchMedia("(max-width: 1023px)").matches) setDrawer("right");
  };

  const closePanelFile = (path: string) => {
    setOpenFiles((prev) => prev.filter((f) => f.path !== path));
    setPanelTab((cur) => (cur === "file:" + path ? "files" : cur));
  };

  const toggleRight = () =>
    setShowRight((v) => {
      try {
        localStorage.setItem("showRight", v ? "0" : "1");
      } catch {}
      return !v;
    });

  const toggleLeft = () =>
    setShowLeft((v) => {
      try {
        localStorage.setItem("showLeft", v ? "0" : "1");
      } catch {}
      return !v;
    });

  const showLeftColumn = () => {
    setShowLeft(true);
    try {
      localStorage.setItem("showLeft", "1");
    } catch {}
    if (window.matchMedia("(max-width: 1023px)").matches) setDrawer("left");
    setTimeout(() => searchBox.current?.focus(), 0);
  };

  const startColumnDrag = (which: "left" | "right") => (event: ReactPointerEvent) => {
    event.preventDefault();
    const box = gridRef.current?.getBoundingClientRect();
    if (!box) return;
    const onMove = (e: PointerEvent) => {
      if (which === "left") setLeftW(Math.min(640, Math.max(180, swapped ? box.right - e.clientX : e.clientX - box.left)));
      else setRightW(Math.min(1000, Math.max(240, swapped ? e.clientX - box.left : box.right - e.clientX)));
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  const rightVisible = Boolean(activeId) && (showRight || openFiles.length > 0);
  const onHome = homeMode === "projects" && !activeId && turnsLength === 0;
  const leftShown = showLeft && !onHome;
  const leftTrack = leftShown ? `${leftW}px` : "";
  const rightTrack = rightVisible ? `${rightW}px` : "";
  const gridCols = (swapped ? [rightTrack, "minmax(0,1fr)", leftTrack] : [leftTrack, "minmax(0,1fr)", rightTrack]).filter(Boolean).join(" ");

  return {
    showRight,
    setShowRight,
    showLeft,
    drawer,
    setDrawer,
    panels,
    setPanels,
    openFiles,
    panelTab,
    setPanelTab,
    openInPanel,
    closePanelFile,
    leftW,
    setLeftW,
    rightW,
    setRightW,
    swapped,
    toggleSwap: () => setSwapped((s) => !s),
    gridRef,
    searchBox,
    startColumnDrag,
    gridCols,
    rightVisible,
    onHome,
    leftShown,
    toggleRight,
    toggleLeft,
    showLeftColumn,
  };
}
