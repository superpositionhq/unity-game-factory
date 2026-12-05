"""Unity for the checker: build a scratch copy's player with the TaskProbe package, play it, run the editor pass over its
assets. Every job goes through the machine's `<root>\\tools\\unity-heavy.ps1` when it has one (the machine's shared
CPU/GPU slots: the timeout then counts from when the job starts, never the wait for a slot), else runs directly. The
editor is the one that opens the version the project's ProjectSettings/ProjectVersion.txt names (machine/lib/ugfroot.py
`unity_editor`: that patch, else the newest installed one of its line above it), the same for the start and the
reference of a task (`at_least`: the higher of their two versions); an upgrade open re-imports the scratch copy only.
Unity locks a project while it has it open, so a scratch copy runs one job at a time (the checker is sequential).

- build: Unity.exe -batchmode -nographics -quit -projectPath <copy> -logFile <copy>/Logs/TaskProbe/build.log
  -executeMethod TaskProbe.EditorTools.Build.Player -taskProbeBuild <request>: a Windows x64 Mono player of the copy
  in Build/TaskProbe with the scenes the task plays added after the project's own enabled build scenes; its result
  file says whether it built and which assets the played scenes name that the project lacks (`missing`). It passed
  when the exit code is 0 and the result says `ok`. One that fails with no word about the game, neither a compiler
  error in its log nor a result saying it failed (Unity or one of its tools stopped), is tried once more: see build;
- play: python desk.py <copy>/Build/TaskProbe/Game.exe -screen-fullscreen 0 -screen-width 960 -screen-height 540
  -logFile <copy>/Logs/TaskProbe/play.log <play args> (the spec in PLAY_SPEC_FILE; `-taskProbe <spec>` first for a
  game whose start names that flag), run in the build folder in one of the
  limiter's GPU slots: one spec file (unity-probe-play/1) says everything about the play (seconds, screenshots,
  sampling, scene, sound, player, inputs, queries). desk.py starts the player on a Windows desktop of its own, so the
  play shows nothing on the user's screen and never takes the keyboard or the mouse cursor. A mobile game (the copy
  has a Platform.json) is played at the phone's size instead, by how it is held (MOBILE_SIZE), its spec saying `size`
  and `touch`: the probe holds the window at that size, also on a display too small for it, and the game's own mobile
  quality level and render pipeline draw it, as they draw every play of it;
- editor_assets: Unity.exe -batchmode -nographics -quit -projectPath <copy> -logFile ... -executeMethod
  TaskProbe.EditorTools.AssetPass.Run -taskProbeAssets <request>: every asset measure of a side, on the project as
  saved."""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import probes, seeds, sessions

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "machine" / "lib"))
import ugfroot  # noqa: E402  (unity-game-factory's machine root and Unity resolver)

SHOT_SIZE = (960, 540)
# a mobile game's play (docs/task-probes.md, section 1.1): the phone's size, by how the game is held. The command line
# asks for it and the play's spec says it (`size`): Unity holds a window to the display's size, and the probe then
# sizes the window itself (TaskProbe Window.Oversize)
MOBILE_SIZE = {"landscape": (1920, 1080), "portrait": (1080, 1920)}
OUTPUT_CHARS = 30_000
CAUSE_CHARS = 200  # a failed build's cause, as its reason quotes it
WRAPPER_GRACE = 60  # seconds unity-heavy.ps1 gets to release its slot once the job it runs is killed
QUEUE_POLL = 5  # seconds between looks at whether the wrapper has started its job
LOGS = "Logs/TaskProbe"  # in the copy: requests, results, logs and the play's folder (Logs/ is never the game's)
BUILD_DIR = "Build/TaskProbe"
# the player Build.Player makes: the build machine's own (the editor's platform)
PLAYER = "Game.exe" if sys.platform == "win32" else "Game.x86_64"
DESK = HERE / "desk.py"  # runs the player on its own desktop
BUILD_METHOD = "TaskProbe.EditorTools.Build.Player"
ASSETS_METHOD = "TaskProbe.EditorTools.AssetPass.Run"
SPEC_FORMAT = "unity-probe-play/1"
SPEC = "play_spec.json"  # in LOGS: the last play's spec
SPEC_ENV = "PLAY_SPEC_FILE"  # the spec's path, for the probe: it clears it once read, so the game never sees it
# A crash in a player log. A managed exception the game survives isn't one: log_absent checks for those.
FATAL = r"Crash!!!|OUTPUTTING STACK TRACE|Fatal error|Out of memory"
# Unity without an active licence logs this and exits 198 (templates/unity-game/Scripts/unity.ps1). Not "Licensing ...
# Error" lines: every log on a licensed machine has some.
UNLICENSED = "No valid Unity Editor license"
UNLICENSED_EXIT = 198
# A C# compiler error as Unity logs it: a build that failed with one failed on the game's code. Not "Scripts have
# compiler errors.": Unity says that too when an IL post-processor stopped without a word.
COMPILER_ERROR = r"\berror CS\d+\b"


