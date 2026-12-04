"""A task play's sessions (docs/task-probes.md 1.1, "Sessions"): a play that `continues` another is played after a
first session of its own on a cleared save folder that quits, and reads what the game kept; one whose first session
didn't end cleanly fails; `first_on_start` carries the start's save state to the reference; `saves` stages the save
files at the play's launch; and a game whose start doesn't name the probe's old flag is never given it."""

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from helpers import side, task_with

from task_check import check, seeds, sessions, tasks, unity

PRESSES = [{"t": float(t), "key": "<Keyboard>/space", "press": True} for t in (1, 2, 3)] + \
    [{"t": t + 0.2, "key": "<Keyboard>/space", "press": False} for t in (1.0, 2.0, 3.0)]
FIRST = {"name": "first_day", "seconds": 6, "inputs": sorted(PRESSES, key=lambda i: i["t"])}


def log_probe(name, pattern, play):
    return {"kind": "probe", "name": name, "describe": f"{name}.", "measure": {"probe": "log", "pattern": pattern},
            "expect": {"op": ">=", "value": 1}, "play": play}


def kept_task(second=None, more=()):
    second = second or {"name": "second_day", "seconds": 5, "continues": "first_day"}
    return task_with(log_probe("first_scores", "^scored 3$", FIRST), log_probe("best_kept", "^best 3$", second), *more)


class Game:
    """A built copy whose game keeps a best score in its saved data (a dict): `saves` "close" (written when it quits)
    or "never"; `unreadable` "fresh" or "crash"; `quits` "time" or "crash"."""

    def __init__(self, saves="close", unreadable="fresh", quits="time"):
        self.saves, self.unreadable, self.quits = saves, unreadable, quits
        self.folder, self.locked, self.plays = {}, False, []
        self.label, self.files = "fake", {}

    def mobile(self):
        return None

    def build(self, timeout, scenes=()):
        return unity.Result(0, "built", 1.0)

    def read(self, relative):
        return None

    def play(self, seconds, shots, timeout, scene=None, inputs=None, queries=None, args=(), every=None, player=None,
             keep_saves=False, flag=True, session=False, take_saves=False, saves=None, stage=None):
        self.plays.append({"seconds": seconds, "keep_saves": keep_saves, "flag": flag, "session": session,
                           "take_saves": take_saves, "saves": saves, "stage": stage, "queries": queries})
        if saves is not None:
            self.folder = dict(saves)
        elif not keep_saves:
            self.folder = {}
        staged = None
        if stage == "unreadable":
            self.folder = {p: b"an unreadable save\n" * 4 for p in self.folder}
            staged = sorted(self.folder)
        elif stage == "unwritable":
            self.locked, staged = True, sorted(self.folder)
        lines, crashed = [], False
        if "best.json" in self.folder:
            try:
                lines.append(f"best {json.loads(self.folder['best.json'])['best']}")
            except ValueError:
                crashed = self.unreadable == "crash"
        score = 0 if crashed else sum(1 for i in inputs or [] if i.get("press") is True)
        if score:
            lines.append(f"scored {score}")
        crashed = crashed or ((session or take_saves) and self.quits == "crash")
        if not crashed and score and self.saves == "close" and not self.locked:
            self.folder["best.json"] = json.dumps({"best": score}).encode()
        self.locked = False
        log = "\n".join(lines) + "\n" + ("Crash!!!\n" if crashed else "")
        probe = None if crashed else {"format": "unity-probe/1", "ended": "time", "seconds": float(seconds),
                                      "inputs_missed": [], "screenshots": [], "measures": {}}
        files = {"probe.json": json.dumps(probe).encode()} if probe else {}
        return unity.Played(139 if crashed else 0, False, "", float(seconds), probe, log, files,
                            saved=sorted(self.folder) if session else None, staged=staged,
                            saves=dict(self.folder) if take_saves else None)


def grade(task, game, start_game=None, reference_game=None):
    start = side("start", start_game or Game(saves="never"), task)
    reference = side("reference", reference_game or game, task)
    tried = side("try", game, task)
    for s in (start, reference, tried):
        s.start_side = start
    found = check.Grade(task, "reference", start, reference, {}, side=tried).run()
    return {c["name"]: c for c in found["checks"]}, tried


