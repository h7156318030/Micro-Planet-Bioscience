// Desktop notices: a task counts as finished only when it was still going at the previous look.
import { test } from "node:test";
import assert from "node:assert/strict";
import { finishedSince, snapshot } from "../src/lib/task-notify.ts";

test("a running task that finishes gives a done notice", () => {
  const before = snapshot([{ id: "a", title: "Survey", status: "running" }]);
  assert.deepEqual(finishedSince(before, [{ id: "a", title: "Survey", status: "done" }]), [{ id: "a", title: "Survey", kind: "done" }]);
});

test("a running task that errors gives a failed notice", () => {
  const before = snapshot([{ id: "a", title: "Survey", status: "running" }]);
  assert.deepEqual(finishedSince(before, [{ id: "a", title: "Survey", status: "error" }]), [{ id: "a", title: "Survey", kind: "failed" }]);
});

test("a conversation first seen already finished gives no notice", () => {
  assert.deepEqual(finishedSince(new Map(), [{ id: "a", title: "Old", status: "done" }]), []);
});

test("a task that was already done, or was cancelled, gives no notice again", () => {
  const before = snapshot([{ id: "a", title: "Old", status: "done" }, { id: "b", title: "Stopped", status: "cancelled" }]);
  assert.deepEqual(finishedSince(before, [{ id: "a", title: "Old", status: "done" }, { id: "b", title: "Stopped", status: "error" }]), []);
});

test("a task still running gives no notice", () => {
  const before = snapshot([{ id: "a", title: "Survey", status: "running" }]);
  assert.deepEqual(finishedSince(before, [{ id: "a", title: "Survey", status: "running" }]), []);
});
