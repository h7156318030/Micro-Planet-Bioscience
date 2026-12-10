// Slurm jobs as the Jobs panel shows them. Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_OPTIONS, formProblems, isActive, isSlurm, resultsLine, schedulerState, toOptions, toRefresh } from "../src/lib/slurm-jobs.ts";

const form = (over: Partial<typeof DEFAULT_OPTIONS> = {}) => ({ ...DEFAULT_OPTIONS, ...over });

test("the default options can be sent as they are", () => {
  assert.deepEqual(formProblems(form()), []);
});

test("each option is checked the way the server checks it", () => {
  assert.equal(formProblems(form({ name: "a b" })).length, 1);
  assert.equal(formProblems(form({ name: "x$(id)" })).length, 1);
  assert.equal(formProblems(form({ partition: "gpu; rm -rf ~" })).length, 1);
  assert.equal(formProblems(form({ time: "soon" })).length, 1);
  assert.equal(formProblems(form({ cpus: "0" })).length, 1);
  assert.equal(formProblems(form({ cpus: "9999" })).length, 1);
  assert.equal(formProblems(form({ mem: "lots" })).length, 1);
  assert.equal(formProblems(form({ gpus: "99" })).length, 1);
  assert.equal(formProblems(form({ cpus: "2.5" })).length, 1);
});

test("time limits in every form Slurm takes are accepted", () => {
  for (const t of ["30", "01:30:00", "2-00:00:00", "90:00", ""]) assert.deepEqual(formProblems(form({ time: t })), [], t);
});

test("memory with a unit or without is accepted", () => {
  for (const m of ["16G", "512M", "2048", "1T", ""]) assert.deepEqual(formProblems(form({ mem: m })), [], m);
});

test("several problems are all listed", () => {
  assert.equal(formProblems(form({ name: "", cpus: "0", gpus: "-1" })).length, 3);
});

test("the options go to the server as numbers, and empty text is left out", () => {
  assert.deepEqual(toOptions(form()), { name: "biomni", cpus: 1, gpus: 0 });
  assert.deepEqual(toOptions(form({ partition: " gpu ", time: "01:00:00", mem: "32G", cpus: "8", gpus: "2", name: "deseq" })), {
    name: "deseq", cpus: 8, gpus: 2, partition: "gpu", time: "01:00:00", mem: "32G",
  });
});

test("only a job handed to a scheduler is a Slurm job", () => {
  assert.equal(isSlurm({ kind: "slurm" }), true);
  assert.equal(isSlurm({}), false);
});

test("a job is active while it is queued or running", () => {
  assert.equal(isActive({ status: "queued" }), true);
  assert.equal(isActive({ status: "running" }), true);
  for (const s of ["done", "failed", "cancelled", "lost"] as const) assert.equal(isActive({ status: s }), false, s);
});

test("only active cluster jobs are asked about", () => {
  const jobs = [
    { id: "a", kind: "slurm", status: "queued" },
    { id: "b", kind: "slurm", status: "done" },
    { id: "c", status: "running" },
    { id: "d", kind: "slurm", status: "running" },
  ] as never;
  assert.deepEqual(toRefresh(jobs), ["a", "d"]);
});

test("the scheduler's word is shown only for a cluster job that has one", () => {
  assert.equal(schedulerState({ kind: "slurm", slurm_state: "PENDING", status: "queued" }), "PENDING");
  assert.equal(schedulerState({ kind: "slurm", status: "queued" }), "");
  assert.equal(schedulerState({ slurm_state: "RUNNING", status: "running" }), "");
});

test("the results line names the folder and the number of files, and is empty before any were brought back", () => {
  assert.equal(resultsLine({}), null);
  const line = resultsLine({ results: { folder: "F:\\work\\conv\\slurm-4200", files: ["a", "b", "c"], fetched: 1 } });
  assert.deepEqual(line?.vars, { n: 3, folder: "slurm-4200" });
});
