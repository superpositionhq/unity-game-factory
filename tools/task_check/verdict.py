"""The task check's rules: a probe's threshold and whether a value passes it, and whether a task is VALID.

Thresholds (a probe's `expect`):
- a literal (`value`): as written;
- calibrated (`calibrate: f`): s + f * (r - s) from the start's value s and the reference's r, both measured by this
  check. A start that measured nothing anchors on the reference alone: r moved MARGIN of |r| toward the start's side
  (below r for > and >=, above it for < and <=). A reference that measured nothing, a start and reference that
  measure the same, or a reference of 0 for a start that measured nothing (a share of nothing is no margin) leave no
  threshold: the probe fails as uncalibrated;
- relative to the start (`start_times: f`, `start_plus: d`): s * f or s + d; a start that measured nothing leaves no
  threshold.

A task is VALID when
- the start builds, unless the task says it doesn't (a build check's `fails_at_start`: making it build is the task):
  then the start must not build, and that is the start failing the task (it is never played);
- with a reference: the reference passes every required check the checker runs (build, boot, log_absent,
  file_exists, package, every required probe), as the Lab's grader holds the task's own fix to every required check;
  its checks that aren't required are notes, never decisive, but for a task error (TASK_ERROR: the reference's own
  play of it can't be driven), which the Lab's grader refuses to grade the task over whether the check is required or
  not; the start fails every required probe outside still_works (or doesn't build by design);
- every probe has a threshold, a required one or not: one the checker can't calibrate (the start and the reference
  measure the same, the reference measured nothing) makes the Lab's grade of the task fail whole, so no task carries
  one;
- without a reference: the start fails every required probe outside still_works (or doesn't build by design), and
  every required probe has a threshold (one the start leaves uncalibrated, no solution could pass);
- either way, every required probe of the task's `still_works` milestone already passes at the start: what still works
  must hold there, or the probe is broken and would fail every correct solution. A still-works probe the start has no
  samples for (its play crashed or ended early: the task's own bug) is no sign of a broken probe; one that finds
  nothing to measure in a start that ran is;
- a required check of weight 0 outside still_works that the start passes is a guard, not refused (it rewards
  nothing; a task may hold more guards than still_works' 32);
- no required probe's threshold is relative to the start (calibrate, start_times, start_plus) while its start and
  reference measures differ by at most FRAGILE of the larger: a correct build lands on either side of such a line by
  noise (fragile_lines). A line part of the way from the start to the reference is otherwise fair with no number in
  the instruction;
- a no-op scores zero (owner, 2026-11-04): no check the start passes carries weight. The cloud's score is the weighted
  share of checks passed, so build, boot and still-works checks and anything else true of the start take `"weight": 0`.
A required `package` check fails on every side (the Lab's grader has no package step for a Unity game, so it fails
closed there), so a task with one is never VALID. A retired check (an `actions_judge` check, a `trace` probe) makes a
task INVALID, required or not: the Lab's grader has no `trace` play, so a task with a trace probe gets reward 0 on every
run, and no `actions_judge` kind, so that check fails every run. Judges (judge, code_judge) never take part here. A
`seen` probe takes part as a probe, on the values
the task's writer read from its crops (seen.py); until they are read it measures nothing.

A row whose check the checker itself couldn't run (`the checker failed (...)`) is no verdict on the task: `failures`
names them, and the task check is then an ERROR, never VALID or INVALID."""

import math

import task_rubric  # tools/task_rubric.py (the checker runs with tools/ on its path)

from . import probes, tasks

JUDGES = ("judge", "code_judge")
TASK_ERROR = "task error"  # a check's detail starts so when no version of the game can pass it (check.Grade.task_error)
RETIRED = "retired"  # a retired check's detail starts so (check.Grade.check): it fails here as the Lab's grader fails it
MARGIN = 0.25  # a calibrated threshold whose start measured nothing: the reference's value, this share toward the start
FRAGILE = 0.001  # a start-relative line whose start and reference differ by at most this share of the larger is noise
FRAGILE_LINE = "fragile line"  # a reason: such a probe (fragile_lines)
FAILED = "the checker failed"  # a row's detail when the checker couldn't run its check (check.Grade.run)
UNCALIBRATED = "uncalibrated"  # a probe row's detail when it has no threshold (check.Grade.probe_check)


