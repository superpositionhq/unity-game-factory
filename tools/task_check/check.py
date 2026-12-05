"""One task checked end to end (docs/task-check.md).

1. The task is read and validated (tasks.problems); its start (seed.commit) and reference (seed.reference) are
   materialized into a scratch folder outside the repo, each with the TaskProbe package (seeds.py).
2. The start is built first (a player build with the scenes the task plays). A start that doesn't build makes the task
   INVALID, unless a build check says it doesn't (`fails_at_start`): then not building is the start failing the task,
   and the start is never played. A build of either side that stops with no word about the game (unity.Project.build:
   twice with neither a compiler error nor a result saying it failed, or at its time limit) is the run's ERROR, never
   a verdict (Side.build).
3. With a reference, the reference is checked as a solution would be: its checks in the task's order (a check whose
   `needs` failed isn't run and fails), build, boot, log_absent, file_exists and every probe against its threshold. A
   calibrated or start-relative threshold measures the start (its plays, played once) and, calibrated, the reference.
4. The start is checked on its probes (and on a `fails_at_start` build check).
5. verdict.verdict decides VALID or INVALID from the two sides' check rows.

A run of several tasks shares one scratch copy per commit (Builds): a commit that is one task's start and another's
reference, or two tasks' start, is materialized and built once and kept until the last task that needs it is done.
The copy is the commit exactly as committed either way, so sharing it changes no result. A player holds only the
scenes its build was given, so a later task that plays a scene the shared build lacks has the copy built again with
every scene asked for so far (Built.build); a build that failed serves no task but the one it was made for.

The plays a probe names: "look", the idle play (20 s, no input, 6 screenshots); "drive", the scripted drive (22 s:
<Keyboard>/w 1-6 s, /d 6-8 s, /w 8-13 s with a jump (/space) at 9 s, /a 13-15 s, /w 15-21 s; 8 screenshots); a task
play (its own seconds, inputs, scene, args and sampling; 2 screenshots, or the most a judge check showing it asks);
"editor", one batchmode editor pass per side
over every asset measure. Each is played once per side, with the probe's queries for every probe it serves, on the
task's play_scene and play_args unless a task play names its own, with the task's `player` as the player. A boot
check plays boot_<seconds>s (2 screenshots, no queries). Every task's boot is a 60 s idle play and "look" is the first
20 s of the same idle game, so when no look probe reads the log, a side that boots (the reference; a start is never
booted) plays one 60 s idle play with look's queries for both (Side.idle): the boot check reads it whole, and look
reads its first 20 s only (first_seconds), one game launch instead of two. A `package` check fails on every side, as
the grader fails it closed (it has no package step for a Unity game). Trace probes never decide a task check,
and no model is asked a judge: a `judge` check's plays are played on both sides and the screenshots its judge would see
are saved under <name>/judge-shots/<check>/ (judges.py) for whoever runs the check to score blind (`judge_shots`); a
required judge then decides on those scores as the grader's model decides it (judges.decide), and until they are written
the task isn't VALID. A
`seen` probe (text the grader's visual model reads from a named shot) is read by the task's writer instead: its crops are
saved under <name>/seen-shots/<check>/ (seen.py), and once the writer has answered, their answer is the probe's
measure on each side; until then the probe measures nothing, and a task with a required one isn't VALID."""

import json
import math
import re
import secrets
import time
from pathlib import Path

import task_rounds  # tools/task_rounds.py (the checker runs with tools/ on its path)
import task_rubric  # tools/task_rubric.py (the checker runs with tools/ on its path)

from . import FORMAT, judges, probes, seeds, seen, sessions, source, tasks, unity, verdict

DRIVE = [{"t": 1.0, "key": "<Keyboard>/w", "press": True}, {"t": 6.0, "key": "<Keyboard>/w", "press": False},
         {"t": 6.0, "key": "<Keyboard>/d", "press": True}, {"t": 8.0, "key": "<Keyboard>/d", "press": False},
         {"t": 8.0, "key": "<Keyboard>/w", "press": True}, {"t": 9.0, "key": "<Keyboard>/space", "press": True},
         {"t": 9.3, "key": "<Keyboard>/space", "press": False}, {"t": 13.0, "key": "<Keyboard>/w", "press": False},
         {"t": 13.0, "key": "<Keyboard>/a", "press": True}, {"t": 15.0, "key": "<Keyboard>/a", "press": False},
         {"t": 15.0, "key": "<Keyboard>/w", "press": True}, {"t": 21.0, "key": "<Keyboard>/w", "press": False}]
PLAYS = {"look": (20, 6, None), "drive": (22, 8, DRIVE)}  # seconds, screenshots, inputs
# A mobile game's drive (docs/task-probes.md, section 1.1): the same route by touch, a left thumb pushing where a virtual
# stick usually is (down at its middle, over to a side, held there) and a right thumb's tap for the jump.
STICK = [0.15, 0.75]


def _push(t, to, held):
    return {"t": t, "drag": [STICK, to], "over": 0.2, "hold": held - 0.3, "finger": 0}


MOBILE_DRIVE = [_push(1.0, [0.15, 0.6], 5.0), _push(6.0, [0.25, 0.75], 2.0), _push(8.0, [0.15, 0.6], 5.0),
                {"t": 9.0, "tap": [0.85, 0.75], "finger": 1}, _push(13.0, [0.05, 0.75], 2.0),
                _push(15.0, [0.15, 0.6], 6.0)]


def own_play(play, project):
    """The checker's own play `play` ("look", "drive") on `project`: (seconds, screenshots, inputs); a mobile game's
    drive is by touch."""
    seconds, shots, inputs = PLAYS[play]
    mobile = getattr(project, "mobile", None)
    return seconds, shots, MOBILE_DRIVE if play == "drive" and mobile is not None and mobile() else inputs


JUDGES = ("judge", "code_judge")
NOT_JUDGED = "not asked: a judge decides on the writer's scores of its saved shots (judge-shots), never here"
MISSED = "the play's input did not land"  # landing's words for a miss that is the graded side's (gate_miss)
TASK_ERROR = verdict.TASK_ERROR  # a check's detail starts so when no version of the game can pass it (Grade.task_error)
NO_PACKAGE = "not packaged: the grader has no package step for a Unity game, so a package check fails every run"
SKIP = {"Library", "Temp", "Obj", "Logs", "Build", "Builds", "UserSettings", ".git", ".vs"}  # left out of file_exists
# s: a play of `seconds` samples on to seconds + OVERRUN and stops there (TaskProbe/Runtime/Core/Probe.cs, Late:
# `t >= seconds + 0.5`), so a look cut from a longer play keeps that half second too
OVERRUN = 0.5
# s: a play's own seconds and this much more is all the grader gives it, start-up included; a play slower than
# that times out there, so it times out here too (`--timeout` only ever shortens it)
PLAY_MARGIN = 300
# s: the most a build may run in the grader (its Grader's timeout, unity/grade.py); a slower build fails there, so
# it stops here too (`--build-timeout` only ever shortens it)
BUILD_LIMIT = 1800


def play_timeout(seconds, timeout):
    """A play's time limit (s, before its waits): its seconds and PLAY_MARGIN, as the grader allows, or
    `timeout` (`--timeout`) when that is shorter."""
    return min(int(timeout), int(seconds) + PLAY_MARGIN)


def fatal(log):
    return bool(re.search(unity.FATAL, log or ""))


def session_unclean(played):
    """Why a played task play's first session (a continuing play's: Played.session) didn't end cleanly, or None."""
    found = getattr(played, "session", None)
    if not found or found["clean"]:
        return None
    if found.get("ends") == "killed":
        return f"its first session (play {found['play']}) did not reach the scheduled kill ({found['text']})"
    return f"its first session (play {found['play']}) did not end cleanly ({found['text']}), so the game never quit " \
           "as a player's game does and nothing it should have saved can be trusted"


