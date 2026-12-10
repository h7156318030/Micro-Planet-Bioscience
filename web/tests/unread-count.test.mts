// The unread count on the logo (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { countUnread } from "../src/lib/unread.ts";

test("only unread, non-archived sessions are counted", () => {
  assert.equal(countUnread([{ unread: 1 }, { unread: 0 }, { unread: 1, archived: 1 }, {}]), 1);
});

test("no rows, or none unread, counts zero", () => {
  assert.equal(countUnread([]), 0);
  assert.equal(countUnread([{ unread: 0 }]), 0);
});