class Uncalibrated(Exception):
    """A probe whose threshold can't be made (a start and reference measuring the same; a side that must be measured
    measuring nothing; a reference of 0 to anchor on): the task can't be graded by it. `start`, `fix`: what each side
    measured."""

    def __init__(self, message, start=None, fix=None):
        super().__init__(message)
        self.start, self.fix = start, fix


def threshold(expect, start=None, fix=None):
    """A probe's threshold from its expect: the literal, s + f * (r - s), s * f or s + d."""
    if "value" in expect:
        return float(expect["value"])
    if "calibrate" in expect:
        if start is None:
            return fix - MARGIN * abs(fix) if expect["op"] in (">", ">=") else fix + MARGIN * abs(fix)
        return start + expect["calibrate"] * (fix - start)
    if "start_times" in expect:
        return start * expect["start_times"]
    return start + expect["start_plus"]


def same(a, b):
    """Whether a start and a reference measure the same (within 1e-6 relative): nothing to calibrate between them."""
    return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9)


def passes(value, op, limit):
    equal = math.isclose(value, limit, rel_tol=1e-9, abs_tol=1e-9)
    if op in ("==", "!="):
        return equal if op == "==" else not equal
    # a value at its limit holds >= and <= whatever a float's last bit says (the Lab's game grader 1.50.5)
    return {">": value > limit, ">=": value >= limit or equal, "<": value < limit, "<=": value <= limit or equal}[op]


def make_threshold(check, start_value, fix_value):
    """(threshold, start value, fix value) of probe `check` from its sides' measures (each `(value, why)` or a callable
    giving it, called only when the threshold needs that side). Raises Uncalibrated."""
    expect, relative = check["expect"], tasks.relative(check)
    if relative is None:
        return float(expect["value"]), None, None
    start, why = start_value() if callable(start_value) else start_value
    if start is None and relative == "start":
        raise Uncalibrated(f"{check['name']}: the start measured nothing ({why}), and the threshold is relative to it",
                           start)
    fix = None
    if relative == "calibrate":
        fix, fix_why = fix_value() if callable(fix_value) else fix_value
        if fix is None:
            raise Uncalibrated(f"{check['name']}: the reference measured nothing ({fix_why})", start, fix)
        if start is not None and same(start, fix):
            raise Uncalibrated(f"{check['name']}: the start and the reference both measure {probes.fmt(start)}, so "
                               "there is no threshold between them", start, fix)
        if start is None and same(fix, 0.0):  # the anchor's MARGIN of nothing is no margin
            raise Uncalibrated(f"{check['name']}: the start measured nothing ({why}) and the reference measured 0, so "
                               "there is no threshold", start, fix)
    return threshold(expect, start, fix), start, fix


def describe(check, value, limit, start, fix, why=None):
    """A probe's detail: "<describe> | measured X, threshold OP Y (start S, fix R): why none"."""
    detail = f"{check['describe']} | measured {probes.fmt(value)}, threshold {check['expect']['op']} {probes.fmt(limit)}"
    if fix is not None:
        detail += f" (start {probes.fmt(start)}, fix {probes.fmt(fix)})"
    elif start is not None:
        detail += f" (start {probes.fmt(start)})"
    return detail + (f": {why}" if why else "")


def retired_detail(check):
    """A retired check's row detail: why the Lab's grader refuses it."""
    if check["kind"] == "probe":
        return f"{RETIRED}: a trace probe: the Lab's grader has no trace play, so every run of the task gets reward 0"
    return f"{RETIRED}: an {check['kind']} check: the Lab's grader has no such check kind, so it fails every run"