def session_empty(played):
    """Why a played task play's first session left nothing to load (no saved data after it, or none to carry from the
    start's), or why a play whose saved data was to be made unreadable found none; or None."""
    found = getattr(played, "session", None)
    if found and found["clean"] and found.get("carried") == []:
        return f"its first session (play {found['play']}) left no saved data (files or PlayerPrefs), so the game had " \
               "no older save to load"
    if found and found["clean"] and found.get("saved") == []:
        return f"its first session (play {found['play']}) left no saved data (files or PlayerPrefs), so the " \
               "relaunched game had nothing to load"
    if getattr(played, "stage", None) == "unreadable" and getattr(played, "staged", None) == []:
        return "the game held no saved data when the play began, so none was made unreadable"
    return None


def failed(build):
    """How a build failed, for a reason: "timed out", or its exit code and first cause (the build log is the
    evidence; a bare exit code sent every reader to it)."""
    if build.timed_out:
        return "timed out"
    cause = getattr(build, "cause", None)
    return f"exit {build.exit_code}" + (f": {cause}" if cause else "")


def first_seconds(probe, seconds):
    """`probe` (a play's probe.json) as a play of only its first `seconds` would have written it: rows and samples after
    that play's last one (at seconds + OVERRUN) dropped, its length cut to them."""
    if not isinstance(probe, dict):
        return probe
    end = seconds + OVERRUN
    cut = dict(probe)
    for name in ("track", "camera"):
        rows = probe.get(name)
        if isinstance(rows, list):
            cut[name] = [r for r in rows if not (isinstance(r, list) and r and isinstance(r[0], int | float)
                                                 and r[0] > end + 1e-6)]
    if isinstance(probe.get("measures"), dict):
        cut["measures"] = {q: [s for s in samples if not (isinstance(s, dict) and isinstance(s.get("t"), int | float)
                                                          and s["t"] > end + 1e-6)] if isinstance(samples, list)
                           else samples for q, samples in probe["measures"].items()}
    length = probe.get("seconds")
    if isinstance(length, int | float) and not isinstance(length, bool) and length >= end - 1e-6:
        cut["seconds"], cut["ended"] = float(end), "time"
    return cut


class Built:
    """A scratch project shared by every task of a run whose start or reference is its commit: built at most once per
    set of scenes, played as often as the tasks ask (each task's plays carry its own queries). A task that plays a
    scene the build lacks has it built again with every scene asked for so far (a player only holds the scenes its
    build was given), so the copy's build always serves every task before it too."""

    def __init__(self, project, log=print):
        self.project, self.log = project, log
        self._build = None
        self._scenes = set()  # the scenes the current build was given

    def has_built(self, scenes=()):
        """Whether a build that holds `scenes` is already made. One that failed serves only the scenes it was given:
        failing on a later task's scene, it says nothing of an earlier one's."""
        if self._build is None:
            return False
        return set(scenes) <= self._scenes if self._build.exit_code == 0 else set(scenes) == self._scenes

    def build(self, timeout, scenes=()):
        if not self.has_built(scenes):
            if self._build is not None:
                more = sorted(set(scenes) - self._scenes)
                self.log(f"  {self.project.label}: building again, " + (
                    f"for scene(s) the earlier build lacks: {', '.join(more)}" if more else
                    "without the scene(s) the earlier build failed with"))
                if self._build.exit_code != 0:
                    self._scenes = set()  # what failed is no task's but the one that asked for it
            self._scenes |= set(scenes)
            self._build = self.project.build(timeout, sorted(self._scenes))
        return self._build

    def __getattr__(self, name):
        return getattr(self.project, name)


class Builds:
    """The scratch copies of one run, one per commit under `scratch`, each a Built. `get` materializes and adds the
    TaskProbe package on first use; `release` deletes a copy no later task needs; `close` deletes them all."""

    def __init__(self, repo, scratch, direct=False, log=print):
        self.repo, self.scratch, self.direct, self.log = repo, Path(scratch), direct, log
        self.copies = {}  # sha -> (Built, info) or the seeds.WrongEngine its probe package refused
        self.opens = {}  # sha -> the version its copy's editor was chosen for (the higher of its task's two)

    def get(self, sha, needed=(), at_least=None):
        """(Built, info) for commit `sha`; raises seeds.WrongEngine for a project that isn't Unity 6000.3, RuntimeError
        when no installed Unity opens it, and seeds.PathTooLong for a scratch folder Unity can't build in. `at_least`:
        the other side's version of the same task, so both are opened by the same editor (unity.Machine.for_project);
        a copy made for another editor is made again. When the disk is below the machine's floor, copies other than
        `needed` (this task's commits) are deleted first."""
        own = seeds.engine_at(self.repo, sha)
        opens = unity.ugfroot.higher(own, at_least) if at_least else own
        if sha in self.copies and self.opens.get(sha) != opens:
            self.log(f"  {sha[:12]}: its copy was opened for Unity {self.opens.get(sha) or '?'}, this task's sides "
                     f"for Unity {opens or '?'}: making it again")
            self.release(sha)
        if sha in self.copies:
            self.log(f"  {sha[:12]}: reusing the copy already made in this run")
        else:
            folder = seeds.check_length(self.scratch / sha[:12])
            self._room(set(needed) | {sha})
            self.log(f"  {sha[:12]}: materializing into {folder}")
            made = seeds.materialize(self.repo, sha, folder)
            try:
                seeds.add_probe(folder)
                machine = unity.Machine.for_project(folder, self.direct, at_least=at_least)
            except (seeds.WrongEngine, RuntimeError) as exc:  # (a Unity that isn't installed) every task on it alike
                self.copies[sha] = exc
            else:  # read before any job: an upgrade open may rewrite the copy's ProjectVersion.txt
                opened = machine.opened(folder)
                self.log(f"  {sha[:12]}: {opened}")
                self.copies[sha] = (Built(unity.Project(folder, machine, sha[:12]), self.log),
                                    {"files": made["files"], "lfs_linked": made["linked"],
                                     "lfs_copied": made["copied"], "engine": str(machine.editor), "unity": opened,
                                     "slots": "unity-heavy" if machine.heavy else "direct"})
            self.opens[sha] = opens
        found = self.copies[sha]
        if isinstance(found, Exception):
            raise found
        return found

    def _room(self, needed):
        try:
            unity.ugfroot.check_free(str(self.scratch), "task check")
            return
        except SystemExit:
            for sha in [s for s in self.copies if s not in needed]:
                self.log(f"  {sha[:12]}: low on disk, deleting its copy (a later task rebuilds it)")
                self.release(sha)
        unity.ugfroot.check_free(str(self.scratch), "task check")

    def release(self, sha):
        if self.copies.pop(sha, None) is not None:
            self._remove(self.scratch / sha[:12])

    def close(self):
        self.copies.clear()
        self._remove(self.scratch)

    def _remove(self, folder):
        """`folder` deleted; one that can't be (a process outside the checker holds a file of it) is said, with the
        folder to delete, and the run goes on: raised, it ended the run or hid the result it was cleaning up after."""
        try:
            seeds.remove(folder)
        except (OSError, ValueError) as exc:
            self.log(f"  couldn't delete {folder} ({exc}): delete it by hand")


def task_scenes(task):
    """The scenes the task's plays open: its play_scene and every task play's own scene (a play's key, when it has
    one, takes the task's place)."""
    found = [task.get("play_scene")] + [tasks.place(task, p)[0] for p in probes.task_plays(task).values()]
    return sorted({s for s in found if s})