@dataclass
class Result:
    exit_code: int | None  # None: killed at its timeout
    output: str
    seconds: float
    timed_out: bool = False
    waited: float = 0.0  # of `seconds`, waiting for a unity-heavy.ps1 slot before the job started
    report: dict | None = None  # a build's result file (ok, exe, scenes, missing, ...); None when it wrote none
    cause: str | None = None  # a failed build's first cause, one line (_cause)
    stopped: str | None = None  # a failed build with no word about the game: how it stopped (Project.build)


@dataclass
class Played:
    exit_code: int | None
    timed_out: bool
    output: str
    seconds: float
    probe: dict | None  # the probe's probe.json; None when it wrote none (the game didn't get there)
    log: str
    files: dict = field(default_factory=dict)  # what the play wrote (probe.json, screenshots) by name
    waited: float = 0.0  # of `seconds`, waiting for a machine slot
    saved: list | None = None  # a first session's: the saved data after it; None: not asked
    staged: list | None = None  # a staged play's: what its stage acted on; None: no stage
    saves: dict | None = None  # the saved data it left ({path: bytes}), when asked (take_saves)
    # set by the checker (check.Side): a continuing play's first session ({play, clean, text, saved[, carried]}), and
    # its `saves` stage
    session: dict | None = None
    stage: str | None = None


def cut(text, limit=OUTPUT_CHARS):
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n... [{len(text) - limit} characters left out] ...\n{text[-half:]}"


def _kill_tree(pid):
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, check=False)


def _children(pid):
    """{parent pid: [child pids]} of every process (one CIM query)."""
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                          "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId) $($_.ParentProcessId) "
                          "$($_.Name)\" }"], capture_output=True, text=True, check=False).stdout
    children, names = {}, {}
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            children.setdefault(int(parts[1]), []).append(int(parts[0]))
            names[int(parts[0])] = parts[2] if len(parts) > 2 else ""
    return children, names


def _descendants(pid):
    children, _ = _children(pid)
    found, todo = [], list(children.get(pid, []))
    while todo:
        child = todo.pop()
        if child != pid and child not in found:
            found.append(child)
            todo += children.get(child, [])
    return list(reversed(found))


def _job_started(pid, name):
    """Whether unity-heavy.ps1's wrapper `pid` has started its job: a child process named `name`, the job's own
    executable. Not any child: while it waits for a slot the limiter runs helpers of its own (nvidia-smi for its VRAM
    guard), and one taken for the job started its timeout during the wait."""
    children, names = _children(pid)
    return any(names.get(c, "").strip().lower() == name.lower() for c in children.get(pid, []))


