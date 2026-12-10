"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { listFilms } from "@/lib/api";
import { activeFilm, finishedSince, type FilmJob } from "@/lib/research-video";

/** The films of a session, kept current while one is being made (the backend makes the film, so closing the dialog or leaving the page does not stop it).
 *  `finished` is set once when a film this page saw running ends, for the notice. */
export function useFilms(conversationId: string | null) {
  const [films, setFilms] = useState<FilmJob[]>([]);
  const [finished, setFinished] = useState<FilmJob | null>(null);
  const known = useRef<FilmJob[]>([]);
  const owner = useRef<string | null>(null);

  const refresh = useCallback(async () => {
    if (!conversationId) return [] as FilmJob[];
    try {
      const { films: next } = await listFilms(conversationId);
      if (owner.current !== conversationId) return next; // the person went to another session meanwhile
      const done = finishedSince(known.current, next);
      known.current = next;
      setFilms(next);
      if (done) setFinished(done);
      return next;
    } catch {
      return known.current;
    }
  }, [conversationId]);

  useEffect(() => {
    owner.current = conversationId;
    known.current = [];
    setFilms([]);
    setFinished(null);
    if (conversationId) void refresh();
  }, [conversationId, refresh]);

  const running = !!activeFilm(films);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => void refresh(), 1500);
    return () => window.clearInterval(timer);
  }, [running, refresh]);

  return { films, refresh, running, finished, clearFinished: () => setFinished(null) };
}
