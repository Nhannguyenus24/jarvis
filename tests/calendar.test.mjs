// The calendar helper with EventKit replaced by a stand-in, so nothing touches a real calendar.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const source = readFileSync(new URL("../jarvis/calendar.js", import.meta.url), "utf8");

function helper(allowed) {
  const saved = [], asked = [];
  const store = {
    requestFullAccessToEventsWithCompletion: () => asked.push("events"),
    requestFullAccessToRemindersWithCompletion: () => asked.push("reminders"),
    saveEventSpanCommitError: (e) => saved.push(e.title),
    saveReminderCommitError: (r) => saved.push(r.title),
    predicateForEventsWithStartDateEndDateCalendars() {},
    eventsMatchingPredicate: () => ({ count: 0 }),
    predicateForIncompleteRemindersWithDueDateStartingEndingCalendars() {},
    // Called from another thread in reality, so the callback must not look at what it is given.
    fetchRemindersMatchingPredicateCompletion: (_, done) => {
      let ready = false;
      const result = new Proxy({}, { get(_, key) {
        assert.ok(ready, `the callback touched .${String(key)}`);
        return key === "isNil" ? () => false : 0;
      } });
      done(result);
      ready = true;
    },
  };
  const $ = Object.assign((value) => value ?? { isNil: () => true }, {
    EKEventStore: { authorizationStatusForEntityType: () => allowed, alloc: { init: store } },
    EKEvent: { eventWithEventStore: () => ({}) }, EKReminder: { reminderWithEventStore: () => ({}) },
    NSDate: { dateWithTimeIntervalSince1970: (s) => s, dateWithTimeIntervalSinceNow: (s) => s },
    NSRunLoop: { currentRunLoop: { runUntilDate() {} } },
  });
  const context = vm.createContext({ $, ObjC: { import() {}, unwrap: (x) => x } });
  vm.runInContext(source, context);
  return { ask: (q) => JSON.parse(JSON.stringify(context.answer(q))), saved, asked };
}

test("only known requests with a title can write", () => {
  const h = helper(3);
  for (const q of [{ op: "nonsense" }, { op: "nonsense", title: "x" }, { op: "toString", title: "x" }, {},
    { op: "add_reminder" }, { op: "add_reminder", title: "" }, { op: "add_event" }]) {
    assert.throws(() => h.ask(q), /unknown request/);
  }
  assert.deepEqual(h.saved, []);
  assert.deepEqual(h.ask({ op: "add_reminder", title: "Call mom" }), { saved: true });
  assert.deepEqual(h.ask({ op: "add_event", title: "Dentist", start: 1, end: 2 }), { saved: true });
  assert.deepEqual(h.saved, ["Call mom", "Dentist"]);
});

test("nothing is written without permission, and one question is asked at a time", () => {
  const h = helper(0);
  assert.deepEqual(h.ask({ op: "add_reminder", title: "x" }), { denied: true });
  assert.deepEqual(h.ask({ op: "agenda", from: 0, to: 1 }), { denied: true });
  assert.deepEqual(h.saved, []);
  assert.deepEqual(h.asked, ["reminders", "events"]);
});

test("reading does not touch system objects inside a callback", () => {
  assert.deepEqual(helper(3).ask({ op: "agenda", from: 0, to: 1 }), { events: [], reminders: [] });
});