class Side:
    """One side of a check ("start" or "reference"): its scratch project, built once, each play played once.
    `evidence`: where each play's probe.json, screenshots and log are kept (None: not kept)."""

    def __init__(self, name, project, task, timeout, build_timeout, evidence=None, log=print):
        self.name, self.project, self.task = name, project, task
        # (repo, commit) of a side made from a commit, whose source checks read the commit itself; None for a task try's
        # workspace, read from what was kept of it before its probe went in (source.remembered)
        self.commit = None
        self.timeout, self.build_timeout = timeout, min(int(build_timeout), BUILD_LIMIT)
        self.evidence, self.log = evidence, log
        self.plan = probes.plan(task)
        self.scenes = task_scenes(task)
        self.player = tasks.player(task)
        self._build = None
        self.played = {}  # play name -> unity.Played
        self.rounds = {}  # a rounds play's name -> [(seed, values, the round's play)] (task_rounds), as played
        self.saves = []  # the plays whose saved data the copy holds now: the last that started clean, and those after it
        self.replays = {}  # play name -> what differed when it was played again for its saves (replay_note)
        self._editor = None
        self.crops = {}  # a seen check's name -> its crops on this side (seen.crops)
        # what the writer answered for seen checks (seen.kept), set by the task check; None: no answer is read here (a
        # task try), so seen checks are not asked
        self.answers = None
        # the probe's flag on the player's command line, as every play had it before: only for a game whose start's
        # own files name it (seeds.names_flag, set by the task check); every other play is handed its spec in the
        # environment alone (unity.SPEC_ENV)
        self.flag = True
        self.start_side = None  # the start's Side, for a play whose first sessions are the start's (first_on_start)
        self.start_saved = {}  # a task play's name -> (the save state its sessions left on this side, their session)


    def source_text(self):
        """{path: lines} of this side's text files as the game made them: its commit's (source.committed), or a task
        try's workspace as kept before its probe went in (source.remembered, Unrecorded when nothing was kept)."""
        if self.commit is not None:
            return source.committed(*self.commit)
        return source.remembered(self.project.folder)

    # -- the build ---------------------------------------------------------------------------------------------------

    def build(self):
        """The side's build. One with no word about the game (its `stopped`) raises unity.BuildStopped, each time it is
        asked, naming the log kept as evidence: no verdict rests on it."""
        if self._build is None:
            again = getattr(self.project, "has_built", lambda *a: False)(self.scenes)
            if not again:
                self.log(f"  {self.name}: building")
            self._build = self.project.build(self.build_timeout, self.scenes)
            waited = getattr(self._build, "waited", 0.0)
            done = "built" if self._build.exit_code == 0 else \
                "build STOPPED" if getattr(self._build, "stopped", None) else "build FAILED"
            self.log(f"  {self.name}: {done} ({self._build.seconds:.0f} s"
                     f"{', built earlier in this run' if again else ''}"
                     f"{f', {waited:.0f} s of it waiting for a machine slot' if waited >= 1 and not again else ''})")
            if self.evidence is not None and self._build.exit_code != 0:
                self._keep("build", {"build.log": self._build.output.encode("utf-8")})
        stopped = getattr(self._build, "stopped", None)
        if stopped:
            kept = Path(self.evidence) / self.name / "build" / "build.log" if self.evidence is not None else None
            raise unity.BuildStopped(f"{self.game()} didn't build: {stopped}" + (f"; its log: {kept}" if kept else "")
                                     + (f"; {self._build.cause}" if self._build.cause else ""))
        return self._build

    def built(self):
        return self.build().exit_code == 0

    def game(self):
        return {"start": "the game as the task started", "reference": "the reference game"}.get(
            self.name, f"the agent's game ({self.name})")

    def why_unbuilt(self):
        r = self.build()
        return f"{self.game()} didn't build ({failed(r)})"

    def missing_assets(self):
        """{scene: {"missing": [asset GUIDs], "names": how many it names}} of the scenes this task plays that name
        assets the commit lacks (a store pack committed only later, say), from the build's result; {} before a build.
        The checker never fills them in: a task is built exactly as committed."""
        report = getattr(self._build, "report", None) if self._build is not None else None
        found = (report or {}).get("missing") if isinstance(report, dict) else None
        out = {}
        for scene, gap in sorted(found.items()) if isinstance(found, dict) else ():
            # the result is written while the game's own editor code runs: take only what has the right shape
            guids = [g for g in gap.get("missing") or [] if isinstance(g, str)] \
                if isinstance(gap, dict) and isinstance(gap.get("missing"), list) else []
            if scene in self.scenes and guids:
                out[scene] = {"missing": guids, "names": gap.get("names")}
        return out

    # -- plays ---------------------------------------------------------------------------------------------------------

    def _keep(self, name, files):
        folder = Path(self.evidence) / self.name / name
        folder.mkdir(parents=True, exist_ok=True)
        for f, data in files.items():
            (folder / f).write_bytes(data)

    def _play(self, name, seconds, shots, inputs=None, play=None, queries=None, every=None, waits=0.0, again=False,
              keeps=None, **host):
        """A play, once per name, on the scene and args `play` (a task play, or None for the checker's own) opens;
        `waits`: the real seconds its waits add (a task play's), which its timeout gets on top. A task play that
        names `after` starts on the saved data of the plays before it; every other play starts clean (the probe
        clears the copy's saved data). `again`: played once more for the saved data it leaves; its checks keep reading
        its first play, its files are kept as <name>_again, and what differed from the first is noted (replay_note).
        `keeps`: whether it starts on the saved data there (None: when it names `after`); `host`: the play's session
        fields (unity.Project.play's session, take_saves, saves, stage)."""
        if name not in self.played or again:
            keeps = bool(play and play.get("after")) if keeps is None else keeps
            self.log(f"  {self.name}: playing {name} " + ("again " if again else "")
                     + f"({seconds} s" + (f", {waits:g} s waiting" if waits else "") + ")")
            scene, args = tasks.place(self.task, play)
            before, self.saves = self.saves, []  # a play that raises leaves no saves known
            ends = play.get("ends") if play else None
            found = self.project.play(seconds, shots, play_timeout(seconds, self.timeout) + math.ceil(waits),
                                      **({"ends": ends} if ends else {}),
                                      scene=scene, inputs=inputs, queries=queries, args=args, every=every,
                                      player=self.player, keep_saves=keeps, **({"flag": False} if not self.flag else {}),
                                      **host)
            if ends:
                found.ends = ends
            self.saves = before + [name] if keeps else [name]
            waited = getattr(found, "waited", 0.0)
            ended = found.probe.get("ended") if isinstance(found.probe, dict) else None
            self.log(f"  {self.name}: played {name} " + ("again " if again else "") + f"in {found.seconds:.0f} s"
                     + (f" ({waited:.0f} s of it waiting for a machine slot)" if waited >= 1 else "")
                     + (f": exit {found.exit_code}{', timed out' if found.timed_out else ''}, ended {ended}"
                        if again else ""))
            if self.evidence is not None:
                # the play's spec too: probe.json keys its measures by query id, and only the spec says which id is
                # which select (two components queries of one play, both empty, couldn't be told apart)
                spec = self.project.read(f"{unity.LOGS}/{unity.SPEC}")
                self._keep(name + ("_again" if again else ""),
                           {**found.files, "play.log": found.log.encode("utf-8"),
                            "output.txt": found.output.encode("utf-8"),
                            **({unity.SPEC: spec} if spec is not None else {})})
            if again:
                differs = replay_note(name, self.played[name], found)
                if differs:
                    self.replays[name] = differs
                return found
            self.played[name] = found
        return self.played[name]

    def judge_plays(self, check):
        """{play name: (probe dict or None, {file: bytes})} of every play judge check `check` is shown on this side:
        its own task plays (the probes' own when they name the same play, which is the same play), else the idle play
        and the drive, each played whole (never the boot cut to look's seconds, whose screenshots span the boot)."""
        out = {}
        for play, _, _ in judges.plays(check):
            if isinstance(play, str):
                seconds, shots, inputs = own_play(play, self.project)
                p = self._play(play, seconds, shots, inputs, queries=probes.query_file(self.plan.get(play, [])))
            else:
                p = self.probe_play(play)
            out[play if isinstance(play, str) else play["name"]] = (p.probe, p.files)
        return out

    def idle(self, seconds):
        """Whether the boot play of `seconds` also serves "look": look is the first part of the same idle game, so one
        play does when the boot is at least as long and no look probe reads the play's log (a log covers the whole
        play, so it can't be cut to look's seconds)."""
        return "look" in self.plan and seconds >= PLAYS["look"][0] and not any(
            tasks.play_name(c) == "look" and c["measure"]["probe"] == "log" for c in probes.probes(self.task))

    def boot(self, seconds):
        """The boot play of `seconds`: {ok, crashed, timed_out, log}."""
        if self.idle(seconds) and "look" not in self.played:
            p = self._play(f"boot_{seconds}s", seconds, PLAYS["look"][1],
                           queries=probes.query_file(self.plan["look"]))
        else:
            p = self._play(f"boot_{seconds}s", seconds, 2)
        crashed = fatal(p.log)
        return {"ok": p.probe is not None and p.probe.get("ended") == "time" and not crashed, "crashed": crashed,
                "timed_out": p.timed_out, "log": p.log}

    def probe_play(self, play):
        """The play a probe names ("look", "drive", a task play), played once with the queries of every probe it
        serves."""
        if isinstance(play, str):
            name = play
            queries = probes.query_file(self.plan.get(name, []), None)
            seconds, shots, inputs = own_play(play, self.project)
            booted = next((b for b in self.boots() if play == "look" and self.idle(b)
                           and f"boot_{b}s" in self.played), None)
            if booted is not None:
                p = self.played[f"boot_{booted}s"]
                return unity.Played(p.exit_code, p.timed_out, p.output, p.seconds, first_seconds(p.probe, seconds),
                                    p.log, p.files)
            return self._play(name, seconds, shots, inputs, queries=queries)
        return self._task_play(play)

    def _task_play(self, play):
        """A task play, after the plays its `after` names (docs/task-probes.md 1.1): each of them played on this copy
        first, in order, and ended, a failed one too, so the copy's saved data is what they left and nothing else's.
        When another play ran since (it cleared the saved data), they are played again for what they save, their
        results dropped."""
        name = f"play_{play['name']}"
        if name in self.played:
            return self.played[name]
        if play.get("seed") is not None:  # a round's play: it runs after none (task_rounds)
            return self._run(play)
        named = tasks.task_plays(self.task)
        before = tasks.chain(self.task, play["name"])
        if before and self.saves != [f"play_{n}" for n in before]:
            for n in before:  # from the first, which starts clean: each on what those before it left
                self._run(named[n], again=f"play_{n}" in self.played)
        if play.get("continues") or play.get("saves"):
            return self._session_play(play)
        return self._run(play)

    def _session_play(self, play):
        """Task play `play` after its first sessions when it `continues` one (docs/task-probes.md 1.1, "Sessions"):
        the saved data cleared, the earliest played on it, each later one launched on what the one before left, each
        quitting as a player's game quits; or on the start's saved data (`first_on_start`, on any side but the
        start); and its saved data staged (`saves`). Its Played carries `session` (the session it continues: unclean
        when any of them did not end cleanly, the earliest such named) and `stage`."""
        name, session, carried = f"play_{play['name']}", None, None
        if play.get("first_on_start") and play.get("continues") and self.start_side not in (None, self):
            saves, found = self.start_side.start_saves(play)
            session, carried = {**found, "play": f"{found['play']} on the start", "carried": sorted(saves)}, saves
        elif play.get("continues"):
            chain = sessions.session_chain(tasks.task_plays(self.task), play["name"])
            unclean = None
            for i, first in enumerate(chain):
                last = i == len(chain) - 1
                label = f"{name}-first" if last else f"{name}-first-{len(chain) - i}"
                ended = self._run(first, name=label, shots=1, queries=False, keeps=i > 0, session=i == 0,
                                  take_saves=bool(last and play.get("first_on_start")))
                clean = sessions.clean(ended) and not fatal(ended.log)
                said = {"play": first["name"], "clean": clean,
                        "text": "" if clean else "the game crashed" if fatal(ended.log) else sessions.ended_text(ended),
                        "saved": ended.saved,
                        **({"ends": first["ends"]} if first.get("ends") and not clean else {})}
                unclean = unclean or (None if clean else said)
                if last:
                    session = said if unclean is None else {**unclean, "saved": said["saved"]}
                    if play.get("first_on_start"):  # the start's own: the saved data its sessions left
                        self.start_saved[play["name"]] = (ended.saves or {}, session)
        found = self._run(play, keeps=bool(play.get("after") or play.get("continues")), saves=carried,
                          stage=play.get("saves"))
        found.session, found.stage = session, play.get("saves")
        return found

    def start_saves(self, play):
        """(the saved data task play `play`'s sessions left on this side, the start's, and their session), played here
        once."""
        if play["name"] not in self.start_saved:
            self._session_play(play)
        return self.start_saved[play["name"]]

    def replayed(self, play):
        """What to say in the detail of a check that reads task play `play`: the plays of its chain that, played again
        for their saves, didn't end as their first play did (the saves it read may not be those their checks saw)."""
        if not isinstance(play, dict):
            return ""
        notes = [self.replays[f"play_{n}"] for n in tasks.chain(self.task, play["name"]) if f"play_{n}" in self.replays]
        return "; note: " + "; ".join(notes) if notes else ""

    def _run(self, play, again=False, name=None, shots=None, queries=True, **host):
        """Task play `play` played (once per name: `name`, else play_<its name>); a first session's `shots` and
        `queries` (False: none) are its own, `host` _play's."""
        own = play["name"]
        planned = play.get("of", own)
        found = probes.query_file(self.plan.get(planned, []), play["every"]) if queries else None
        if shots is None:
            shots = judges.play_shots(self.task).get(planned, 2)  # as the grader plays it: a judge showing it asks more
        sent = ([task_rounds.seed_row(play["seed"])] if play.get("seed") is not None else []) + (play["inputs"] or [])
        return self._play(name or f"play_{own}", play["seconds"], shots, sent or None, play=play,
                          queries=found, every=play["every"], waits=tasks.waited(play), again=again, **host)

    def rounds_of(self, play):
        """[(seed, values, the round's play)] of rounds play `play`: the writer's seeds (task_rounds.WRITER_SEEDS),
        each round played once from a fresh launch with its seed sent first; one whose play missed an input or wrote
        no probe file drawn again with a derived seed, at most task_rounds.REDRAWS times (the last one kept)."""
        if play["name"] not in self.rounds:
            found = []
            for seed in task_rounds.SEEDS:
                for attempt in range(task_rounds.REDRAWS + 1):
                    drawn = seed if attempt == 0 else task_rounds.redraw(seed, attempt)
                    values = task_rounds.values(play["rounds"]["vary"], drawn)
                    one = {**tasks.play(task_rounds.round_play(play, drawn, values)), "seed": drawn,
                           "of": play["name"]}
                    p = self.probe_play(one) if self.built() else None
                    if p is None or (p.probe is not None and not probes.missed(p.probe, one)):
                        break
                found.append((drawn, values, one))
            self.rounds[play["name"]] = found
        return self.rounds[play["name"]]

    def round_values(self, check):
        """[(seed, value or None, why none)] of probe `check` on a rounds play, one per round."""
        return [(seed, *self.value({**check, "play": one})) for seed, _, one in self.rounds_of(check["play"])]

    def boots(self):
        """The boot plays this task's checks run (seconds): its boot checks, and 60 s for a log_absent check."""
        found = []
        for _, check in tasks.checks(self.task):
            seconds = check.get("seconds") if check["kind"] == "boot" else 60 if check["kind"] == "log_absent" else None
            if seconds is not None and seconds not in found:
                found.append(seconds)
        return found

    def editor(self):
        """(the editor pass's results {measure id: result} or None; why none): one pass over every asset measure."""
        if self._editor is None:
            if not self.built():
                self._editor = None, "the project didn't build, so the editor couldn't open it"
            else:
                self.log(f"  {self.name}: editor pass")
                nonce = secrets.token_hex(16)
                ran = self.project.editor_assets(probes.editor_request(probes.editor_items(self.task), nonce),
                                                 self.timeout)
                results = probes.editor_results(self.project.read(probes.EDITOR_FILE), nonce, ran.output)
                why = None if results is not None else \
                    f"the editor pass gave no result (exit {ran.exit_code}{', timed out' if ran.timed_out else ''})"
                if self.evidence is not None:
                    self._keep("editor", {"output.txt": ran.output.encode("utf-8")})
                self._editor = results, why
        return self._editor

    def seen_crops(self, check):
        """{shot: (crop or None, why none)} of seen check `check` on this side (seen.crops): its task play, played once
        (the probes' own), each named shot cropped as the grader crops it."""
        name = check["name"]
        if name not in self.crops:
            measure, play = check["measure"], check["play"]
            if not self.built():
                why = f"{self.why_unbuilt()}, so it wasn't played"
                self.crops[name] = {s: (None, why) for s in seen.shots(measure)}
            else:
                p = self.probe_play(play)
                ended = "wrote no probe file" if p.probe is None else f"ended at {probes.fmt(probes.ended(p.probe))} s"
                self.crops[name] = seen.crops(measure, p.files, lambda s: (
                    f"play {play['name']} took no shot named {s} (it {ended})"))
        return self.crops[name]

    def value(self, check):
        """(probe `check`'s number on this side, or None; why none)."""
        measure = check["measure"]
        if measure["probe"] == "asset":
            results, why = self.editor()
            if results is None:
                return None, why
            return probes.reduce_asset(measure, results.get(probes.editor_id(measure)))
        if measure["probe"] == "seen":
            found = self.seen_crops(check)
            missing = next((why for _, why in found.values() if why), None)
            if missing:
                return None, missing
            return seen.read(check, self.name, found, (self.answers or {}).get(check["name"]))
        if not self.built():
            return None, f"{self.why_unbuilt()}, so it wasn't played"
        if isinstance(check["play"], dict) and check["play"].get("rounds") is not None:  # its rounds' median
            found = self.round_values(check)
            value = task_rounds.median(v for _, v, _ in found)
            return value, None if value is not None else next((w for _, _, w in found if w), "no round measured")
        p = self.probe_play(check["play"])
        if getattr(p, "ends", None) == "killed" and (not sessions.killed_at_end(p) or fatal(p.log)):
            return None, "the play did not reach the scheduled kill"
        return probes.measured(measure, p.probe, p.log)