def run(argv, cwd, timeout, wrapper=None, clock=time.monotonic, env=None):
    """Run `argv` in `cwd`; its output, cut. Killed with its children after `timeout` seconds, or at once when the wait
    is interrupted; `wrapper`: `argv` is unity-heavy.ps1's and `wrapper` the file name of its job's executable, so
    `timeout` counts from when its job starts, only the job is killed, and the wrapper gets WRAPPER_GRACE seconds to
    release its slot. `env`: set for it on top of this process's environment."""
    started = clock()
    proc = subprocess.Popen(argv, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            env={**os.environ, **env} if env else None,
                            stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    chunks = []
    reader = threading.Thread(target=lambda: chunks.append(proc.stdout.read()), daemon=True)
    reader.start()
    job = None if wrapper else started
    looked = started  # the last look that found no job yet
    timed_out = False
    try:
        while True:
            try:
                proc.wait(timeout=QUEUE_POLL if job is None else max(0.05, min(QUEUE_POLL, timeout - (clock() - job))))
                break
            except subprocess.TimeoutExpired:
                if job is None:
                    if _job_started(proc.pid, wrapper):
                        job = clock()
                    else:
                        looked = clock()
                    continue
                if clock() - job < timeout:
                    continue
                timed_out = True
                if wrapper:
                    for child in _descendants(proc.pid):
                        subprocess.run(["taskkill", "/F", "/PID", str(child)], capture_output=True, check=False)
                    try:
                        proc.wait(timeout=WRAPPER_GRACE)
                    except subprocess.TimeoutExpired:
                        _kill_tree(proc.pid)
                        proc.wait()
                else:
                    _kill_tree(proc.pid)
                    proc.wait()
                break
    except BaseException:
        # Ctrl+C (or any error) while waiting: the job is in a process group of its own, so the interrupt never
        # reached it; it would go on building into a copy being deleted, or playing where nobody sees it.
        _kill_tree(proc.pid)
        proc.wait()
        raise
    finally:
        reader.join(timeout=30)
        if not reader.is_alive():  # closing the pipe under a read that still waits would block until the read returns
            proc.stdout.close()
    text = (b"".join(chunks)).decode("utf-8", errors="replace").replace("\r\n", "\n")
    # a job seen start within its first look: ~0; one that came and went between two looks (a short play): at least
    # until the last look that didn't find it, else its wait read as its own time
    waited = (job if job is not None else looked) - started if wrapper else 0.0
    return Result(None if timed_out else proc.returncode, cut(text), round(clock() - started, 3), timed_out,
                  round(waited, 3))


class MachineError(RuntimeError):
    """The machine can't run Unity's jobs: the run's error, never a verdict on the game."""


class LimiterRefused(MachineError):
    """The machine's job limiter couldn't be started at all."""


class Unlicensed(MachineError):
    """Unity has no active licence."""


class BuildStopped(MachineError):
    """A build with no word about the game: stopped twice with neither a compiler error nor a result saying it failed,
    or stopped at its time limit."""


class ProbeUnreadable(MachineError):
    """A play wrote a probe file this check couldn't read (not UTF-8 JSON): the run's error, never a play with no
    probe, whatever the file's size."""


class NoDesktop(MachineError):
    """desk.py couldn't start the player on a desktop of its own: the player never ran."""


def _licensed(found, log):
    """Raises Unlicensed when the batchmode Unity job `found` (`log`: its output and log) stopped for want of a
    licence."""
    if found.exit_code == UNLICENSED_EXIT or (found.exit_code not in (0, None) and UNLICENSED in log):
        raise Unlicensed(f'Unity has no active licence (exit {found.exit_code}, "{UNLICENSED}"): sign in to Unity Hub, '
                         "check the licence there (Settings > Licenses; a free Personal one will do), and run again")


def _ps_quote(value):
    # PowerShell reads the typographic quotes as quotes too: each is doubled (a folder named O’Brien broke every job)
    return "'" + re.sub("(['‘’‚‛])", r"\1\1", str(value)) + "'"


@dataclass
class Machine:
    """Where Unity is and how jobs run: `editor` (the Unity.exe that opens the project), `heavy` (the slot limiter, or
    None to run directly), `version` (the editor's version, "" when not known)."""

    editor: Path
    heavy: Path | None
    version: str = ""

    @classmethod
    def for_project(cls, project, direct=False, at_least=None):
        """The machine for a scratch copy: the Unity that opens the version its ProjectVersion.txt names (that patch,
        else the newest installed one of its line above it, never an older one). `at_least`: the other side's version
        of the same task, so the start and the reference are opened by the same editor (the one for the higher of the
        two). Raises RuntimeError naming the version to install when there is none."""
        try:
            version, editor = ugfroot.unity_editor_and_version(str(project), at_least)
        except SystemExit as exc:  # ugfroot exits, as a command line would; the checker reports it per task
            raise RuntimeError(str(exc)) from None
        heavy = Path(ugfroot.root()) / "tools" / "unity-heavy.ps1"
        return cls(editor=Path(editor), heavy=None if direct or not heavy.is_file() else heavy, version=version)

    def opened(self, project):
        """What the record says of `project` opened here: "project <P>, editor <E>" (the Unity its ProjectVersion.txt
        names, the editor's version)."""
        return f"project {ugfroot.project_unity_version(str(project)) or '?'}, editor {self.version or '?'}"

    def job(self, label, argv, cwd, timeout, gpu=False, env=None):
        """`argv` as one Unity job: through unity-heavy.ps1 when the machine has it (in a GPU slot too when `gpu`),
        else directly. The limiter is the machine's own installed script, started the way the skills start the
        machine's scripts (-ExecutionPolicy Bypass): a plain `powershell` started from another shell runs no script
        on a default Windows. A limiter PowerShell still refuses to load (a policy the organisation set) raises
        LimiterRefused: that is the machine's fault, never a game that doesn't build. `env`: set for the job (the
        limiter's PowerShell passes it on)."""
        given = {"env": env} if env else {}
        if self.heavy is None:
            return run([str(a) for a in argv], cwd, timeout, **given)
        command = (f"& {_ps_quote(self.heavy)} -Label {_ps_quote(label)}{' -Gpu' if gpu else ''} -- "
                   + " ".join(_ps_quote(a) for a in argv)
                   + "; if ($null -eq $LASTEXITCODE) { exit 1 }; exit $LASTEXITCODE")
        found = run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command],
                    cwd, timeout, wrapper=Path(str(argv[0])).name, **given)
        if found.exit_code and ("cannot be loaded" in found.output or "not digitally signed" in found.output):
            raise LimiterRefused("PowerShell refused to run unity-heavy.ps1 (an execution policy set for this machine): "
                                 "pass --direct to run without the machine's job slots. " + found.output.strip()[:300])
        return found


