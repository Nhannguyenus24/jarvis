import assert from "node:assert/strict";
import { test } from "node:test";
import { parse } from "../jarvis/web/render.js";

test("markdown becomes blocks", () => {
  assert.deepEqual(parse("# Trip\nHello\nthere\n\n- a\n- b\n1. c\n\n| x | y |\n|---|---|\n| 1 | 2 |\n```\n<b>\n```"), [
    { type: "heading", text: "Trip" },
    { type: "text", text: "Hello\nthere" },
    { type: "list", items: ["a", "b"] },
    { type: "ordered", items: ["c"] },
    { type: "table", rows: [["x", "y"], ["1", "2"]] },
    { type: "code", text: "<b>" },
  ]);
});

test("unfinished markdown does not hang or throw", () => {
  assert.deepEqual(parse("```\nabc"), [{ type: "code", text: "abc" }]);
  assert.deepEqual(parse(""), []);
});
