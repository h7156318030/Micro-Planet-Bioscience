"use client";

import { useEffect, useMemo, useState } from "react";
import type { TaskRecord } from "@/lib/api";
import { nextDelay, visibleTurns } from "@/lib/replay";

export function useWorkspaceReplay(turns: TaskRecord[], activeId: string | null, running: boolean) {
  const [replay, setReplay] = useState<{ shown: number; playing: boolean; speed: number } | null>(null);
  const replayEvents = useMemo(() => turns.flatMap((t) => t.events), [turns]);
  const replayShown = replay ? replay.shown : null;
  const shownTurns = useMemo(() => (replayShown === null ? turns : visibleTurns(turns, replayShown)), [turns, replayShown]);

  useEffect(() => {
    if (!replay || !replay.playing) return;
    if (replay.shown >= replayEvents.length) {
      setReplay((r) => (r ? { ...r, playing: false } : r));
      return;
    }
    const id = setTimeout(() => setReplay((r) => (r && r.playing ? { ...r, shown: r.shown + 1 } : r)), nextDelay(replayEvents, replay.shown, replay.speed));
    return () => clearTimeout(id);
  }, [replay, replayEvents]);

  useEffect(() => {
    setReplay(null);
  }, [activeId]);

  useEffect(() => {
    if (running) setReplay(null);
  }, [running]);

  const toggleReplay = () => setReplay((r) => (r ? null : { shown: 0, playing: false, speed: 1 }));
  const replayPlay = () =>
    setReplay((r) => (r ? (r.playing ? { ...r, playing: false } : { ...r, shown: r.shown >= replayEvents.length ? 0 : r.shown, playing: true }) : r));
  const replayStep = (delta: number) => setReplay((r) => (r ? { ...r, playing: false, shown: Math.max(0, Math.min(replayEvents.length, r.shown + delta)) } : r));
  const replaySeek = (n: number) => setReplay((r) => (r ? { ...r, playing: false, shown: n } : r));
  const replaySpeed = (s: number) => setReplay((r) => (r ? { ...r, speed: s } : r));

  return { replay, replayEvents, shownTurns, toggleReplay, replayPlay, replayStep, replaySeek, replaySpeed };
}