def gate_skipped(play, gate):
    """A row's detail when the gate rule skips it (check.Grade.gate_miss; the Lab's game grader 1.42.0)."""
    return f"skipped: task play {play}'s input did not land, failed at its gate check {gate}; no other check of the " \
           "play is graded"


def noop_score(task, start, judged=()):
    """(score, names): what doing nothing earns, as the Lab scores it: the weighted share of every check (judges
    too) of the checks the start passes, and the passed checks that carry weight. The start's rows give the
    deterministic checks (its probes, log_absent, file_exists and package; build and boot carry weight 0 by the
    validator); `judged` names the judges the writer's scores pass on the start (judges.noop_passes). A code_judge
    never passes a no-op (the Lab's code judge fails a run that changed no file)."""
    if task.get("progress_gate") and not task.get("rubric"):
        return 0.0, []  # this side is the unchanged start
    skipped = {c["name"] for c in start["checks"] if str(c["detail"]).startswith("skipped: task play ")}  # gate rule
    weights = {c["name"]: c["weight"] for _, c in tasks.checks(task) if c["name"] not in skipped}
    total = sum(weights.values())
    names = [c["name"] for c in start["checks"]
             if c["name"] in weights and c["passed"] and weights[c["name"]] > 0 and c["kind"] not in JUDGES
             and not str(c["detail"]).startswith("not asked")]
    names += [n for n in judged if weights.get(n, 0) > 0 and n not in names]
    return (round(sum(weights[n] for n in names) / total, 3) if total else 0.0), names


def failures(reference, start):
    """["<side> X: the checker failed (...)"] of the rows on either side whose check the checker itself couldn't run:
    the machine's or the checker's fault, never the task's, so the task check is an ERROR until it runs again."""
    return [f"{label} {c['name']}: {str(c['detail'])[:160]}" for label, grade in (("reference", reference),
                                                                                ("start", start))
            for c in (grade or {}).get("checks", []) if str(c["detail"]).startswith(FAILED)]



def fragile_lines(task, reference, skip=()):
    """A reason for each required probe whose threshold is relative to the start (calibrate, start_times, start_plus)
    and whose start and reference measures differ by at most FRAGILE of the larger: the line sits inside the engine's
    own noise, so a correct build can land on either side of it. A line part of the way from the start to the
    reference is fair, with no number in the instruction, whenever the two sides stand clearly apart."""
    measured = reference.get("probes") or {}
    why = []
    for _, c in tasks.checks(task):
        if c["kind"] != "probe" or not c.get("required", True) or c["name"] in skip or tasks.relative(c) is None:
            continue
        found = measured.get(c["name"]) or {}
        start, ref = found.get("start"), found.get("value")
        if not all(isinstance(v, int | float) and not isinstance(v, bool) for v in (start, ref)):
            continue
        if abs(ref - start) <= FRAGILE * max(abs(ref), abs(start), 1e-9):
            why.append(f"{FRAGILE_LINE} in {c['name']}: the start measures {probes.fmt(start)} and the reference "
                       f"{probes.fmt(ref)}, under {FRAGILE:.1%} apart, so the line between them is noise: measure "
                       "something the change moves clearly, or state the number in the instruction")
    return why