AS_SOLUTION = False  # task-check.py --as-solution: the reference graded as a solution's grade (GRADE_SHARE)
class Grade:
    """The checks of one side as a solution's grade would run them. `mode` "reference": every check but judges (a
    package check and a retired check fail closed), of the reference or of `side` (an agent's game, task-try.py);
    "start": its probes, its log_absent, file_exists and package checks (what a no-op scores on them) and a
    `fails_at_start` build check. Thresholds are shared between the grades (`thresholds`).

    A probe of a task play reads only a play that did what the task says: when an input of the play didn't land (the
    play's `inputs_missed`, probes.missed), the check fails, saying so, whatever it measured; when the reference's own
    play of it missed one too, it is the task's error (TASK_ERROR: its own fix can't be driven by its play), as in the
    grader's grader. A calibrated probe whose reference play missed an input is that task error too."""

    def __init__(self, task, mode, start, reference, thresholds, side=None):
        self.task, self.mode, self.start, self.reference = task, mode, start, reference
        self.side = side or (reference if mode == "reference" else start)  # `side`: an agent's game graded as a solution
        # a solution's grade (an agent's game, or the reference with --as-solution) passes a rounds check at the grader's
        # GRADE_SHARE; a task's reference is held to SHARE, as the grader's check of a task holds it
        self.solution = side is not None or AS_SOLUTION
        self.thresholds = thresholds
        self.measured = {}

    def threshold(self, check):
        if check["name"] not in self.thresholds:
            try:
                self.thresholds[check["name"]] = verdict.make_threshold(
                    check, lambda: self.start.value(check),
                    lambda: self.reference.value(check) if self.reference else (None, "the task has no reference"))
            except verdict.Uncalibrated as exc:
                self.thresholds[check["name"]] = exc
        found = self.thresholds[check["name"]]
        if isinstance(found, verdict.Uncalibrated):
            raise found
        return found

    def rounds_check(self, check, limit, start, fix):
        """A probe on a play with rounds (task_rounds): each of the writer's rounds against the line (a relative one
        made from the medians of the start's and the reference's rounds); the reference passes when at least
        task_rounds.SHARE of its rounds pass, the start passes when more than 1 - SHARE of its rounds do (it must fail
        SHARE of them), as the independent verification pass holds them on its own rounds."""
        if not self.side.built():
            return False, f"{self.side.why_unbuilt()}, so it wasn't played"
        op, rows = check["expect"]["op"], []
        for seed, value, why in self.side.round_values(check):
            rows.append({"seed": seed, "value": value, "passed": value is not None and verdict.passes(value, op, limit),
                         **({"why": why} if why else {})})
        passed = sum(1 for r in rows if r["passed"])
        self.measured[check["name"]] = {"value": task_rounds.median(r["value"] for r in rows), "threshold": limit,
                                        "start": start, "fix": fix, "rounds": rows}
        share = passed / len(rows)
        line = task_rounds.GRADE_SHARE if self.solution else task_rounds.SHARE
        ok = share > 1 - task_rounds.SHARE + 1e-9 if self.mode == "start" else share >= line - 1e-9
        detail = verdict.describe(check, self.measured[check["name"]]["value"], limit, start, fix)
        failed = next((r for r in rows if not r["passed"]), None)
        return ok, detail.replace(" | measured ", f" | {task_rounds.said(passed, len(rows))}, median ", 1) + (
            f"; seed {failed['seed']} measured {probes.fmt(failed['value'])}" + (
                f": {failed['why']}" if failed.get("why") else "") if failed else "")

    def probe_check(self, check):
        calibrated = tasks.relative(check) == "calibrate"
        try:
            limit, start, fix = self.threshold(check)
        except verdict.Uncalibrated as exc:
            value, _ = self.side.value(check)
            self.measured[check["name"]] = {"value": value, "threshold": None, "start": exc.start, "fix": exc.fix}
            broken = self.reference_unlanded(check["play"]) if calibrated else None
            return self.task_error(check, broken) if broken else (False, f"uncalibrated: {exc}")
        if isinstance(check["play"], dict) and check["play"].get("rounds") is not None:
            return self.rounds_check(check, limit, start, fix)
        value, why = self.side.value(check)
        self.measured[check["name"]] = {"value": value, "threshold": limit, "start": start, "fix": fix}
        broken = self.reference_unlanded(check["play"]) if calibrated else None
        if broken:  # a threshold made from a reference play that didn't do what the task says
            return self.task_error(check, broken)
        landed = self.landing(check["play"])
        if landed:  # what it measured is of a play that didn't do what the task says
            broken, said = landed
            return self.task_error(check, broken) if broken else (False, f"{check['describe']} | {said}")
        passed = value is not None and verdict.passes(value, check["expect"]["op"], limit)
        empty = None if isinstance(check["play"], str) else session_empty(self.played(self.side, check["play"]))
        return passed, verdict.describe(check, value, limit, start, fix, why) + (f"; {empty}" if empty and not passed
                                                                                 else "")

    @staticmethod
    def played(side, play):
        """Task play `play` as `side` played it, or None (not a task play, no such side, not played): never played
        here."""
        if side is None or not isinstance(play, dict):
            return None
        return side.played.get(f"play_{play['name']}")

    def gate_evidence(self, check, play):
        """What a gate check's row keeps (the grader, its plays.gate_record): the play, the inputs it
        staged that didn't land, what the probe said of each, what the check expected, and whether the reference's play
        landed them (True when a reference was played here, else None)."""
        found = self.played(self.side, play)
        rows = probes.missed(found.probe, play) if found is not None and found.probe is not None else []
        times = [float(r["t"]) for r in rows or []]
        staged = [i for i in play.get("inputs") or [] if any(abs(float(i.get("t", -1)) - t) < 0.06 for t in times)]
        ref = getattr(self, "reference", None)
        return {"play": play["name"], "staged": staged, "missed": list(rows or []),
                "expects": str(check.get("describe") or check.get("question") or "")[:300],
                "reference_landed": True if ref is not None and ref is not self.side and ref.built() else None}

    def gate_miss(self, check):
        """(play name, why) when probe `check`'s task play missed an input on the graded side and the miss is that
        side's (landing: the reference's play landed it), else None. The gate rule, as the grader has
        it (its plays.gate_miss): the first check of such a play fails for the miss, and every later check of the play
        is skipped, left out of the score (verdict.noop_score), never a fail of its own."""
        if check["kind"] != "probe" or not isinstance(check.get("play"), dict):
            return None
        try:
            landed = self.landing(check["play"])
        except (OSError, RuntimeError, ValueError):
            return None
        if landed and landed[0] is None and landed[1].startswith(MISSED):
            return check["play"]["name"], landed[1], check["play"]
        return None

    def landing(self, play):
        """None when task play `play`'s inputs all landed in the graded side's play (or it can't say, or `play` is look,
        drive or editor); else (why it is the task's error, or None; the check's detail when it isn't)."""
        found = self.played(self.side, play)
        unclean = session_unclean(found)
        if unclean:  # a continuing play's first session (docs/task-probes.md 1.1, "Sessions")
            broken = self.reference_unlanded(play)
            return (broken, None) if broken else (None, f"the play's {unclean.removeprefix('its ')}")
        if getattr(found, "ends", None) == "killed" and (not sessions.killed_at_end(found) or fatal(found.log)):
            broken = self.reference_unlanded(play)
            return (broken, None) if broken else (None, "the play did not reach the scheduled kill")
        rows = probes.missed(found.probe, play) if found is not None else None
        if not rows:
            return None
        broken = self.reference_unlanded(play)
        if broken:
            return broken, None
        return None, f"{MISSED}: {probes.missed_text(rows)}"

    def reference_unlanded(self, play):
        """Why task play `play` can't be driven even on the task's own fix (an input of the reference's play of it
        didn't land), or None: it landed every one, or the reference never played it."""
        found = self.played(self.reference, play)
        carried = session_unclean(found) or session_empty(found)
        if carried:
            return f"in the reference's play {play['name']}, {carried}: the task's own fix carries nothing over to " \
                   "the next session"
        if getattr(found, "ends", None) == "killed" and (not sessions.killed_at_end(found) or fatal(found.log)):
            return f"the reference's play {play['name']} did not reach the scheduled kill"
        rows = probes.missed(found.probe, play) if found is not None else None
        if not rows:
            return None
        return f"in the reference's play {play['name']}, an input did not land ({probes.missed_text(rows)}): the " \
               "task's own fix can't be driven by its play"

    def task_error(self, check, why):
        """(False, its detail) of a probe no version of the game can pass: the task's error."""
        return False, f"{TASK_ERROR}: {check['describe']} | {why}"

    def check(self, check):
        kind = check["kind"]
        if tasks.retired(check):  # the grader refuses it: fails here as there (verdict.RETIRED)
            return False, verdict.retired_detail(check)
        if kind in JUDGES:
            return True, NOT_JUDGED
        if seen.is_seen(check) and self.side.answers is None:
            return True, seen.NOT_READ
        if self.mode == "start":
            if kind == "build" and check["fails_at_start"]:
                return (True, "the start built") if self.start.built() else (False, self.start.why_unbuilt())
            if kind == "probe":
                return self.probe_check(check)
            if kind not in ("log_absent", "file_exists", "package"):  # build and boot: weight 0 (the validator)
                return True, "not asked: the start is checked on its probes, log_absent, file_exists and package"
            # these, as on a solution: the grader scores a no-op on them, so one the start passes may carry no weight
        side = self.side
        if kind == "build":
            r = side.build()
            return r.exit_code == 0, "built" if r.exit_code == 0 else f"build failed ({failed(r)})"
        if kind == "boot":
            if not side.built():
                return False, f"{side.why_unbuilt()}, so it wasn't played"
            p = side.boot(check["seconds"])
            if p["ok"]:
                return True, f"ran {check['seconds']} s with no crash or fatal error"
            return False, "crashed" if p["crashed"] else ("timed out" if p["timed_out"] else "didn't finish its run")
        if kind == "log_absent":
            if not side.built():
                return False, f"{side.why_unbuilt()}, so it wasn't played"
            hits = [line for line in side.boot(60)["log"].splitlines() if re.search(check["pattern"], line)]
            return not hits, f"{len(hits)} matching log line(s)" + (f": {hits[0][:200]}" if hits else "")
        if kind == "source_absent":
            return source.check(check["pattern"], self.start.source_text(), side.source_text())
        if kind == "file_exists":
            root = side.project.folder
            found = [p for p in root.glob(check["glob"]) if p.is_file()
                     and not SKIP.intersection(p.relative_to(root).parts)]
            return len(found) >= check["min_count"], f"{len(found)} file(s) match"
        if kind == "package":  # fails closed, as in the grader: a required one keeps every run from passing
            return False, NO_PACKAGE
        if kind == "probe":
            return self.probe_check(check)
        raise ValueError(f"no check kind {kind}")

    def run(self):
        """{"checks": [{name, kind, passed, required, detail, group}], "probes": {name: {value, threshold, start,
        fix}}}."""
        rows, passed, gates, marks = [], {}, {}, {}
        for group, check in tasks.checks(self.task):
            missing = [n for n in check["needs"] if not passed.get(n)]
            if missing:
                ok, detail = False, f"not run: needs {missing[0]}"
            elif (miss := self.gate_miss(check)) and miss[0] in gates:
                ok, detail = False, verdict.gate_skipped(miss[0], gates[miss[0]])
                marks[check["name"]] = {"state": "not_run", "skipped_by": gates[miss[0]]}
            else:
                try:
                    ok, detail = self.check(check)
                    if check["kind"] == "probe":
                        detail = str(detail) + self.side.replayed(check["play"])
                except unity.MachineError:
                    raise  # the machine can't run Unity (its limiter, the licence): no verdict on the game
                except (OSError, RuntimeError, ValueError) as exc:
                    ok, detail = False, f"the checker failed ({type(exc).__name__}: {str(exc)[:200]})"
                miss = miss or self.gate_miss(check)  # (landing reads a play once it is played)
                if miss:  # the play's gate (the grader)
                    gates[miss[0]] = check["name"]
                    marks[check["name"]] = {"gate": self.gate_evidence(check, miss[2])}
                    ok, detail = False, detail if not ok else f"task play {miss[0]}: {miss[1]}"
            passed[check["name"]] = bool(ok)
            rows.append({"name": check["name"], "kind": check["kind"], "passed": bool(ok),
                         "required": check["required"], "weight": check["weight"], "detail": str(detail)[:700],
                         "group": group, **marks.get(check["name"], {})})
        rubric = task_rubric.score(self.task["rubric"], rows) if self.task.get("rubric") else None
        return {"checks": rows, "probes": self.measured, **({"rubric": {"score": rubric[0], "levels": rubric[1]}} if rubric else {})}


