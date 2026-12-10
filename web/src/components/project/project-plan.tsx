"use client";

import { useEffect, useState, type ReactNode } from "react";
import {
  acceptProjectPlan,
  addPlanItem,
  addPlanRetro,
  deletePlanItem,
  deletePlanRetro,
  getProjectPlan,
  reopenProjectPlan,
  setProjectPlanDates,
  updatePlanItem,
  type PlanItem,
  type PlanKind,
  type PlanRetro,
  type PlanStatus,
  type ProjectPlan,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { ScheduleGantt, ScheduleInsights } from "@/components/project/schedule-views";

import { cardBox } from "@/components/settings/ui";
type Change = (run: () => Promise<ProjectPlan>) => Promise<boolean>;
type PlanProps = { projectId: string; plan: ProjectPlan; change: Change };
type ItemPatch = Parameters<typeof updatePlanItem>[2];

const KIND_LABEL: Record<PlanKind, string> = { goal: "Goal", milestone: "Milestone", task: "Task", criterion: "Criterion" };
const STATUS_LABEL: Record<PlanStatus, string> = { todo: "To do", doing: "In progress", done: "Done", blocked: "Blocked" };
const STATUSES: PlanStatus[] = ["todo", "doing", "done", "blocked"];
const RETRO_KINDS: PlanRetro["kind"][] = ["worked", "improve", "lesson"];
const RETRO_LABEL: Record<PlanRetro["kind"], string> = { worked: "What went well", improve: "What to improve", lesson: "Lessons learned" };

const INPUT = "rounded-md border border-line bg-paper px-2 py-1.5 text-sm outline-none focus:border-accent";
const BUTTON = "rounded-md border border-line px-2.5 py-1 text-xs text-soft hover:text-ink disabled:opacity-40";
const PRIMARY = "rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-40";

const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** The items of a tree as one list, each item before its parts. */
function flatten(nodes: PlanItem[]): PlanItem[] {
  return nodes.flatMap((n) => [n, ...flatten(n.children)]);
}

function Bar({ value }: { value: number }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-paper-2">
      <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${value}%` }} />
    </div>
  );
}

function Block({ title, hint, children }: { title: string; hint: string; children: ReactNode }) {
  return (
    <div className={`${cardBox}`}>
      <h3 className="font-serif text-lg font-semibold">{title}</h3>
      <p className="mt-1 text-xs leading-relaxed text-soft">{hint}</p>
      <div className="mt-3">{children}</div>
    </div>
  );
}

/**
 * The project's plan, on its page: the schedule check, the period and goals, the acceptance, the breakdown with its dates and progress, the
 * Gantt chart, and the retrospective. Each change is saved at once; a refused one says why and changes nothing.
 */
export function ProjectPlanSection({ projectId }: { projectId: string }) {
  const { t } = useI18n();
  const [plan, setPlan] = useState<ProjectPlan | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    getProjectPlan(projectId).then(setPlan).catch((e) => setMsg(errorText(e)));
  }, [projectId]);

  const change: Change = async (run) => {
    setMsg(null);
    try {
      setPlan(await run());
      return true;
    } catch (e) {
      setMsg(errorText(e));
      return false;
    }
  };

  if (!plan) {
    return <section className={`mt-8 ${cardBox} text-sm text-soft`}>{msg ?? t("Loading…")}</section>;
  }
  const pr = plan.progress;
  return (
    <section className="mt-8 space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs tracking-wider text-soft">{t("Project management")}</p>
          <h2 className="font-serif text-2xl font-semibold">{t("Plan and progress")}</h2>
        </div>
        <div className="text-right text-sm">
          <p>
            {t("Overall")} <span className="font-semibold">{pr.percent}%</span>
            <span className="text-soft"> · {t("{done} of {total} items done", { done: pr.done, total: pr.total })}</span>
          </p>
          {pr.overdue > 0 && <p className="text-xs text-warn">{t("{count} overdue", { count: pr.overdue })}</p>}
          {plan.accepted_at !== null && <p className="text-xs text-accent">{t("Accepted")}</p>}
        </div>
      </div>
      <Bar value={pr.percent} />
      {msg && <p className="text-xs text-warn">{msg}</p>}
      <ScheduleInsights projectId={projectId} schedule={plan.schedule} />
      <div className="grid gap-4 lg:grid-cols-2">
        <GoalsAndPeriod projectId={projectId} plan={plan} change={change} />
        <Acceptance projectId={projectId} plan={plan} change={change} />
      </div>
      <Breakdown projectId={projectId} plan={plan} change={change} />
      <Block title={t("Gantt chart")} hint={t("Each milestone and task from its start to its due date. The bar fills to its progress; a dashed end shows where the forecast runs past it.")}>
        <ScheduleGantt schedule={plan.schedule} startDate={plan.start_date} endDate={plan.end_date} />
      </Block>
      <Retrospective projectId={projectId} plan={plan} change={change} />
    </section>
  );
}

function GoalsAndPeriod({ projectId, plan, change }: PlanProps) {
  const { t } = useI18n();
  const [title, setTitle] = useState("");
  const goals = plan.items.filter((i) => i.kind === "goal");

  const addGoal = async () => {
    const v = title.trim();
    if (v && (await change(() => addPlanItem(projectId, { kind: "goal", title: v })))) setTitle("");
  };
  const remove = (item: PlanItem) => {
    if (item.children.length > 0 && !window.confirm(t("Delete this and the parts under it?"))) return;
    void change(() => deletePlanItem(projectId, item.id));
  };
  const setDates = (start: string, end: string) => void change(() => setProjectPlanDates(projectId, { start_date: start, end_date: end }));

  return (
    <Block title={t("Goals and period")} hint={t("When the project runs, and what it is for.")}>
      <div className="grid grid-cols-2 gap-3 text-sm">
        <label className="space-y-1">
          <span className="text-xs text-soft">{t("Start")}</span>
          <input type="date" value={plan.start_date} onChange={(e) => setDates(e.target.value, plan.end_date)} className={`${INPUT} w-full`} />
        </label>
        <label className="space-y-1">
          <span className="text-xs text-soft">{t("End")}</span>
          <input type="date" value={plan.end_date} onChange={(e) => setDates(plan.start_date, e.target.value)} className={`${INPUT} w-full`} />
        </label>
      </div>
      <ul className="mt-4 divide-y divide-line">
        {goals.length === 0 && <li className="py-2 text-sm text-soft">{t("No goals yet.")}</li>}
        {goals.map((g) => (
          <li key={g.id} className="flex items-center gap-3 py-2 text-sm">
            <span className="min-w-0 flex-1 truncate">{g.title}</span>
            <span className="w-20 shrink-0">
              <Bar value={g.effective} />
            </span>
            <span className="w-10 shrink-0 text-right text-xs text-soft">{g.effective}%</span>
            <button type="button" onClick={() => remove(g)} className={BUTTON}>
              {t("Delete")}
            </button>
          </li>
        ))}
      </ul>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void addGoal();
        }}
        className="mt-3 flex gap-2"
      >
        <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder={t("A goal the project should reach")} className={`${INPUT} min-w-0 flex-1`} />
        <button type="submit" disabled={!title.trim()} className={PRIMARY}>
          {t("Add goal")}
        </button>
      </form>
    </Block>
  );
}

function Breakdown({ projectId, plan, change }: PlanProps) {
  const { t } = useI18n();
  const [kind, setKind] = useState<"milestone" | "task">("task");
  const [title, setTitle] = useState("");
  const [parent, setParent] = useState("");
  const [start, setStart] = useState("");
  const [due, setDue] = useState("");
  const [after, setAfter] = useState("");
  const goals = plan.items.filter((i) => i.kind === "goal");
  const loose = plan.items.filter((i) => i.kind === "milestone" || i.kind === "task");
  const everything = flatten(plan.items);
  // A milestone sits under a goal; a task may sit under a goal, a milestone or another task.
  const candidates = everything.filter((i) => (kind === "milestone" ? i.kind === "goal" : i.kind !== "criterion"));
  // A parent picked earlier may have been deleted or may not fit the kind now: it is then not offered, and nothing is sent for it.
  const parentNow = candidates.some((c) => c.id === parent) ? parent : "";
  const units = everything.filter((i) => (i.kind === "milestone" || i.kind === "task") && i.children.length === 0);
  const afterNow = units.some((u) => u.id === after) ? after : "";

  const add = async () => {
    const v = title.trim();
    if (!v) return;
    if (await change(() => addPlanItem(projectId, { kind, title: v, parent_id: parentNow, start, due, after_id: afterNow }))) {
      setTitle("");
      setStart("");
      setDue("");
      setAfter("");
    }
  };

  const renderRows = (nodes: PlanItem[], depth: number): ReactNode[] =>
    nodes.flatMap((n) => [
      <ItemRow key={n.id} projectId={projectId} item={n} depth={depth} change={change} units={units} />,
      ...renderRows(n.children, depth + 1),
    ]);

  return (
    <Block
      title={t("Breakdown and progress")}
      hint={t("Each goal is broken into milestones and tasks. A part marked done counts as 100%; a goal shows the average of its parts. A task can wait for another one: its forecast start then follows that task's finish.")}
    >
      {goals.length === 0 && loose.length === 0 && <p className="text-sm text-soft">{t("No milestones or tasks yet.")}</p>}
      {goals.map((g) => (
        <div key={g.id} className="mt-3 first:mt-0">
          <p className="text-sm font-medium">
            {g.title} <span className="text-xs font-normal text-soft">· {g.effective}%</span>
          </p>
          {g.children.length === 0 ? (
            <p className="pl-5 text-xs text-soft">{t("No parts yet.")}</p>
          ) : (
            <ul className="divide-y divide-line">{renderRows(g.children, 1)}</ul>
          )}
        </div>
      ))}
      {loose.length > 0 && (
        <div className="mt-4">
          <p className="text-xs text-soft">{t("Not under a goal")}</p>
          <ul className="divide-y divide-line">{renderRows(loose, 0)}</ul>
        </div>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void add();
        }}
        className="mt-4 grid gap-2 border-t border-line pt-4 sm:grid-cols-3"
      >
        <select
          value={kind}
          onChange={(e) => {
            setKind(e.target.value as "milestone" | "task");
            setParent("");
          }}
          aria-label={t("Kind")}
          className={INPUT}
        >
          <option value="task">{t("Task")}</option>
          <option value="milestone">{t("Milestone")}</option>
        </select>
        <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder={t("What has to be done")} className={`${INPUT} min-w-0`} />
        <select value={parentNow} onChange={(e) => setParent(e.target.value)} aria-label={t("Under")} className={INPUT}>
          <option value="">{t("Top level")}</option>
          {candidates.map((c) => (
            <option key={c.id} value={c.id}>
              {t(KIND_LABEL[c.kind])} · {c.title}
            </option>
          ))}
        </select>
        <label className="flex items-center gap-2 text-xs text-soft">
          {t("Start")}
          <input type="date" value={start} onChange={(e) => setStart(e.target.value)} aria-label={t("Start")} className={`${INPUT} min-w-0 flex-1`} />
        </label>
        <label className="flex items-center gap-2 text-xs text-soft">
          {t("Due")}
          <input type="date" value={due} onChange={(e) => setDue(e.target.value)} aria-label={t("Due")} className={`${INPUT} min-w-0 flex-1`} />
        </label>
        <select value={afterNow} onChange={(e) => setAfter(e.target.value)} aria-label={t("Waits for")} className={INPUT}>
          <option value="">{t("Starts on its own")}</option>
          {units.map((u) => (
            <option key={u.id} value={u.id}>
              {t("Waits for")}: {u.title}
            </option>
          ))}
        </select>
        <button type="submit" disabled={!title.trim()} className={`${PRIMARY} sm:col-span-3`}>
          {t("Add")}
        </button>
      </form>
    </Block>
  );
}

function ItemRow({ projectId, item, depth, change, units }: { projectId: string; item: PlanItem; depth: number; change: Change; units: PlanItem[] }) {
  const { t } = useI18n();
  const patch = (v: ItemPatch) => change(() => updatePlanItem(projectId, item.id, v));
  const remove = () => {
    if (item.children.length > 0 && !window.confirm(t("Delete this and the parts under it?"))) return;
    void change(() => deletePlanItem(projectId, item.id));
  };
  const leaf = item.children.length === 0;
  const waitFor = units.filter((u) => u.id !== item.id);

  return (
    <li className="flex flex-wrap items-center gap-2 py-2 text-sm" style={{ paddingLeft: depth * 20 }}>
      <span className="shrink-0 rounded bg-paper-2 px-1.5 py-0.5 text-xs text-soft">{t(KIND_LABEL[item.kind])}</span>
      <input
        key={`${item.id}:${item.title}`}
        defaultValue={item.title}
        aria-label={t("Title")}
        onBlur={(e) => {
          const v = e.target.value.trim();
          if (v && v !== item.title) void patch({ title: v });
        }}
        className="min-w-0 flex-1 basis-40 bg-transparent outline-none focus:underline"
      />
      {item.kind !== "goal" && (
        <>
          <input type="date" value={item.start} aria-label={t("Start")} onChange={(e) => void patch({ start: e.target.value })} className={INPUT} />
          <input type="date" value={item.due} aria-label={t("Due")} onChange={(e) => void patch({ due: e.target.value })} className={INPUT} />
        </>
      )}
      {item.overdue && <span className="text-xs text-warn">{t("Overdue")}</span>}
      {(item.kind === "task" || item.kind === "milestone") && leaf && (
        <select
          value={waitFor.some((u) => u.id === item.after_id) ? item.after_id : ""}
          aria-label={t("Waits for")}
          onChange={(e) => void patch({ after_id: e.target.value })}
          className={`${INPUT} max-w-[12rem]`}
        >
          <option value="">{t("Starts on its own")}</option>
          {waitFor.map((u) => (
            <option key={u.id} value={u.id}>
              {t("Waits for")}: {u.title}
            </option>
          ))}
        </select>
      )}
      <select value={item.status} aria-label={t("Status")} onChange={(e) => void patch({ status: e.target.value as PlanStatus })} className={INPUT}>
        {STATUSES.map((s) => (
          <option key={s} value={s}>
            {t(STATUS_LABEL[s])}
          </option>
        ))}
      </select>
      {leaf ? (
        <label className="flex items-center gap-1 text-xs text-soft">
          <input
            key={`${item.id}:${item.effective}:${item.status}`}
            type="number"
            min={0}
            max={100}
            defaultValue={item.effective}
            disabled={item.status === "done"}
            aria-label={t("Progress")}
            onBlur={(e) => {
              const v = Number(e.target.value);
              if (Number.isInteger(v) && v >= 0 && v <= 100 && v !== item.progress) void patch({ progress: v });
            }}
            className={`${INPUT} w-16 py-1`}
          />
          %
        </label>
      ) : (
        <span className="text-xs text-soft">
          {item.effective}% · {t("{n} parts", { n: item.children.length })}
        </span>
      )}
      <button type="button" onClick={remove} className={BUTTON}>
        {t("Delete")}
      </button>
    </li>
  );
}

function Acceptance({ projectId, plan, change }: PlanProps) {
  const { t } = useI18n();
  const [title, setTitle] = useState("");
  const [note, setNote] = useState("");
  const criteria = plan.items.filter((i) => i.kind === "criterion");
  const met = plan.progress.all_criteria_met;

  const add = async () => {
    const v = title.trim();
    if (v && (await change(() => addPlanItem(projectId, { kind: "criterion", title: v })))) setTitle("");
  };

  return (
    <Block title={t("Acceptance")} hint={t("Each criterion is a check the result must pass. Sign off once every one is done.")}>
      <ul className="divide-y divide-line">
        {criteria.length === 0 && <li className="py-2 text-sm text-soft">{t("No acceptance criteria yet.")}</li>}
        {criteria.map((c) => (
          <li key={c.id} className="flex items-center gap-2 py-2 text-sm">
            <input
              type="checkbox"
              checked={c.status === "done"}
              aria-label={c.title}
              onChange={(e) => void change(() => updatePlanItem(projectId, c.id, { status: e.target.checked ? "done" : "todo" }))}
            />
            <span className={`min-w-0 flex-1 ${c.status === "done" ? "text-soft line-through" : ""}`}>{c.title}</span>
            <button type="button" onClick={() => void change(() => deletePlanItem(projectId, c.id))} className={BUTTON}>
              {t("Delete")}
            </button>
          </li>
        ))}
      </ul>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void add();
        }}
        className="mt-3 flex gap-2"
      >
        <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder={t("A check the result must pass")} className={`${INPUT} min-w-0 flex-1`} />
        <button type="submit" disabled={!title.trim()} className={PRIMARY}>
          {t("Add")}
        </button>
      </form>
      <div className="mt-4 space-y-2 border-t border-line pt-4 text-sm">
        {plan.accepted_at !== null ? (
          <>
            <p>{t("Accepted on {date}", { date: new Date(plan.accepted_at * 1000).toLocaleDateString() })}</p>
            {plan.accept_note && <p className="whitespace-pre-wrap text-soft">{plan.accept_note}</p>}
            <button type="button" onClick={() => void change(() => reopenProjectPlan(projectId))} className={BUTTON}>
              {t("Reopen acceptance")}
            </button>
          </>
        ) : (
          <>
            <textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              rows={2}
              placeholder={t("Sign-off note, for example who accepted it and what was agreed")}
              className={`${INPUT} w-full`}
            />
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                disabled={!met}
                onClick={async () => {
                  if (await change(() => acceptProjectPlan(projectId, note.trim()))) setNote("");
                }}
                className={PRIMARY}
              >
                {t("Accept the project")}
              </button>
              {!met && <span className="text-xs text-soft">{t("Finish every criterion first.")}</span>}
            </div>
          </>
        )}
      </div>
    </Block>
  );
}

function Retrospective({ projectId, plan, change }: PlanProps) {
  const { t } = useI18n();
  const [kind, setKind] = useState<PlanRetro["kind"]>("worked");
  const [text, setText] = useState("");

  const add = async () => {
    const v = text.trim();
    if (v && (await change(() => addPlanRetro(projectId, { kind, text: v })))) setText("");
  };

  return (
    <Block title={t("Retrospective")} hint={t("What went well, what to change, and what to remember for the next project.")}>
      <div className="grid gap-4 md:grid-cols-3">
        {RETRO_KINDS.map((k) => {
          const notes = plan.retros.filter((r) => r.kind === k);
          return (
            <div key={k}>
              <p className="text-sm font-medium">{t(RETRO_LABEL[k])}</p>
              <ul className="mt-2 space-y-2">
                {notes.length === 0 && <li className="text-xs text-soft">{t("Nothing yet.")}</li>}
                {notes.map((r) => (
                  <li key={r.id} className="flex items-start gap-2 text-sm">
                    <span className="min-w-0 flex-1 whitespace-pre-wrap">{r.text}</span>
                    <button type="button" onClick={() => void change(() => deletePlanRetro(projectId, r.id))} className={BUTTON}>
                      {t("Delete")}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void add();
        }}
        className="mt-4 flex flex-wrap gap-2 border-t border-line pt-4"
      >
        <select value={kind} onChange={(e) => setKind(e.target.value as PlanRetro["kind"])} aria-label={t("Kind")} className={INPUT}>
          {RETRO_KINDS.map((k) => (
            <option key={k} value={k}>
              {t(RETRO_LABEL[k])}
            </option>
          ))}
        </select>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder={t("Write one point")} className={`${INPUT} min-w-0 flex-1`} />
        <button type="submit" disabled={!text.trim()} className={PRIMARY}>
          {t("Add")}
        </button>
      </form>
    </Block>
  );
}
