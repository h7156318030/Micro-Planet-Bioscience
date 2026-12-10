// The film job and the film component as the page reads them (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { activeFilm, componentAction, elapsedText, finishedSince, installShare, latestDone, megabytes, progressShare, VOICES, type FilmComponent, type FilmJob } from "../src/lib/research-video.ts";

const job = (o: Partial<FilmJob>): FilmJob => ({
  id: "a", conversation_id: "c", kind: "replay", variant: "adapted", state: "running", step: 1, steps: 5, label: "read", started: 0, elapsed: 0, title: "", language: "en", error: "", voice: "", seconds: 0, player: false, ...o,
});

const component = (o: Partial<FilmComponent> = {}): FilmComponent => ({
  installed: false, parts: { node: true, dependencies: false, package: false, model: false }, supported: true, node: "24.1.0", node_needed: "22.13", download_bytes: 131120523, size: 0,
  job: { state: "idle", phase: "", percent: 0, message: "", error: "" }, ...o,
});

test("the running film and the newest finished film are found in a list that is newest first", () => {
  const films = [job({ id: "3", state: "running" }), job({ id: "2", state: "failed" }), job({ id: "1", state: "done", player: true })];
  assert.equal(activeFilm(films)?.id, "3");
  assert.equal(latestDone(films)?.id, "1");
  assert.equal(activeFilm([job({ state: "done" })]), undefined);
});

test("a finished film without a player (an MP4 of the removed quick maker) is not offered to play", () => {
  assert.equal(latestDone([job({ id: "old", state: "done", player: false }), job({ id: "new", state: "done", player: true })])?.id, "new");
  assert.equal(latestDone([job({ id: "old", state: "done", player: false })]), undefined);
});

test("elapsed time is seconds under a minute and m:ss after", () => {
  assert.equal(elapsedText(3.4), "3");
  assert.equal(elapsedText(75), "1:15");
  assert.equal(elapsedText(-2), "0");
});

test("progress counts the step being worked on as half done and never leaves 0..1", () => {
  assert.equal(progressShare({ state: "running", step: 1, steps: 5 }), 0.1);
  assert.equal(progressShare({ state: "running", step: 5, steps: 5 }), 0.9);
  assert.equal(progressShare({ state: "done", step: 5, steps: 5 }), 1);
  assert.equal(progressShare({ state: "running", step: 1, steps: 0 }), 0);
});

test("the page is told when a film it knew as running has finished, and only then", () => {
  const before = [job({ id: "1", state: "running" })];
  assert.equal(finishedSince(before, [job({ id: "1", state: "done" })])?.id, "1");
  assert.equal(finishedSince(before, [job({ id: "1", state: "failed" })])?.state, "failed");
  assert.equal(finishedSince(before, [job({ id: "1", state: "running", step: 3 })]), undefined);
  assert.equal(finishedSince([job({ id: "1", state: "done" })], [job({ id: "1", state: "done" })]), undefined); // already known as done
  assert.equal(finishedSince(before, [job({ id: "1", state: "cancelled" })]), undefined); // the person cancelled it: nothing to announce
});

test("every Chinese voice the backend accepts is offered, automatic first, and there is no English-only voice in the list", () => {
  assert.deepEqual(VOICES.map((v) => v.id), ["auto", "edge", "doubao", "windows"]);
});

test("what the page offers for the film component", () => {
  assert.equal(componentAction(component({ installed: true })), "ready");
  assert.equal(componentAction(component()), "download");
  assert.equal(componentAction(component({ job: { state: "running", phase: "model", percent: 40, message: "", error: "" } })), "installing");
  assert.equal(componentAction(component({ parts: { node: false, dependencies: false, package: false, model: false } })), "no-node");
  assert.equal(componentAction(component({ supported: false })), "unsupported");
  // an installation that is running is shown even when Node is missing (it cannot be, but the state decides)
  assert.equal(componentAction(component({ installed: true, job: { state: "running", phase: "", percent: 0, message: "", error: "" } })), "ready");
});

test("sizes are shown in whole megabytes", () => {
  assert.equal(megabytes(131120523), "125 MB");
  assert.equal(megabytes(300000), "< 1 MB");
  assert.equal(megabytes(0), "0 MB");
  assert.equal(megabytes(Number.NaN), "0 MB");
});

test("the download bar stays between 0 and 1", () => {
  assert.equal(installShare({ state: "running", phase: "model", percent: 50, message: "", error: "" }), 0.5);
  assert.equal(installShare({ state: "running", phase: "model", percent: 180, message: "", error: "" }), 1);
  assert.equal(installShare({ state: "running", phase: "", percent: -4, message: "", error: "" }), 0);
  assert.equal(installShare({ state: "done", phase: "", percent: 0, message: "", error: "" }), 1);
});