def _how(played):
    """How a play ended, for comparing two plays of one play: (how it ended, timed out, the inputs that missed)."""
    probe = played.probe if isinstance(played.probe, dict) else {}
    missed = [(m.get("t"), m.get("kind"), m.get("target")) for m in probe.get("inputs_missed") or []
              if isinstance(m, dict)]
    return probe.get("ended"), bool(played.timed_out), missed


def replay_note(name, first, again):
    """What differed when play `name` was played again for its saved data, in words, or None: how it ended, whether it
    timed out, which inputs missed."""
    a, b = _how(first), _how(again)
    if a == b:
        return None
    said = []
    if a[0] != b[0]:
        said.append(f"it ended {b[0]} (first: {a[0]})")
    if a[1] != b[1]:
        said.append("it timed out" if b[1] else "it did not time out as the first did")
    if a[2] != b[2]:
        said.append(f"{len(b[2])} input(s) missed (first: {len(a[2])})")
    return f"{name}, played again for its saved data, did not go as its first play: " + ", ".join(said)


def valid_name(name):
    """Whether `name` is a task name as the schema has it (so it can name a result file and an evidence folder)."""
    pattern = tasks.validator().SCHEMAS["game-task"]["properties"]["name"]["pattern"]
    return isinstance(name, str) and re.fullmatch(pattern, name) is not None


