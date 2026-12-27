// Runs inside the "Jarvis Calendar" helper application; see agenda.py. Reads request.json in
// the folder it is given and writes response.json there.
ObjC.import("EventKit");
ObjC.import("Foundation");
const EVENTS = 0, REMINDERS = 1, ALLOWED = 3;

const status = (type) => Number($.EKEventStore.authorizationStatusForEntityType(type));
const when = (seconds) => $.NSDate.dateWithTimeIntervalSince1970(seconds);
const text = (value) => (value.isNil() ? "" : ObjC.unwrap(value));

// macOS calls these back on another thread, where touching any system object crashes the
// application. So a callback may only do plain JavaScript; the main thread does the rest.
const nothing = () => {};

function until(done, seconds) {
  for (let i = 0; i < seconds * 10 && !done(); i++) {
    $.NSRunLoop.currentRunLoop.runUntilDate($.NSDate.dateWithTimeIntervalSinceNow(0.1));
  }
}

// Asks once, when macOS has no answer yet, and waits for the user.
function allowed(store, type) {
  if (status(type) === 0) {
    if (type === EVENTS) store.requestFullAccessToEventsWithCompletion(nothing);
    else store.requestFullAccessToRemindersWithCompletion(nothing);
    until(() => status(type) !== 0, 40);
  }
  return status(type) === ALLOWED;
}

function events(store, from, to) {
  const found = store.eventsMatchingPredicate(store.predicateForEventsWithStartDateEndDateCalendars(when(from), when(to), $()));
  const list = [];
  for (let i = 0; i < Number(found.count) && i < 100; i++) {
    const e = found.objectAtIndex(i);
    list.push({
      title: text(e.title), location: text(e.location), all_day: Boolean(e.isAllDay),
      start: Number(e.startDate.timeIntervalSince1970), end: Number(e.endDate.timeIntervalSince1970),
    });
  }
  return list;
}

function reminders(store, to) {
  let found = null;
  const due = store.predicateForIncompleteRemindersWithDueDateStartingEndingCalendars($(), when(to), $());
  store.fetchRemindersMatchingPredicateCompletion(due, (result) => { found = result; });
  until(() => found !== null, 10);
  if (found === null) throw new Error("Reminders did not answer");
  const list = [];
  for (let i = 0; !found.isNil() && i < Number(found.count) && i < 100; i++) {
    const r = found.objectAtIndex(i), parts = r.dueDateComponents;
    if (parts.isNil()) continue;
    const date = $.NSCalendar.currentCalendar.dateFromComponents(parts);
    const hour = Number(parts.hour); // a huge number when the reminder has no time
    list.push({ title: text(r.title), due: Number(date.timeIntervalSince1970), timed: hour >= 0 && hour < 24 });
  }
  return list;
}

function saved(ok, error) {
  if (!ok) throw new Error(error.isNil() ? "it could not be saved" : ObjC.unwrap(error.localizedDescription));
}

function addEvent(store, q) {
  const e = $.EKEvent.eventWithEventStore(store), error = $();
  e.title = $(q.title);
  e.startDate = when(q.start);
  e.endDate = when(q.end);
  e.calendar = store.defaultCalendarForNewEvents;
  saved(store.saveEventSpanCommitError(e, 0, true, error), error);
}

function addReminder(store, q) {
  const r = $.EKReminder.reminderWithEventStore(store), error = $();
  r.title = $(q.title);
  r.calendar = store.defaultCalendarForNewReminders;
  if (q.due) {
    const units = 4 | 8 | 16 | 32 | 64; // year, month, day, hour, minute
    r.dueDateComponents = $.NSCalendar.currentCalendar.componentsFromDate(units, when(q.due));
    r.addAlarm($.EKAlarm.alarmWithAbsoluteDate(when(q.due)));
  }
  saved(store.saveReminderCommitError(r, true, error), error);
}

function answer(q) {
  const store = $.EKEventStore.alloc.init;
  if (q.op === "agenda") {
    const out = {};
    if (allowed(store, EVENTS)) out.events = events(store, q.from, q.to);
    if (status(EVENTS) === 0) return { denied: true }; // no answer yet: do not stack a second question
    if (allowed(store, REMINDERS)) out.reminders = reminders(store, q.to);
    return out;
  }
  const known = { add_event: [EVENTS, addEvent], add_reminder: [REMINDERS, addReminder] };
  if (!Object.hasOwn(known, q.op) || typeof q.title !== "string" || !q.title) throw new Error("unknown request");
  const [type, add] = known[q.op];
  if (!allowed(store, type)) return { denied: true };
  add(store, q);
  return { saved: true };
}

function run() {
  const args = ObjC.deepUnwrap($.NSProcessInfo.processInfo.arguments), folder = args[args.length - 1];
  const request = $.NSString.stringWithContentsOfFileEncodingError(`${folder}/request.json`, 4, null);
  if (request.isNil()) return; // opened by hand
  let out;
  try {
    out = answer(JSON.parse(ObjC.unwrap(request)));
  } catch (e) {
    out = { error: String(e.message || e) };
  }
  $(JSON.stringify(out)).writeToFileAtomicallyEncodingError(`${folder}/response.json`, true, 4, null);
}
