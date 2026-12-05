"""Tasks as the checker reads them: GameTask JSON (docs/schemas/game-task.schema.json) from a game repo's orphan `tasks`
branch (`tasks`, else `origin/tasks`: Tasks/<name>.json), checked against the schema and the rules the schema can't
say (tools/validate-game.py), and their checks with the schema's defaults filled in, so the rest of the checker reads
plain dicts: every check has `required`, `weight` and `needs`; a probe's measure has every optional field (None when
unset, `of` "count"); points, selections and task plays have their defaults (an object point's `offset`, a teleport's
`yaw`). Units are metres, Y is up."""

import hashlib
import importlib.util
import json
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
REFS = ("tasks", "origin/tasks")  # where a game's tasks live (validate-game.py TASKS_REFS)
STILL_WORKS = "still_works"  # the milestone of what a task must leave working (unity-write-tasks section 5)
SCENE = ("frame", "sight", "clearance", "overlap", "spacing", "coverage", "silhouette")  # scene composition (checker)
RUNTIME = ("player", "camera", "objects", "widgets", "components", "pieces", "screen", "frames", "light", "grading", "spawns",
           "log", "audio", "ground", "ui", "drawn", "render", "world", "track", "agree", "contact",
           *SCENE)
SAMPLED = ("player", "camera", "objects", "widgets", "components", "pieces", "screen", "frames", "light", "grading", "spawns",
           "audio", "ground", "ui", "drawn", "render", "world", *SCENE)
AUDIO_STARTED = ("started", "started_audible")  # counted per sample's interval, summed by default (as spawns)
AUDIO_NAMED = ("sounds", "repeats")  # read from the names of the sounds that started (probes._heard_names)
WHOLE_SCREEN = [0.0, 0.0, 1.0, 1.0]
ANGLES = ("yaw", "pitch", "roll", "world_yaw", "world_pitch")  # world_yaw, world_pitch: components fields
ANGLE_PREFIXES = ("rel_yaw:", "world_yaw:", "world_pitch:", "world_roll:")
ZERO = [0.0, 0.0, 0.0]
_validator = None


def validator():
    """tools/validate-game.py as a module (its JSON Schema subset and the task rules beyond the schema)."""
    global _validator
    if _validator is None:
        spec = importlib.util.spec_from_file_location("validate_game", os.path.join(TOOLS, "validate-game.py"))
        _validator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_validator)
    return _validator


def problems(task):
    """What makes `task` (a dict) unreadable for the checker: schema errors and the rules beyond the schema."""
    v = validator()
    found = list(v.check_schema(task, v.SCHEMAS["game-task"]))
    if not found:
        found += v.task_semantic_errors(task)
    return found


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True)


def tasks_ref(repo):
    """The repo's tasks branch (`tasks`, else `origin/tasks`), or None."""
    return next((r for r in REFS if git(repo, "rev-parse", "--verify", "-q", r + "^{commit}").returncode == 0), None)


def read_tasks(repo):
    """(ref, {name: (task dict or None, raw bytes, why unreadable or None)}) of every Tasks/<name>.json on the tasks
    branch."""
    ref = tasks_ref(repo)
    if ref is None:
        return None, {}
    listing = git(repo, "-c", "core.quotepath=off", "ls-tree", "--name-only", ref + ":Tasks").stdout
    out = {}
    for name in listing.decode("utf-8", "replace").splitlines():
        if not name.endswith(".json"):
            continue
        stem = name[:-len(".json")]
        shown = git(repo, "show", f"{ref}:Tasks/{name}")
        if shown.returncode != 0:
            out[stem] = (None, b"", f"cannot read Tasks/{name} on {ref}")
            continue
        try:
            data = json.loads(shown.stdout.decode("utf-8-sig"))
        except ValueError as e:
            out[stem] = (None, shown.stdout, f"Tasks/{name} is not JSON ({e})")
            continue
        out[stem] = (data, shown.stdout, None)
    return ref, out