def start_unbuilt(task, why):
    """The start's grade when it doesn't build and the task says so: that build check failed, nothing else run."""
    group, build = next((g, c) for g, c in tasks.checks(task) if c["kind"] == "build" and c["fails_at_start"])
    return {"checks": [{"name": build["name"], "kind": "build", "passed": False, "required": build["required"],
                        "weight": build["weight"], "detail": str(why)[:700], "group": group}], "probes": {}}


def save_judge_shots(task, sides, folder, where="", blind=False, log=print, rng=None, held=None):
    """Play every `judge` check's plays on `sides` ({folder name: Side}, a side that didn't build left out with a note)
    and save the screenshots its judge would see under <folder>/<check>/ (judges.save), with the blind copy when
    `blind` and every side was played, carrying over the writer's scores `held` (judges.kept) still stand for. Nothing
    is asked of a model: {check: record}, each "answer needed" until scored, its `folder` named as `where` (the
    folder's place in the results) and the check's name."""
    out = {}
    for found in judges.judges(task):
        played, notes = {}, []
        for label, side in sides.items():
            try:
                if not side.built():
                    notes.append(f"{label}: no screenshots, {side.why_unbuilt()}")
                    continue
                played[label] = side.judge_plays(found)
            except Exception as exc:  # a play the checker couldn't make: said in ask.md, never the task's error
                notes.append(f"{label}: the plays failed ({type(exc).__name__}: {str(exc)[:200]})")
        record = judges.save(task, found, played, folder, blind=blind and len(played) == len(sides), notes=notes,
                             rng=rng, held=(held or {}).get(found["name"]))
        record["folder"] = f"{where}{found['name']}/"
        log(f"  {judges.line(found['name'], record)}")
        out[found["name"]] = record
    return out