def _read_json(path):
    """A JSON object from `path`, or None (no file, not JSON, not an object)."""
    try:
        found = json.loads(Path(path).read_bytes().decode("utf-8-sig"))
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def _read_text(path):
    try:
        return Path(path).read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n")
    except OSError:
        return ""


def _cause(report, log):
    """A failed build's first cause in one line, for its reason (the log stays the evidence): its result's error, else
    the log's first compiler error as Unity prints it (`<file>(<line>,<column>): error CS<n>: ...`), else its first
    `## Script Compilation Error for:` line (an assembly a post-processor failed on), else None."""
    error = report.get("error") if isinstance(report, dict) else None
    found = error.strip() if isinstance(error, str) and error.strip() else None
    for pattern in (rf"^.*{COMPILER_ERROR}.*$", r"^## Script Compilation Error for:.*$"):
        line = None if found else re.search(pattern, log, re.M)
        found = found or (line.group(0).strip() if line else None)
    return found if found is None or len(found) <= CAUSE_CHARS else found[:CAUSE_CHARS - 3] + "..."


def _fresh(path):
    """`path` (a file) gone and its folder there: what a job writes is never an earlier job's."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    seeds.remove(path)
    return path


class Project:
    """A scratch copy of the game (seeds.materialize + add_probe) the checker builds and plays."""

    def __init__(self, folder, machine, label):
        self.folder, self.machine, self.label = Path(folder), machine, label

    def logs(self):
        return self.folder / LOGS

    def player(self):
        """The built player, Build/TaskProbe/Game.exe: where the build is asked to put it, never a path its result
        names (the game's own editor code runs during the build and could write any)."""
        return self.folder / BUILD_DIR / PLAYER

    def mobile(self):
        """How the copy's game is held when it is a mobile game ("landscape", "portrait"), or None for a desktop game:
        the copy's own Platform.json, as the game had it at this commit (tools/validate-game.py read_platform)."""
        from . import tasks

        return tasks.validator().read_platform(self.folder)

    def _batch(self, log):
        return [self.machine.editor, "-batchmode", "-nographics", "-quit", "-projectPath", self.folder, "-logFile",
                log]

    def build(self, timeout, scenes=()):
        """The player build, `scenes` (the scenes the task's plays open, project paths) added after the project's own
        enabled build scenes. A Result whose `report` is the build's result file; it passed when Unity exited 0 and
        the result says `ok` (anything else has a non-zero exit code); `output` holds the build log. A failure with a
        word about the game, a compiler error in its log (read whole: the output keeps only its ends) or a result that
        says it failed, comes back as it is. One with neither is no evidence about the game (an IL post-processor of a
        URP package's assembly exited 1 without a message, and the same commit built on a rerun): it is tried once
        more, and says so in its output; stopped again, or stopped at its time limit (never tried again: a second
        hour proves nothing), its `stopped` says how, and no verdict rests on it (check.Side.build)."""
        logs = self.logs()
        retried, spent = "", (0.0, 0.0)
        while True:
            result, log = _fresh(logs / "build.json"), _fresh(logs / "build.log")
            seeds.remove(self.folder / BUILD_DIR)  # a fresh build: never an older player to play
            request = _fresh(logs / "build_request.json")
            request.write_text(json.dumps({"out": (self.folder / BUILD_DIR).as_posix(), "scenes": list(scenes),
                                           "result": result.as_posix()}, indent=2), encoding="utf-8")
            argv = self._batch(log) + ["-executeMethod", BUILD_METHOD, "-taskProbeBuild", request]
            found = self.machine.job(f"task-check build {self.label}", argv, self.folder, timeout)
            output = (found.output + "\n" if found.output.strip() else "") + _read_text(log)
            _licensed(found, output)
            report = _read_json(result)
            refused = report is not None and report.get("ok") is not True  # the build ran and said no
            code, said = found.exit_code, ""
            if refused:  # some failures are in the result file alone
                said = f"[task-check] the build's result says it failed: {report.get('error')}\n"
            elif report is None and code == 0:
                said = "[task-check] Unity exited 0 but the build wrote no result\n"
            if code == 0 and said:
                code = 1
            cause = _cause(report, output) if code not in (0, None) else None
            silent = code != 0 and not refused and not re.search(COMPILER_ERROR, output)
            if not silent or found.timed_out or retried:
                break
            retried = (f"its first try stopped (exit {code}) with no compiler error and no result saying why"
                       + (f": {cause}" if cause else ""))
            spent = (found.seconds, found.waited)
            print(f"  {self.label}: build stopped (exit {code}) with no compiler error and no result saying why, "
                  "retry 1", file=sys.stderr, flush=True)
        stopped = None
        if silent:
            stopped = (f"Unity was stopped at the build's time limit ({timeout} s) with no compiler error and no "
                       "result saying why: a limit of the run's own, no evidence about the game" if found.timed_out
                       else f"Unity stopped twice (exit {code}) with no compiler error and no result saying why: the "
                       "editor or the machine, no evidence about the game")
        head = f"[task-check] build retried once: {retried}\n" if retried else ""
        return Result(code, cut(head + said + output), round(found.seconds + spent[0], 3), found.timed_out,
                      round(found.waited + spent[1], 3), report, cause, stopped)

    def play(self, seconds, shots, timeout, scene=None, inputs=None, queries=None, args=(), every=None, player=None,
             keep_saves=False, flag=True, session=False, take_saves=False, saves=None, stage=None, ends=None):
        """The built player for `seconds` of game time through the probe: windowed at 960x540 on its own desktop, a fixed
        30 fps, `shots` screenshots, `inputs` sent at their times, `queries` (probes.query_file) sampled every `every`
        s, `scene` opened (None: the project's first build scene), `player` (an object select, or None: the probe
        finds the player) as the player, `args` after the spec on the command line; a Played. With `keep_saves` the
        play starts on the saved data the plays before it left (a task play that names `after`); every other play
        starts with none. The spec's path is in SPEC_ENV, which the probe clears once read; `flag`: on the command line
        too (`-taskProbe <spec>`), for a game whose start names that flag (seeds.names_flag), as every play had it
        before. A play's sessions (docs/task-probes.md 1.1, sessions.py): `session`, the saved data listed after it
        (Played.saved), and the player quits as a player's does (Application.Quit: the game's OnApplicationQuit runs);
        `take_saves`, the saved data it leaves kept (Played.saves), quitting so too; `saves`, the saved data
        ({path: bytes}) it starts from, in place of the copy's own; `stage`, what is done to it at its launch
        ("unreadable", "unwritable"). A play with saves or a stage starts on what was put there (its spec keeps it)."""
        logs = self.logs()
        out = logs / "play"
        seeds.remove(out)  # what an earlier play wrote is never this one's
        out.mkdir(parents=True)
        log_path = _fresh(logs / "play.log")
        every = every or probes.EVERY
        mobile = self.mobile()
        width, height = MOBILE_SIZE[mobile] if mobile else SHOT_SIZE
        spec = {"format": SPEC_FORMAT, "out": out.as_posix(), "seconds": seconds, "shots": shots, "every": every,
                "scene": scene, "sound": probes.paced(queries), "player": player, "inputs": probes.probe_inputs(inputs),
                "queries": queries or {"format": probes.QUERIES_FORMAT, "every": every, "queries": []}}
        if keep_saves or saves is not None or stage is not None:
            spec["keep_saves"] = True
        if ends == "killed":
            spec["ends"] = ends
        elif session or take_saves:  # its saved data is what a quit leaves: the game's own quit runs
            spec["quit"] = "game"
        if mobile:  # a desktop game's spec is as it always was
            spec.update(size=[width, height], touch=True)
        asked = _fresh(logs / SPEC)  # beside the play's folder, so it isn't one of the files the play wrote
        asked.write_text(json.dumps(spec, indent=2), encoding="utf-8")
        exe = self.player()
        if not exe.is_file():
            return Played(1, False, f"[task-check] no built player at {exe}", 0.0, None, "", {})
        if saves is not None:
            sessions.put(self.folder, saves)
        elif not keep_saves:
            seeds.forget_saves(self.folder)
        staged = sessions.stage(self.folder, stage) if stage else None
        argv = [sys.executable, DESK, exe, "-screen-fullscreen", "0", "-screen-width", str(width),
                "-screen-height", str(height), "-logFile", log_path, *(["-taskProbe", asked] if flag else []), *args]
        try:
            found = self.machine.job(f"task-check play {self.label}", argv, exe.parent, timeout, gpu=True,
                                     env={SPEC_ENV: str(asked)})
        finally:
            if stage == "unwritable":
                sessions.unlock(self.folder)
        saved = sessions.listed(self.folder) if session else None
        kept_saves = sessions.take(self.folder) if take_saves else None
        files = {p.name: p.read_bytes() for p in out.iterdir() if p.is_file()} if out.is_dir() else {}
        probe = None
        if "probe.json" in files:
            try:
                probe = json.loads(files["probe.json"].decode("utf-8-sig"))
            except (ValueError, RecursionError, MemoryError) as exc:
                raise ProbeUnreadable(f"the play's probe file ({len(files['probe.json'])} bytes) could not be read: "
                                      f"{str(exc)[:200]}") from exc
        log = _read_text(log_path)
        shutil.rmtree(out, ignore_errors=True)
        # desk.py's own failure (no window station to make a desktop on, say), in its own words: the player's output
        # isn't read, so the line is never the game's. Read as a play that wrote no probe file, it failed the reference.
        said = re.search(r"^desk\.py: .*$", found.output or "", re.M)
        if said and found.exit_code not in (0, None) and "probe.json" not in files:
            raise NoDesktop(f"the player couldn't be started on a desktop of its own ({said.group(0).strip()}): the "
                            "machine's fault, no evidence about the game")
        return Played(found.exit_code, found.timed_out, found.output, found.seconds,
                      probe if isinstance(probe, dict) else None, log, files, found.waited, saved=saved, staged=staged,
                      saves=kept_saves)

    def editor_assets(self, request, timeout):
        """The editor pass over `request` (probes.editor_request); its result goes to probes.EDITOR_FILE in the copy
        (`read` it). A Result whose output holds the pass's log, its result line whole."""
        logs = self.logs()
        result, log = _fresh(self.folder / probes.EDITOR_FILE), _fresh(logs / "editor.log")
        asked = _fresh(logs / "probes_editor_request.json")
        asked.write_text(json.dumps({**request, "result": result.as_posix()}, indent=2), encoding="utf-8")
        argv = self._batch(log) + ["-executeMethod", ASSETS_METHOD, "-taskProbeAssets", asked]
        found = self.machine.job(f"task-check editor {self.label}", argv, self.folder, timeout)
        output = (found.output + "\n" if found.output.strip() else "") + _read_text(log)
        _licensed(found, output)
        # the pass's result line whole (probes.editor_results' fallback): cut() keeps only the two ends of a long log
        line = next((at for at in reversed(output.splitlines()) if probes.MARKER + " " in at), "")
        kept = cut(output)
        return Result(found.exit_code, kept if line in kept else f"{kept}\n{line}", found.seconds, found.timed_out,
                      found.waited)

    def read(self, relative):
        path = self.folder / relative
        return path.read_bytes() if path.is_file() else None