def digest(raw):
    """The task file's sha256 (a result names the version of the task it checked)."""
    return hashlib.sha256(raw).hexdigest()


# -- defaults -----------------------------------------------------------------------------------------------------------


def _floats(values):
    return [float(v) for v in values]


def point(p):
    """A point with its defaults: {"xyz"}, {"player", "offset"}, {"camera", "forward"}, {"object", "offset"}."""
    if "xyz" in p:
        return {"xyz": _floats(p["xyz"])}
    if "player" in p:
        return {"player": True, "offset": _floats(p.get("offset", ZERO))}
    if "camera" in p:
        return {"camera": True, "forward": float(p.get("forward", 0.0))}
    return {"object": select(p["object"]), "offset": _floats(p.get("offset", ZERO))}


def near(n):
    """A `near` with its point filled in, its radius and its height band (`y_min`, `y_max` as numbers, `y_relative`)
    only where set, as written."""
    out = {"point": point(n["point"]), "radius": float(n["radius"])}
    for k in ("y_min", "y_max"):
        if n.get(k) is not None:
            out[k] = float(n[k])
    if n.get("y_relative") is not None:
        out["y_relative"] = n["y_relative"]
    return out


def line(n):
    """A drawn measure's `line`: its two points filled in and its radius."""
    return {"from": point(n["from"]), "to": point(n["to"]), "radius": float(n["radius"])}


def select(s):
    """An object, widget or component selection as written, without unset keys, its `near`, `owner` and `has` filled
    in."""
    out = {}
    for k, v in s.items():
        if v is None:
            continue
        if k == "near":
            out[k] = near(v)
        elif k in ("owner", "has"):
            out[k] = select(v)
        else:
            out[k] = v
    return out


def measure(m):
    """A probe's measure with every optional field: window, at, agg, to_angle, to_axis (None when unset), `of`
    ("count") for selections, `field` ("count") for the log, `to` and `point` with their defaults, a pieces measure's
    `select` ({} when unset), a screen measure's `rect` (the whole frame when unset), an audio measure's `select` ({}
    when unset), a ground measure's `xz`, `box`, `select` (None when unset) and `grid` (8), and a ui measure's `select`
    ({} when unset), `of` ("count") and `match` (None), a drawn measure's `near` and `line` (None when unset), and a
    seen measure's `rect`, `match` and `agg` (None when unset). A sampled measure's `since` is kept only where set, as
    an event (event)."""
    out = dict(m)
    kind = out["probe"]
    if kind in SAMPLED:
        for k in ("window", "at", "agg", "to_angle", "to_axis"):
            out.setdefault(k, None)
        if out.get("since") is not None:
            out["since"] = event(out["since"])
        if kind in ("objects", "widgets", "components"):
            out.setdefault("of", "count")
            out.setdefault("match", None)
            out["select"] = select(out["select"])
        if kind == "player":
            out["to"] = point(out["to"]) if out.get("to") is not None else None
        if kind == "light":
            out["point"] = point(out["point"])
        if kind == "pieces":
            out["select"] = select(out.get("select") or {})
        if kind == "screen":
            out["rect"] = _floats(out.get("rect") or WHOLE_SCREEN)
        if kind == "audio":
            out["select"] = select(out.get("select") or {})
        if kind == "ui":
            out.setdefault("of", "count")
            out.setdefault("match", None)
            out["select"] = select(out.get("select") or {})
        if kind == "ground":
            out["xz"] = _floats(out["xz"]) if out.get("xz") is not None else None
            out["box"] = _floats(out["box"]) if out.get("box") is not None else None
            out["grid"] = int(out.get("grid", 8))
            out["select"] = select(out["select"]) if out.get("select") is not None else None
        if kind == "drawn":
            out["near"] = near(out["near"]) if out.get("near") is not None else None
            out["line"] = line(out["line"]) if out.get("line") is not None else None
        if kind in SCENE:  # (the grader) scene composition
            for k in ("select", "to"):
                if out.get(k) is not None:
                    out[k] = select(out[k])
            if out.get("from") is not None:
                out["from"] = point(out["from"])
            if kind == "clearance":
                out.setdefault("of", "min")
            if kind == "overlap":
                out["depth"] = float(out.get("depth", 0.02))
            if kind == "coverage":
                out["box"] = _floats(out["box"])
                out["height"] = float(out["height"])
                out["grid"] = int(out.get("grid", 6))
                out["above"] = float(out["above"]) if out.get("above") is not None else None
            if kind == "spacing":
                out["box"] = _floats(out["box"]) if out.get("box") is not None else None
                out["plane"] = ({"axis": out["plane"]["axis"], "at": float(out["plane"]["at"])}
                                if out.get("plane") is not None else None)
    elif kind == "asset":
        for k in ("asset", "scene", "prefab", "select", "match", "to_angle", "to_axis"):
            out.setdefault(k, None)
        out.setdefault("of", "count")
        if out["select"] is not None:
            out["select"] = select(out["select"])
    elif kind == "log":
        out.setdefault("field", "count")
    elif kind == "seen":  # read from a named shot (seen.py), not by the probe
        for k in ("rect", "match", "agg"):
            out.setdefault(k, None)
    elif kind == "track":  # (the grader) its objects followed every frame
        out["select"] = select(out["select"])
        out.setdefault("of", "max")
        out.setdefault("window", None)
        out.setdefault("settle", 1.0)
        out.setdefault("noise", 0.002)
    elif kind == "contact":  # (the grader) its a bodies read against b every tick
        out["a"] = select(out["a"])
        out["b"] = {"static": True} if out["b"].get("static") else select(out["b"])
        out.setdefault("of", None)
        out.setdefault("window", None)
        out["since"] = event(out["since"]) if out.get("since") is not None else None
    elif kind == "agree":  # (1.52.0) two sampled measures read together
        out["a"], out["b"] = measure(out["a"]), measure(out["b"])
        out.setdefault("lag", 0)
        out.setdefault("window", None)
    return out