def save_seen_shots(task, sides, folder, where="", held=None, log=print, rng=None):
    """Save every `seen` check's crops of `sides` ({folder name: Side}, a side that didn't build noted) under
    <folder>/<check>/ (seen.save), each with its blind copy and the answers `held` (seen.kept) still stand for:
    {check: record}, its `folder` named as `where` and the check's name."""
    out = {}
    for found in seen.checks(task):
        crops, notes = {}, []
        for label, side in sides.items():
            try:
                crops[label] = side.seen_crops(found)
            except (OSError, RuntimeError, ValueError) as exc:
                notes.append(f"{label}: the play failed ({type(exc).__name__}: {str(exc)[:200]})")
        record = seen.save(task, found, crops, folder, (held or {}).get(found["name"]), rng, notes)
        record["folder"] = f"{where}{found['name']}/"
        log(f"  {seen.line(found['name'], record)}")
        out[found["name"]] = record
    return out


def probe_values(task, reference, start):
    """{probe: {group, required, op, expect, start, reference, threshold, start_passed, reference_passed}} from the two
    grades' measures (retired trace probes left out)."""

    def passed(grade, name):
        return next((r["passed"] for r in (grade or {}).get("checks", []) if r["name"] == name), None)

    out = {}
    for group, check in tasks.checks(task):
        if check["kind"] != "probe" or check["measure"]["probe"] == "trace":
            continue
        name = check["name"]
        ref = ((reference or {}).get("probes") or {}).get(name) or {}
        own = ((start or {}).get("probes") or {}).get(name) or {}
        out[name] = {"group": group, "required": check["required"], "op": check["expect"]["op"],
                     "expect": check["expect"], "start": own.get("value", ref.get("start")),
                     "reference": ref.get("value") if reference else None,
                     "threshold": ref.get("threshold", own.get("threshold")),
                     "start_passed": passed(start, name), "reference_passed": passed(reference, name) if reference
                     else None}
    return out


def gap_notes(result):
    """A note per side and scene that names assets the commit lacks."""
    notes = []
    for side in ("start", "reference"):
        for name, gap in ((result.get(side) or {}).get("missing_assets") or {}).items():
            notes.append(f"{side}: {name} names {len(gap['missing'])} of its {gap['names']} assets that the commit "
                         f"doesn't have (e.g. GUID {gap['missing'][0]}): they load as missing; commit them with the "
                         "task's commit or pick a commit that has them")
    return notes


