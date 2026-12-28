"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type Dispatch, type MutableRefObject, type RefObject, type SetStateAction } from "react";
import type { UploadingFile } from "@/components/conversation/attachment-cards";
import type { Approval, Draft } from "@/components/conversation/plan-draft";
import { promptHistory } from "@/components/conversation/slash";
import { ALL } from "@/components/history/project-switcher";
import {
  cancelTask,
  createTask,
  draftPlan,
  getConversation,
  getProjectSettings,
  setRunStyle as saveRunStyle,
  steerTask,
  subscribe,
  suggestTask,
  taskStillKnown,
  truncateTask,
  uploadFile,
  type Mention,
  type TaskRecord,
} from "@/lib/api";
import { tr } from "@/lib/i18n";
import { promptStore } from "@/lib/prompt-store";
import { ONCE, styleRequest, type RunStyle } from "@/lib/run-style";
import { useReview } from "@/lib/use-review";
import { isDelegation, isTaskMode, type Delegation, type TaskMode } from "@/lib/workspace";

interface UseWorkspaceTasksArgs {
  activeId: string | null;
  setActiveId: Dispatch<SetStateAction<string | null>>;
  activeIdRef: MutableRefObject<string | null>;
  projectId: string;
  draftScope: string;
  setDraftScope: Dispatch<SetStateAction<string>>;
  newDraftScope: () => string;
  uploadScope: string;
  picked: Mention[];
  setPicked: Dispatch<SetStateAction<Mention[]>>;
  input: RefObject<HTMLTextAreaElement | null>;
  refreshList: () => Promise<void>;
  setFormError: Dispatch<SetStateAction<string | null>>;
}