class Sessions(unittest.TestCase):
    def test_a_game_that_saves_its_best_passes_and_one_that_keeps_it_in_memory_fails(self):
        rows, tried = grade(kept_task(), Game())
        self.assertTrue(rows["best_kept"]["passed"], rows["best_kept"])
        first, second = tried.project.plays[-2:]
        self.assertEqual((first["session"], first["keep_saves"], second["session"], second["keep_saves"]),
                         (True, False, False, True))
        self.assertIsNone(first["queries"], "a first session is played for what it saves alone")
        rows, _ = grade(kept_task(), Game(saves="never"), reference_game=Game())
        self.assertFalse(rows["best_kept"]["passed"])
        self.assertIn("its first session (play first_day) left no saved data (files or PlayerPrefs)",
                      rows["best_kept"]["detail"])

    def test_a_first_session_that_did_not_end_cleanly_fails_and_on_the_reference_is_the_tasks_error(self):
        rows, _ = grade(kept_task(), Game(quits="crash"), reference_game=Game())
        self.assertFalse(rows["best_kept"]["passed"])
        self.assertIn("first session (play first_day) did not end cleanly (the game crashed)", rows["best_kept"]["detail"])
        task = kept_task()
        start, reference = side("start", Game(saves="never"), task), side("reference", Game(quits="crash"), task)
        found = check.Grade(task, "reference", start, reference, {}).run()
        row = next(c for c in found["checks"] if c["name"] == "best_kept")
        self.assertTrue(row["detail"].startswith(check.TASK_ERROR), row)
        self.assertIn("carries nothing over to the next session", row["detail"])

    def test_an_unreadable_save_fails_a_game_that_crashes_on_it(self):
        broken = {"name": "broken_save", "seconds": 6, "continues": "first_day", "saves": "unreadable",
                  "inputs": FIRST["inputs"]}
        task = kept_task(more=[log_probe("survives", "^scored 3$", broken)])
        rows, tried = grade(task, Game(), reference_game=Game())
        self.assertTrue(rows["survives"]["passed"])
        self.assertEqual([p["stage"] for p in tried.project.plays if p["stage"]], ["unreadable"])
        rows, _ = grade(task, Game(unreadable="crash"), reference_game=Game())
        self.assertFalse(rows["survives"]["passed"])
        self.assertTrue(rows["best_kept"]["passed"])

    def test_first_on_start_carries_the_starts_save_to_the_reference(self):
        second = {"name": "second_day", "seconds": 5, "continues": "first_day", "first_on_start": True}
        rows, tried = grade(kept_task(second), Game(saves="never"), start_game=Game())
        self.assertTrue(rows["best_kept"]["passed"], rows["best_kept"])
        given = [p for p in tried.project.plays if p["saves"] is not None]
        self.assertEqual([set(p["saves"]) for p in given], [{"best.json"}])
        self.assertFalse(any(p["session"] for p in tried.project.plays))

    def test_a_game_whose_start_doesnt_name_the_old_flag_is_launched_without_it(self):
        task = kept_task()
        for flag in (True, False):
            game = Game()
            s = side("reference", game, task)
            s.flag = flag
            s.probe_play(tasks.task_plays(task)["second_day"])
            self.assertTrue(game.plays and all(p["flag"] is flag for p in game.plays))


class Rules(unittest.TestCase):
    def test_what_a_session_can_not_say_is_refused(self):
        cases = [({"continues": "second_day"}, "continues itself"),
                 ({"continues": "nobody"}, "which is no task play of the task"),
                 ({"continues": "first_day", "after": ["first_day"]}, "continues a session and runs after plays too"),
                 ({"first_on_start": True}, "so it continues a session")]
        for extra, said in cases:
            task = {"name": "probe-task", "title": "Probe", "instruction": "Keep it.",
                    "seed": {"game": "metro-runner", "commit": "a" * 40, "reference": "b" * 40, "kind": "bug_fix"},
                    "milestones": [{"name": "graded", "checks": [
                        log_probe("first_scores", "x", FIRST),
                        log_probe("best_kept", "x", {"name": "second_day", "seconds": 5, **extra})]}]}
            self.assertTrue(any(said in p for p in tasks.problems(task)), (extra, tasks.problems(task)))


class Fixtures(unittest.TestCase):
    def test_saved_data_is_put_staged_listed_and_taken(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "saves"
            sessions.put(tmp, {"best.json": b'{"best": 3}', "slots/one.cfg": b"x"}, root=folder)
            self.assertEqual(sessions.listed(tmp, root=folder), ["best.json", "slots/one.cfg"])
            self.assertEqual(sessions.stage(tmp, "unreadable", root=folder), ["best.json", "slots/one.cfg"])
            self.assertTrue((folder / "best.json").read_bytes().startswith(b"an unreadable save\n"))
            self.assertEqual(len((folder / "best.json").read_bytes()), 64)
            sessions.stage(tmp, "unwritable", root=folder)
            try:
                if os.name != "nt" and os.geteuid() != 0:
                    with self.assertRaises(PermissionError):
                        (folder / "new.json").write_text("x")
                    with self.assertRaises(PermissionError):
                        (folder / "best.json").write_text("x")
            finally:
                sessions.unlock(tmp, root=folder)
            (folder / "best.json").write_text("x")
            self.assertEqual(set(sessions.take(tmp, root=folder)), {"best.json", "slots/one.cfg"})
            self.assertFalse(os.stat(folder).st_mode & stat.S_IWUSR == 0)
            with self.assertRaises(ValueError):
                sessions.put(tmp, {"../out": b"x"}, root=folder)


if __name__ == "__main__":
    unittest.main()