def answered(task, result, start_grade, valid, why, notes):
    """(valid, why, notes) once the writer's answers are applied: each judge check's record (result["judges"]) and
    each seen check's (result["seen"]) as saved with the run, or as a settle bound them to the run's own pictures
    (settle.py). The one rule for both."""
    why, notes = list(why), list(notes)
    notes += [judges.line(n, r) for n, r in result["judges"].items()]
    # a required judge decides as the grader's model decides it on the task's own fix: on the writer's blind scores,
    # so the task isn't VALID until they are written and hold
    unscored = {"status": "its shots weren't saved (--no-judge-shots), so it can't be scored"}
    judged = [w for c in judges.judges(task) for w in judges.decide(c, result["judges"].get(c["name"], unscored))]
    # a no-op scores zero on the judges too, as the grader scores them: one the start passes on your scores carries no
    # weight (a required one outside still_works is already a reason above)
    if judges.judges(task):
        held, unknown = judges.noop_passes(task, result["judges"])
        asked = {c["name"]: c for c in judges.judges(task)}
        told = {n for n in held if asked[n]["required"] and asked[n]["group"] != judges.STILL_WORKS}
        paying = [n for n in held if n not in told and asked[n].get("weight", 1) > 0]
        if paying:
            earned, _ = verdict.noop_score(task, start_grade, held)
            judged.append(f"a no-op scores {earned}, not 0: it passes judge(s) {', '.join(paying)} on your scores; "
                          "give them \"weight\": 0")
        notes += [f"judge {n} carries weight and its start isn't scored, so what a no-op scores on it isn't known"
                  for n in unknown if not asked[n]["required"]]
    valid, why = valid and not judged, why + judged
    if seen.checks(task):
        notes += [seen.line(n, r) for n, r in result["seen"].items()]
        # a required seen check gates as a probe does, so the task isn't VALID until both sides are answered (an
        # unanswered start would otherwise read as the start failing it)
        waiting = [seen.line(c["name"], result["seen"][c["name"]]) for c in seen.checks(task)
                   if c["required"] and result["seen"][c["name"]]["status"] != seen.ANSWERED]
        valid, why = valid and not waiting, why + waiting
    return valid, why, notes


def check_task(repo, task, raw, scratch, out_dir, keep=False, direct=False, timeout=1800, build_timeout=BUILD_LIMIT,
               log=print, clock=time.time, builds=None, judge_shots=True):
    """Check one task (a dict read from `repo`'s tasks branch, its file's bytes `raw`): its result (written to
    <out_dir>/<name>.json, its plays' files under <out_dir>/<name>/). `builds`: a run's shared copies (Builds), which
    the run deletes; without it the task gets its own under `scratch`, deleted when it is done unless `keep`.
    `judge_shots`: each `judge` check's screenshots of the start and the reference saved under
    <out_dir>/<name>/judge-shots/ for a person to answer (the verdict never waits on them). Each `seen` check's crops
    are saved under <out_dir>/<name>/seen-shots/, and the answers an earlier check's folder holds are read first."""
    started = clock()
    name = task.get("name", "?")
    result = {"format": FORMAT, "task": name, "game": (task.get("seed") or {}).get("game"),
              "task_sha256": tasks.digest(raw), "verdict": None, "reasons": [], "notes": [], "start": None,
              "reference": None, "probes": {}, "start_checks": [], "reference_checks": [], "judges": {}, "seen": {},
              "evidence": f"{name}/", "at": None, "seconds": None}
    sides = {}

    def gaps():
        """Each side's missing_assets, from its build (none before it built)."""
        for side, found in sides.items():
            if result.get(side) is not None:
                result[side]["missing_assets"] = found.missing_assets()

    def finish(state, reasons, notes=()):
        gaps()
        result.update(verdict=state, reasons=list(reasons), notes=list(notes), seconds=round(clock() - started, 1),
                      at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        if valid_name(name):  # a task that doesn't validate may be named a/b, ../x or nothing: no file of its own then
            Path(out_dir).mkdir(parents=True, exist_ok=True)
            (Path(out_dir) / f"{name}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result

    found = tasks.problems(task)
    if found:
        return finish("INVALID", [f"the task doesn't validate: {p}" for p in found[:5]])
    seed = task["seed"]
    evidence = Path(out_dir) / name
    held = seen.kept(evidence / "seen-shots")  # the writer's answers outlive the evidence they were given for
    scored = judges.kept(evidence / "judge-shots", task)  # and so do their judges' scores
    own = builds is None
    if own:
        builds = Builds(repo, scratch, direct, log)
    try:
        seeds.remove(evidence)  # (an earlier check's files another program holds: this task's error, not the run's)
        shas = {}
        for side, commit in (("start", seed["commit"]), ("reference", seed.get("reference"))):
            if commit is None:
                continue
            try:
                shas[side] = seeds.resolve(repo, commit)
            except RuntimeError:
                return finish("INVALID", [f"seed.{'commit' if side == 'start' else 'reference'} {commit[:12]} isn't a "
                                          f"commit of {Path(repo).name} (fetch it, or fix the task)"])
        # the start and the reference are opened by the same editor: the one for the higher of their two versions
        opens = unity.ugfroot.higher(*[seeds.engine_at(repo, sha) for sha in shas.values()])
        for side, sha in shas.items():
            try:
                project, info = builds.get(sha, shas.values(), at_least=opens)
            except seeds.WrongEngine as exc:
                return finish("INVALID", [f"{side}: {exc}"])
            sides[side] = Side(side, project, task, timeout, build_timeout, evidence, log)
            sides[side].commit = (repo, sha)
            sides[side].answers = held
            result[side] = {"commit": sha, **info, "missing_assets": {}}
        flag = seeds.names_flag(repo, shas["start"])  # (an older game's drop-ins read the probe's flag: it keeps it)
        for side in sides.values():
            side.flag, side.start_side = flag, sides["start"]
        start, reference = sides["start"], sides.get("reference")
        build = tasks.fails_at_start(task)
        if not start.built():
            result["start"]["built"] = False
            if build is None:
                return finish("INVALID", [f"start doesn't build: {start.why_unbuilt()}"])
        else:
            result["start"]["built"] = True
        thresholds = {}
        ref_grade = None
        if reference is not None:
            ref_grade = Grade(task, "reference", start, reference, thresholds).run()
            result["reference"]["built"] = reference.built()
        if build is not None and not start.built():
            start_grade = start_unbuilt(task, start.why_unbuilt())
        else:
            start_grade = Grade(task, "start", start, reference, thresholds).run()
        valid, why, notes = verdict.verdict(task, ref_grade, start_grade)
        failed_rows = verdict.failures(ref_grade, start_grade)
        gaps()
        notes += gap_notes(result)
        if judge_shots and judges.judges(task):  # a start that doesn't build by design is never played
            shown = {label: s for label, s in (("start", start), ("reference", reference)) if s is not None
                     and not (label == "start" and build is not None and not start.built())}
            result["judges"] = save_judge_shots(task, shown, evidence / "judge-shots", f"{name}/judge-shots/",
                                                blind=True, log=log, held=scored)
        if seen.checks(task):  # a start that doesn't build by design is never played, so it has nothing to read
            shown = {label: s for label, s in (("start", start), ("reference", reference)) if s is not None
                     and not (label == "start" and build is not None and not start.built())}
            result["seen"] = save_seen_shots(task, shown, evidence / "seen-shots", f"{name}/seen-shots/", held, log=log)
        valid, why, notes = answered(task, result, start_grade, valid, why, notes)
        result.update(probes=probe_values(task, ref_grade, start_grade), start_checks=start_grade["checks"],
                      reference_checks=ref_grade["checks"] if ref_grade else [])
        for label, graded in (("start", start_grade), ("reference", ref_grade)):  # the rubric's score of each side
            if graded and graded.get("rubric"):
                result[f"{label}_rubric"] = graded["rubric"]
                log(f"{label}: rubric score {graded['rubric']['score']}")
        if failed_rows:  # a check the checker couldn't run says nothing of the task: no verdict until it runs again
            return finish("ERROR", [f"the checker couldn't run a check, so this is no verdict on the task (fix the "
                                    f"machine and check it again): {failed_rows[0]}"] + failed_rows[1:], notes)
        return finish("VALID" if valid else "INVALID", why, notes)
    except Exception as exc:  # any error of the checker's own: this task's ERROR, never the end of a run of many
        return finish("ERROR", [f"the checker couldn't check it: {type(exc).__name__}: {str(exc)[:400]}"])
    finally:
        if own and not keep:
            builds.close()