def event(e):
    """A measure's `since` or a shot's `when`: its measure with its defaults (measure), its `expect` ({op, value}, the
    value a number) and `within` (None when unset)."""
    return {"measure": measure(e["measure"]), "expect": {"op": e["expect"]["op"], "value": float(e["expect"]["value"])},
            "within": float(e["within"]) if e.get("within") is not None else None}


def spot(value):
    """A touch's place as the probe reads it: a point of the screen [fx, fy], or {"widget": name}."""
    return {"widget": value["widget"]} if isinstance(value, dict) else _floats(value)


def inputs(rows):
    """A task play's inputs as the probe reads them: keys (Input System control paths), axes, clicks (`optional` and
    `disabled` only when set), cursor moves, teleports (`yaw` 0 when unset: a teleport always turns the player),
    teleports next to an object (`distance` 2 m and `offset` 0 when unset, `face` only when set), either with `hold`
    only when set, waits in real time, named shots (`when`, an event, only when set), scene loads and view turns; and touches (`tap`, `drag`:
    docs/task-probes.md, section 1.3; `finger` 0 unless said, `hold` and `over` only when set); and the stages of a
    contact (`pin`, `damage`, `set`: section 1.4; a pin's `front`, `at` and `offset`, a damage's `from` and a set's
    `all` only when set)."""
    out = []
    for r in rows or []:
        row = {"t": float(r["t"])}
        if "teleport_to" in r:
            row.update(teleport_to=select(r["teleport_to"]), distance=float(r.get("distance", 2.0)),
                       offset=_floats(r.get("offset", ZERO)))
            if r.get("face") is not None:
                row["face"] = point(r["face"])
        elif "teleport" in r:
            row.update(teleport=_floats(r["teleport"]), yaw=float(r.get("yaw", 0.0)))
        elif "wait" in r:
            row.update(wait=float(r["wait"]))
        elif "shot" in r:
            row.update(shot=r["shot"])
            if r.get("when") is not None:
                row["when"] = event(r["when"])
        elif "scene" in r:
            row.update(scene=r["scene"])
        elif "view" in r:
            row.update(view=_floats(r["view"]))
        elif "pin" in r:
            row.update(pin=select(r["pin"]), hold=float(r["hold"]))
            if r.get("front") is not None:
                row["front"] = float(r["front"])
            if r.get("at") is not None:
                row["at"] = point(r["at"])
            if r.get("offset") is not None:
                row["offset"] = _floats(r["offset"])
        elif "damage" in r:
            row.update(damage=float(r["damage"]), to=select(r["to"]))
            if r.get("from") is not None:
                row["from"] = select(r["from"])
        elif "set" in r:
            row.update(set=r["set"], on=select(r["on"]), value=r["value"])
            if r.get("all"):
                row["all"] = True
        elif "tap" in r:
            row.update(tap=spot(r["tap"]), finger=int(r.get("finger") or 0))
            if r.get("hold") is not None:
                row["hold"] = float(r["hold"])
            row.update({k: True for k in ("optional", "disabled") if r.get(k)})  # (the grader)
        elif "drag" in r:
            row.update(drag=[spot(x) for x in r["drag"]], finger=int(r.get("finger") or 0))
            for k in ("over", "hold"):
                if r.get(k) is not None:
                    row[k] = float(r[k])
            row.update({k: True for k in ("optional", "disabled") if r.get(k)})
        elif "cursor" in r:
            row.update(cursor=_floats(r["cursor"]))
        elif "widget" in r:
            row.update(widget=r["widget"], click=True)
            if r.get("optional"):
                row["optional"] = True
            if r.get("disabled"):
                row["disabled"] = True
        elif "axis" in r:
            row.update(key=r["key"], axis=float(r["axis"]))
        else:
            row.update(key=r["key"], press=bool(r["press"]))
        if r.get("hold") is not None and ("teleport" in r or "teleport_to" in r):
            row["hold"] = float(r["hold"])
        out.append(row)
    return out