def verdict(task, reference, start):
    """(valid, why, notes) from the reference's and the start's check rows ({"checks": [{name, kind, passed,
    detail}]}). `reference` None: a start-only check."""
    why, notes = [], []
    if (task.get("rubric") or task.get("progress_gate")) and start is not None:
        shown = task_rubric.start_shows_no_progress(task.get("rubric") or [], start["checks"])
        passed = {c["name"] for c in start["checks"] if c["passed"]}
        if shown and passed.issuperset(shown) and not task.get("rubric"):
            why.append(f"progress gate: the start already passes {', '.join(shown)}; use an outcome check that the "
                       "start fails, or move regression checks to still_works")
        elif shown and passed.issuperset(shown):  # (Lab game grader 1.47.0)
            why.append(f"progress gate: the start passes {', '.join(shown)}, so an untouched start would score: move "
                       "each to still_works (required) or make it a penalty item's")
        elif shown is not None:
            why.append(f"progress gate: it compares {', '.join(shown) or 'no check'}, so every "
                       "delivery would score 0: give an outcome milestone a feature check the start fails")
    why.extend(f"{c['name']} is {retired_detail(c)}: remove it" for _, c in tasks.checks(task) if tasks.retired(c))
    required = tasks.gating(task)
    still = tasks.still_works(task)
    build = tasks.fails_at_start(task)
    broken = [c for c in start["checks"] if build is not None and c["name"] == build["name"]
              and not str(c["detail"]).startswith("not asked")]
    if any(c["passed"] for c in broken):
        why.append(f"start builds, though {build['name']} says it doesn't (fails_at_start)")
    for c in start["checks"]:
        detail = str(c["detail"])
        if c["name"] in still and not c["passed"] and not detail.startswith("not asked") \
                and "no samples in the window" not in detail:  # a crash the task fixes leaves nothing to measure
            why.append(f"start fails still-works {c['name']}: {detail[:160]}")
    named = set()  # the probes a reason already names
    asked = {c["name"]: c["required"] for _, c in tasks.checks(task)}  # every check's `required`, its default filled in
    if reference is not None:
        # the task's own fix passes every required check the checker runs, as the Lab's grader holds it to them all
        for c in reference["checks"]:
            if c["passed"] or str(c["detail"]).startswith(RETIRED):  # (a retired check is a reason above)
                continue
            if c["kind"] in ("build", "boot") or c.get("required", asked.get(c["name"], False)) \
                    or str(c["detail"]).startswith(TASK_ERROR):  # the Lab's grader grades no task with one
                why.append(f"reference fails {c['name']}: {str(c['detail'])[:160]}")
                named.add(c["name"])
            elif not str(c["detail"]).startswith(UNCALIBRATED):  # (one with no threshold is a reason, below)
                notes.append(f"reference fails {c['name']} ({c['kind']}): {str(c['detail'])[:160]}")
    # a probe with no threshold, required or not, is no start failing it: no solution could pass it, and the Lab's grade
    # of a task fails whole on one (with a reference, a required one's row says so above)
    for c in (reference or {"checks": []})["checks"] + start["checks"]:
        if c["kind"] == "probe" and c["name"] not in named and str(c["detail"]).startswith(UNCALIBRATED):
            why.append(f"{c['name']} has no threshold: {str(c['detail'])[:160]}")
            named.add(c["name"])
    if reference is not None:  # a start-relative line inside the engine's noise
        why.extend(fragile_lines(task, reference, skip=named))
    earned, names = noop_score(task, start)
    told = (required - still) | ({build["name"]} if build is not None else set())  # those have their own reasons below
    if earned and set(names) - told:
        why.append(f"a no-op scores {earned}, not 0: give {', '.join(n for n in names if n not in told)} "
                   "\"weight\": 0")
    if reference is None and broken:  # a start-only check's gate: the start doesn't build by design
        return not why, why, notes
    gates = [c for c in start["checks"] if c["name"] in required and c["name"] not in still] + broken
    if not gates:
        why.append("no required probe outside still_works to check the start with")
    elif all(c["passed"] for c in gates):
        why.append("start already passes every required probe")
    else:  # every outcome is one issue of the thread: one the start already has rewards no work
        # (unity-write-tasks section 5). A required check of weight 0 rewards nothing, so one the start passes is a
        # guard wherever it sits (a task with more guards than still_works holds): it gates, never pays, and is not
        # refused for passing at the start.
        weight = {c["name"]: c["weight"] for _, c in tasks.checks(task)}
        why.extend(f"start already passes required probe {c['name']}" for c in gates
                   if c["passed"] and c not in broken and weight.get(c["name"], 1) > 0)
    return not why, why, notes