export function useWorkspaceTasks({
  activeId,
  setActiveId,
  activeIdRef,
  projectId,
  draftScope,
  setDraftScope,
  newDraftScope,
  uploadScope,
  picked,
  setPicked,
  input,
  refreshList,
  setFormError,
}: UseWorkspaceTasksArgs) {
  const setPrompt = promptStore.set;
  const [turns, setTurns] = useState<TaskRecord[]>([]);
  const [liveDraft, setLiveDraft] = useState("");
  const [checking, setChecking] = useState(false);
  const [mode, setMode] = useState<TaskMode>("auto");
  const [delegation, setDelegation] = useState<Delegation>("auto");
  const [delegateCount, setDelegateCount] = useState<number | null>(null);
  const [runStyle, setRunStyle] = useState<RunStyle>(ONCE);
  const [styleTick, setStyleTick] = useState(0);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [drafting, setDrafting] = useState(false);
  const [sending, setSending] = useState<string | null>(null);
  const [recall, setRecall] = useState<number | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
  const [uploads, setUploads] = useState<UploadingFile[]>([]);
  const [driveVersion, setDriveVersion] = useState(0);

  const unsub = useRef<(() => void) | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const stick = useRef(true);

  const liveId = useMemo(() => turns.find((t) => t.status === "running")?.id ?? null, [turns]);
  const running = liveId !== null;
  const lastFinished = useMemo(() => [...turns].reverse().find((t) => t.status === "done" && t.events.some((e) => e.type === "answer")) ?? null, [turns]);
  const liveRef = useRef<string | null>(null);
  liveRef.current = liveId;

  useEffect(() => {
    if (!running) return;
    const t0 = Date.now();
    const tick = setInterval(() => setElapsed(Math.floor((Date.now() - t0) / 1000)), 1000);
    const first = setTimeout(() => setElapsed(0), 0);
    return () => {
      clearInterval(tick);
      clearTimeout(first);
    };
  }, [running]);

  useEffect(() => {
    const t = setTimeout(() => {
      try {
        const saved = localStorage.getItem("taskMode");
        setMode(isTaskMode(saved) ? saved : "auto");
        const d = localStorage.getItem("delegation");
        if (d === "full") setDelegation("auto");
        else if (isDelegation(d)) setDelegation(d);
        const c = Number(localStorage.getItem("delegateCount"));
        if (c >= 1 && c <= 6) setDelegateCount(c);
      } catch {}
    }, 0);
    return () => clearTimeout(t);
  }, []);

  const onScroll = () => {
    const el = scroller.current;
    if (el) stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 120;
  };
  const lastLen = turns.reduce((n, t) => n + t.events.length, 0);
  useEffect(() => {
    if (stick.current) bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [lastLen, turns.length]);
  useEffect(() => () => unsub.current?.(), []);

  const patchTurn = useCallback((taskId: string, fn: (t: TaskRecord) => TaskRecord) => {
    setTurns((prev) => prev.map((t) => (t.id === taskId ? fn(t) : t)));
  }, []);

  const { reviewing, review, autoReview, reviewRef } = useReview(patchTurn, setFormError);

  const addSuggestions = useCallback(
    async (taskId: string) => {
      try {
        const ev = await suggestTask(taskId);
        patchTurn(taskId, (t) => ({ ...t, events: [...t.events, ev] }));
      } catch {}
    },
    [patchTurn],
  );

  const attach = useCallback(
    (id: string, from: number, answeredAlready: boolean) => {
      unsub.current?.();
      let answered = answeredAlready;
      unsub.current = subscribe(
        id,
        (ev) => {
          if (ev.type === "draft") {
            setChecking(false);
            setLiveDraft(ev.text);
            return;
          }
          if (ev.type === "notice" && ev.check) {
            setChecking(true);
            patchTurn(id, (t) => ({ ...t, events: [...t.events, ev] }));
            return;
          }
          setChecking(false);
          setLiveDraft("");
          if (ev.type === "answer") answered = true;
          patchTurn(id, (t) => ({ ...t, events: [...t.events, ev] }));
          if (ev.type === "done" || ev.type === "error" || ev.type === "cancelled") {
            patchTurn(id, (t) => ({ ...t, status: ev.type }));
            refreshList();
            if (ev.type === "done" && answered) {
              addSuggestions(id);
              if (autoReview.current) reviewRef.current(id);
            }
          }
        },
        () => {
          const conversationId = activeIdRef.current;
          void (async () => {
            if (conversationId) {
              try {
                const c = await getConversation(conversationId);
                if (activeIdRef.current === conversationId) setTurns(c.tasks);
                const stored = c.tasks.find((x) => x.id === id);
                if (stored && stored.status !== "running") return;
              } catch {}
            }
            patchTurn(id, (t) => ({ ...t, status: "interrupted" }));
            const known = await taskStillKnown(id);
            setFormError(
              known
                ? tr("Connection to the backend was lost. Check that the service is still running.")
                : tr("This task is no longer running on the backend, so its progress cannot be followed. It may have been stopped by a restart."),
            );
          })();
        },
        from,
      );
    },
    [activeIdRef, patchTurn, refreshList, addSuggestions, autoReview, reviewRef, setFormError],
  );

  const startTask = useCallback(
    async (raw: string, approval?: Approval, taskMode: TaskMode = mode) => {
      const text = raw.trim();
      if (!text || running) return;
      setFormError(null);
      setDraft(null);
      setSending(text);
      try {
        const used = picked.filter((m) => m.kind === "file" || text.includes(`@${m.label}`)).map((m) => ({ kind: m.kind, id: m.id }));
        const { id, conversation_id } = await createTask(
          text,
          activeId,
          approval,
          used,
          activeId || projectId === ALL ? undefined : projectId,
          taskMode,
          null,
          delegation,
          delegateCount ?? undefined,
          activeId ? undefined : draftScope,
        );
        setPicked([]);
        if (!activeId) setDraftScope(newDraftScope());
        setActiveId(conversation_id);
        setPrompt("");
        setLiveDraft("");
        stick.current = true;
        const attachedFiles = picked.filter((m) => m.kind === "file").map((m) => ({ name: m.label, path: m.id }));
        const initialEvents = (attachedFiles.length
          ? [{ seq: 0, ts: Date.now() / 1000, type: "attachments", files: attachedFiles }]
          : []) as unknown as TaskRecord["events"];
        setTurns((prev) => [...prev, { id, prompt: text, created: Date.now() / 1000, status: "running", events: initialEvents }]);
        attach(id, 0, false);
        refreshList();
        const style = styleRequest(runStyle, conversation_id, text);
        if (style) {
          setRunStyle(ONCE);
          saveRunStyle(style)
            .then(() => setStyleTick((n) => n + 1))
            .catch((e) => setFormError(e instanceof Error ? e.message : String(e)));
        }
      } catch (e) {
        setFormError(e instanceof Error ? e.message : String(e));
        setPrompt((typed) => typed || text);
      } finally {
        setSending(null);
      }
    },
    [running, activeId, picked, attach, refreshList, projectId, mode, delegation, delegateCount, draftScope, runStyle, setActiveId, setDraftScope, newDraftScope, setPicked, setPrompt, setFormError],
  );

  const submit = useCallback(
    async (raw: string) => {
      const text = raw.trim();
      if (!text || liveRef.current !== null || drafting) return;
      setFormError(null);
      if (mode === "auto") return startTask(text, undefined, mode);
      setSending(text);
      setPrompt("");
      setDrafting(true);
      try {
        const d = await draftPlan(text, activeId, mode);
        if (d.simple && d.questions.length === 0) {
          setDrafting(false);
          return startTask(text, undefined, mode);
        }
        setSending(null);
        setDraft({ prompt: text, questions: d.questions, plan: d.plan });
      } catch (e) {
        setFormError(tr("Plan drafting failed, so it ran directly: {error}", { error: e instanceof Error ? e.message : String(e) }));
        setDrafting(false);
        return startTask(text);
      }
      setDrafting(false);
    },
    [drafting, mode, activeId, startTask, setFormError, setPrompt],
  );

  const steerNow = useCallback(
    async (raw: string) => {
      const text = raw.trim();
      if (!text || !liveId) return;
      setFormError(null);
      try {
        await steerTask(liveId, text);
        setPrompt("");
        setRecall(null);
      } catch (e) {
        setFormError(e instanceof Error ? e.message : String(e));
      }
    },
    [liveId, setFormError, setPrompt],
  );

  const setTaskMode = (m: TaskMode) => {
    setMode(m);
    try {
      localStorage.setItem("taskMode", m);
    } catch {}
  };
  const togglePlanMode = () => setTaskMode(mode === "plan" ? "auto" : "plan");

  useEffect(() => {
    let alive = true;
    if (!projectId || projectId === "quick" || projectId === ALL) return;
    getProjectSettings(projectId)
      .then((s) => {
        if (alive && (s.task_mode === "plan" || s.task_mode === "auto")) setTaskMode(s.task_mode);
      })
      .catch((err) => {
        const msg = String(err ?? "");
        if (msg.includes("404") || /not found/i.test(msg)) {
          try {
            if (localStorage.getItem("project") === projectId) localStorage.removeItem("project");
          } catch {
            // ignore storage errors
          }
        }
      });
    return () => {
      alive = false;
    };
  }, [projectId]);

  const pickDelegation = (d: Delegation) => {
    setDelegation(d);
    try {
      localStorage.setItem("delegation", d);
    } catch {}
  };
  const pickDelegateCount = (n: number | null) => {
    setDelegateCount(n);
    try {
      if (n) localStorage.setItem("delegateCount", String(n));
      else localStorage.removeItem("delegateCount");
    } catch {}
  };

  const resendEdited = async (taskId: string, text: string) => {
    setFormError(null);
    const stopping = liveRef.current;
    if (stopping) {
      try {
        await cancelTask(stopping);
      } catch {}
    }
    let removed = false;
    for (let i = 0; i < 120 && !removed; i++) {
      if (liveRef.current === null) {
        try {
          await truncateTask(taskId);
          removed = true;
        } catch (e) {
          if (!stopping) {
            setFormError(e instanceof Error ? e.message : String(e));
            return;
          }
        }
      }
      if (!removed) await new Promise((r) => setTimeout(r, 250));
    }
    if (!removed) {
      setFormError(tr("The task is still stopping. Try again in a moment."));
      return;
    }
    setEditing(null);
    setTurns((prev) => {
      const at = prev.findIndex((x) => x.id === taskId);
      return at >= 0 ? prev.slice(0, at) : prev;
    });
    await submit(text);
  };

  const history = useMemo(() => promptHistory(turns.map((t) => t.prompt)), [turns]);
  const dismissUpload = (id: string) => setUploads((u) => u.filter((x) => x.id !== id));
  const attachFiles = async (files: FileList | File[]) => {
    const list = Array.from(files);
    if (!list.length) return;
    setFormError(null);
    for (const f of list) {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      setUploads((u) => [...u, { id, name: f.name, size: f.size, status: "uploading" }]);
      try {
        const up = await uploadFile(f, uploadScope);
        setUploads((u) => u.filter((x) => x.id !== id));
        setPicked((p) => (p.some((x) => x.kind === "file" && x.id === up.path) ? p : [...p, { kind: "file", id: up.path, label: up.name, hint: "" }]));
      } catch (e) {
        const error = e instanceof Error ? e.message : String(e);
        setUploads((u) => u.map((x) => (x.id === id ? { ...x, status: "failed", error } : x)));
      }
    }
    setDriveVersion((v) => v + 1);
    input.current?.focus();
  };

  return {
    turns,
    setTurns,
    patchTurn,
    liveDraft,
    setLiveDraft,
    checking,
    mode,
    setTaskMode,
    togglePlanMode,
    delegation,
    pickDelegation,
    delegateCount,
    pickDelegateCount,
    runStyle,
    setRunStyle,
    styleTick,
    draft,
    setDraft,
    drafting,
    sending,
    recall,
    setRecall,
    elapsed,
    editing,
    setEditing,
    uploads,
    dismissUpload,
    attachFiles,
    driveVersion,
    unsub,
    bottom,
    scroller,
    stick,
    onScroll,
    liveId,
    running,
    lastFinished,
    reviewing,
    review,
    attach,
    startTask,
    submit,
    steerNow,
    resendEdited,
    history,
  };
}
