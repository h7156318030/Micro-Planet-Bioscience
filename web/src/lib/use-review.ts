"use client";

import { useEffect, useRef, useState } from "react";
import { getPrefs, reviewTask, type TaskRecord } from "@/lib/api";

/** The second-model review of one answer (the "Review" button, the command palette, and the automatic review of a finished
 *  task). The page keeps the turns; this hook keeps the review state and appends the review event to its turn (N4). */
export function useReview(
  patchTurn: (taskId: string, fn: (t: TaskRecord) => TaskRecord) => void,
  setFormError: (message: string | null) => void,
) {
  const [reviewing, setReviewing] = useState<string | null>(null);
  const autoReview = useRef(false);  // the Settings switch: review every finished answer
  const reviewRef = useRef<(id: string) => void>(() => {});  // the latest review, for callbacks that run after a task ends

  const review = async (taskId: string) => {
    setReviewing(taskId);
    try {
      const ev = await reviewTask(taskId);
      patchTurn(taskId, (t) => ({ ...t, events: [...t.events, ev] }));
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e));
    } finally {
      setReviewing(null);
    }
  };

  useEffect(() => {
    reviewRef.current = review;
  });
  useEffect(() => {
    let alive = true;
    getPrefs()
      .then((v) => {
        if (alive) autoReview.current = v.prefs.auto_review;
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  return { reviewing, review, autoReview, reviewRef };
}
