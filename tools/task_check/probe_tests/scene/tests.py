"""The scene family: the scene composition measures (the Lab's game grader 1.52.0, docs/scene-composition.md) on a
market square (Scripts/SceneMarket.cs) built in each layout, every measure read as the checker reads it
(tasks.measure, probes.reduce) and held to its line. The reference layout and the second, built otherwise with the
same composition, pass every line; each fake fails the line named for it.

    python tools/task_check/probe_tests/scene/tests.py   # writes plays/<play>.json"""

import json
from pathlib import Path

from task_check import probes, tasks

HERE = Path(__file__).resolve().parent
MADE = "Assets/ProbeTests/scene/Made/"
SETUP = ["ProbeTests.Scenery.SceneScenes.Build"]
SCENES = [MADE + "MarketLab.unity"]
EYE = [0, 1.7, 0]
# through the gate and down the road, as a player comes in: the tower must greet them there
GATE_VIEW = [{"t": 0.5, "teleport_to": {"tag": "Gate"}, "distance": 1.5, "offset": [0, 0, 0], "face": {"xyz": [0, 1.7, 0]}}]
# (name, measure, op, line): the checks of the worked example in docs/scene-composition.md, their lines set halfway
# between the reference's and the fakes' readings
LINES = [
    ("tower_framed", {"probe": "frame", "select": {"tag": "Watchtower"}, "field": "on_screen", "window": [1, 3],
                      "agg": "min"}, ">=", 0.9),
    ("tower_seen_from_gate", {"probe": "sight", "from": {"object": {"tag": "Gate"}, "offset": EYE},
                              "to": {"tag": "Watchtower"}, "field": "clear", "agg": "min"}, ">=", 0.4),
    ("tower_hidden_from_tavern", {"probe": "sight", "from": {"object": {"tag": "TavernHearth"}, "offset": EYE},
                                  "to": {"tag": "Watchtower"}, "field": "clear", "agg": "max"}, "<=", 0.2),
    ("stalls_off_the_road", {"probe": "clearance", "select": {"tag": "Stall"}, "to": {"tag": "Road"},
                             "field": "distance", "of": "min", "agg": "min"}, ">=", 0.75),
    ("props_never_sunk", {"probe": "overlap", "select": {"tag": "Prop"}, "depth": 0.05, "field": "pairs",
                          "agg": "max"}, "==", 0),
    ("lamps_evenly_spaced", {"probe": "spacing", "select": {"tag": "StreetLamp"}, "field": "nn_spread",
                             "at": [2]}, "<=", 0.15),
    ("square_lit", {"probe": "coverage", "box": [-12, -6, 12, 6], "height": 1.0, "grid": 6, "field": "share",
                    "above": 0.02, "at": [2]}, ">=", 0.6),
    ("tower_whole_in_frame", {"probe": "silhouette", "select": {"tag": "Watchtower"}, "field": "inside",
                              "window": [1, 3], "agg": "min"}, ">=", 0.95),
]
# the layout -> the lines it must fail
FAKES = {"out_of_shot": ["tower_framed"], "walled": ["tower_seen_from_gate"], "stall_on_road": ["stalls_off_the_road"],
         "crates_sunk": ["props_never_sunk"], "lamps_bunched": ["lamps_evenly_spaced"], "dark": ["square_lit"],
         "cut": ["tower_whole_in_frame"]}
LAYOUTS = ["reference", "second", *FAKES]


def spec():
    found = {}
    for _, m, _, _ in LINES:
        for q in probes.all_needs(tasks.measure(m)):
            qid = probes.query_id(q)
            entry = found.setdefault(qid, {"id": qid, **{k: v for k, v in q.items() if k != "fields"}})
            if "fields" in q:
                entry["fields"] = sorted(set(entry.get("fields", [])) | set(q["fields"]))
    return {"seconds": 4, "shots": 0, "every": 0.1, "scene": MADE + "MarketLab.unity", "inputs": GATE_VIEW,
            "queries": [found[k] for k in sorted(found)]}


def check(layout):
    def run(t, play):
        should_fail = FAKES.get(layout, [])
        named = sum(FAKES.values(), [])
        for name, m, op, line in LINES:
            value = probes.reduce(tasks.measure(m), play.probe)
            held = value is not None and {">=": value >= line, "<=": value <= line, "==": value == line}[op]
            if name in should_fail:
                t.ok(f"{layout}: {name} fails (read {value})", value is not None and not held, value)
            elif layout in ("reference", "second") or name not in named:
                t.ok(f"{layout}: {name} holds (read {value})", held, value)
            else:
                t.ok(f"{layout}: {name} read {value}", True)
    return run


# every play reads every line; the renders and the traces read the same twice, so each is played twice
PLAYS = {f"market_{layout}": {"check": check(layout), "args": ["-layout", layout]} for layout in LAYOUTS}


if __name__ == "__main__":
    for name in PLAYS:
        (HERE / "plays" / f"{name}.json").write_text(json.dumps(spec(), indent=1) + "\n", encoding="utf-8")