def waited(p):
    """The real seconds a play's waits add to it (0 for the checker's own plays)."""
    return sum(i["wait"] for i in p["inputs"] if "wait" in i) if isinstance(p, dict) else 0.0


def play(p):
    """A check's play: "look", "drive", "editor", "trace", or a task play with its defaults (inputs, every, after). Its own
    `scene` and `args` are kept only when the task play has the key: a key that is there takes the place of the
    task's play_scene / play_args (a `"scene": null` opens the project's first build scene), one that isn't leaves
    them (place)."""
    if isinstance(p, str):
        return p
    if p.get("rounds") is not None:  # its inputs as written ("$name" values): each round's are filled in (task_rounds)
        return {**play({**{k: v for k, v in p.items() if k != "rounds"}, "inputs": []}),
                "inputs": list(p.get("inputs") or []), "rounds": p["rounds"]}
    out = {"name": p["name"], "seconds": int(p["seconds"]), "inputs": inputs(p.get("inputs")),
           "every": float(p["every"]) if p.get("every") is not None else None, "after": list(p.get("after") or [])}
    if "scene" in p:
        out["scene"] = p["scene"]
    if "args" in p:
        out["args"] = list(p["args"] or [])
    for key in ("continues", "first_on_start", "saves", "ends"):  # its sessions (docs/task-probes.md 1.1), only when set
        if p.get(key) is not None:
            out[key] = p[key]
    return out


def task_plays(task):
    """{name: task play, with its defaults} of every task play the task's checks name (a probe's play, a judge's own
    plays), in the order first named."""
    found = {}
    for c in (c for m in task["milestones"] for c in m["checks"]):
        named = [c["play"]] if c.get("kind") == "probe" else (c.get("plays") or [] if c.get("kind") == "judge" else [])
        for p in named:
            if isinstance(p, dict):
                found.setdefault(p["name"], play(p))
    return found


def chain(task, name):
    """The task plays that run, in order, before the task play `name` starts on saved data they left: the plays its
    `after` names, each after its own (a play named twice runs once, where it is first needed)."""
    plays, out = task_plays(task), []

    def walk(n):
        for before in plays[n]["after"]:
            if before not in out:
                walk(before)
                out.append(before)
    walk(name)
    return out


def place(task, p):
    """(scene, args) a play opens: a task play's own `scene` / `args` where it has the key, else the task's play_scene
    (None: the project's first build scene) and play_args."""
    scene, args = task.get("play_scene"), list(task.get("play_args") or [])
    if isinstance(p, dict):
        scene = p["scene"] if "scene" in p else scene
        args = list(p["args"]) if "args" in p else args
    return scene, args


def player(task):
    """The task's `player` (an object select naming the player object for every play), filled in, or None (the probe
    finds the player itself)."""
    return select(task["player"]) if task.get("player") is not None else None


def check(c):
    """A check with `required` (True), `weight` (1) and `needs` ([]); a probe's play and measure with their
    defaults."""
    out = dict(c)
    out.setdefault("required", True)
    out.setdefault("weight", 1)
    out.setdefault("needs", [])
    if out.get("kind") == "build":
        out.setdefault("fails_at_start", False)
    if out.get("kind") == "boot":
        out.setdefault("seconds", 60)
    if out.get("kind") == "file_exists":
        out.setdefault("min_count", 1)
    if out.get("kind") == "probe":
        out["play"] = play(out["play"])
        out["measure"] = measure(out["measure"])
    return out


def checks(task):
    """Every check of `task`, in order, each with its milestone's name: [(group, check)]."""
    return [(m["name"], check(c)) for m in task["milestones"] for c in m["checks"]]


def play_name(c):
    return c["play"] if isinstance(c["play"], str) else c["play"]["name"]


def relative(c):
    """How a probe's threshold depends on the start: "calibrate", "start" (start_times / start_plus) or None."""
    expect = c["expect"]
    if "calibrate" in expect:
        return "calibrate"
    return "start" if "start_times" in expect or "start_plus" in expect else None


def is_angle(field, turn=None):
    """Whether a measure's field is an angle (degrees, normalised to (-180, 180]): yaw, pitch, roll, rel_yaw:,
    world_yaw:, world_pitch:, world_roll:, components' world_yaw and world_pitch, and a reflected property (prop:) a
    probe compares with to_angle / to_axis."""
    return field in ANGLES or field.startswith(ANGLE_PREFIXES) or \
        (turn is not None and field.startswith("prop:"))


def fails_at_start(task):
    """The task's build check that says its start doesn't build (making it build is the task), or None."""
    return next((c for _, c in checks(task) if c["kind"] == "build" and c["fails_at_start"]), None)


RETIRED_KINDS = ("actions_judge",)  # check kinds the grader no longer has (with them the `trace` probe)


def retired(check):
    """Whether `check` is retired: an `actions_judge` check or a `trace` probe. The grader's Unity grader has no `trace`
    play, so a task with a trace probe gets reward 0 on every run, and no `actions_judge` kind, so that check fails
    every run: the task check refuses both (verdict.RETIRED)."""
    return check.get("kind") in RETIRED_KINDS or (check.get("kind") == "probe" and isinstance(check.get("measure"), dict)
                                                  and check["measure"].get("probe") == "trace")


def gating(task):
    """The names of the task's required probes (a retired trace probe never gated)."""
    return {c["name"] for _, c in checks(task) if c["kind"] == "probe" and c["required"]
            and c["measure"]["probe"] != "trace"}


def still_works(task):
    """The names of the required probes of the task's still_works milestone."""
    required = gating(task)
    return {c["name"] for group, c in checks(task) if group == STILL_WORKS and c["name"] in required}
