"""A task play's sessions (docs/task-probes.md 1.1, "Sessions"): the save fixtures a play's `continues`,
`first_on_start` and `saves` need on a scratch copy's saved data, and how a first session is read.

A Windows player keeps its saved data in two places under its company name (seeds.saves_company): its persistent
data folder (LocalLow\\<company, its dot an underscore>) and its PlayerPrefs (the registry key
HKCU\\Software\\<company>). Both are the save state here: a file of the folder by its path, a PlayerPrefs value as
`prefs/<key path>/<value name>` holding its registry type and data. Elsewhere (the checker's tests) a folder stands in
for both (`root`).

- put: a save state in place of the copy's (cleared first: seeds.forget_saves); take: the save state a play left,
  within SAVES_FILES and SAVES_BYTES; listed: what it holds.
- stage: "unreadable", each file overwritten with UNREADABLE's line repeated to its length (64 bytes at least) and
  each PlayerPrefs string (a binary value) with that line as long as it was; a number has no unreadable form and is
  left. "unwritable", the folder and its files read-only for the play (a deny entry for everyone's writes on each
  folder, each file read-only) and the PlayerPrefs key closed to writes (a deny entry for everyone's set-value and
  create-subkey); unlock puts them back."""

import json
import os
import stat
import subprocess
from pathlib import Path

from . import seeds

SESSIONS = 4  # the sessions a play's `continues` chain plays before it, at most
SAVE_STAGES = ("unreadable", "unwritable")
UNREADABLE = "an unreadable save"
SAVES_FILES = 200
SAVES_BYTES = 64 * 1024 * 1024
PREFS = "prefs/"  # a PlayerPrefs value's path in a save state
EVERYONE = "*S-1-1-0"  # the Everyone group's SID, as icacls names it on any Windows language
KEY_DENY = ("$k = 'HKCU:\\Software\\{company}'; if (Test-Path $k) {{ $a = Get-Acl $k; "
            "$s = New-Object System.Security.Principal.SecurityIdentifier('S-1-1-0'); "
            "$r = New-Object System.Security.AccessControl.RegistryAccessRule($s, 'SetValue,CreateSubKey', "
            "'ContainerInherit', 'None', 'Deny'); $a.{how}AccessRule($r) | Out-Null; Set-Acl $k $a }}")


def places(project, root=None):
    """(the copy's persistent data folder, its PlayerPrefs key under HKCU or None) on this machine; `root`: a folder
    that stands in for both (the tests')."""
    if root is not None:
        return Path(root), None
    company = seeds.saves_company(project)
    if os.name != "nt" or not seeds.SAVES.fullmatch(company):
        return None, None
    low, _ = seeds._saves_folders()
    return (Path(low) / company.replace(".", "_") if low else None), "Software\\" + company


def _files(folder):
    if folder is None or not Path(folder).is_dir():
        return []
    return sorted((p.relative_to(folder).as_posix(), p) for p in Path(folder).rglob("*")
                  if p.is_file() and not p.is_symlink())


def _values(key):
    """[(path, (type, data))] of every value under HKCU\\`key` (a PlayerPrefs key), its subkeys' too."""
    if key is None:
        return []
    import winreg

    found = []

    def walk(path):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                i = 0
                while True:
                    try:
                        name, data, kind = winreg.EnumValue(k, i)
                    except OSError:
                        break
                    under = path[len(key):].strip("\\").replace("\\", "/")
                    found.append(((under + "/" if under else "") + name, (kind, data)))
                    i += 1
                subs, j = [], 0
                while True:
                    try:
                        subs.append(winreg.EnumKey(k, j))
                    except OSError:
                        break
                    j += 1
        except OSError:
            return
        for sub in subs:
            walk(path + "\\" + sub)

    walk(key)
    return sorted(found)


def listed(project, root=None):
    """What the copy's saved data holds: its files' paths and its PlayerPrefs values (PREFS...), sorted."""
    folder, key = places(project, root)
    return ([p for p, _ in _files(folder)] + [PREFS + p for p, _ in _values(key)])[:SAVES_FILES]


def _encode(kind, data):
    return json.dumps([kind, data.hex() if isinstance(data, bytes) else data]).encode()


def take(project, root=None):
    """{path: bytes} of the copy's saved data ({} past SAVES_FILES or SAVES_BYTES)."""
    folder, key = places(project, root)
    found, total = {}, 0
    for relative, path in _files(folder):
        total += path.stat().st_size
        if len(found) >= SAVES_FILES or total > SAVES_BYTES:
            return {}
        found[relative] = path.read_bytes()
    for relative, (kind, data) in _values(key):
        found[PREFS + relative] = _encode(kind, data)
    return found


def put(project, saves, root=None):
    """The save state `saves` in place of the copy's own, which is cleared first."""
    folder, key = places(project, root)
    if folder is None:
        raise ValueError("this machine keeps no saved data the checker knows")
    if root is None:
        seeds.forget_saves(project)
    for relative, data in saves.items():
        parts = relative.split("/")
        if relative.startswith("/") or any(p in ("", ".", "..") for p in parts) or ":" in relative:
            raise ValueError(f"{relative} is no place of the game's saved data")
        if relative.startswith(PREFS) and key is not None:
            import winreg

            kind, value = json.loads(data)
            path = "\\".join([key, *parts[1:-1]])
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as k:
                winreg.SetValueEx(k, parts[-1], 0, kind, bytes.fromhex(value) if isinstance(value, str) and
                                  kind == winreg.REG_BINARY else value)
            continue
        target = Path(folder).joinpath(*parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def stage(project, how, root=None):
    """The saved data as a play's `saves` leaves it at its launch: the paths it acted on, sorted."""
    folder, key = places(project, root)
    if folder is None:
        raise ValueError("this machine keeps no saved data the checker knows")
    acted = listed(project, root)
    line = (UNREADABLE + "\n").encode()
    if how == "unreadable":
        for _, path in _files(folder):
            size = max(64, path.stat().st_size)
            path.write_bytes((line * (size // len(line) + 1))[:size])
        if key is not None:
            import winreg

            for relative, (kind, data) in _values(key):
                if kind == winreg.REG_BINARY:  # a PlayerPrefs string; a number has no unreadable form
                    *where, name = relative.split("/")
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "\\".join([key, *[w for w in where if w]]), 0,
                                        winreg.KEY_SET_VALUE) as k:
                        winreg.SetValueEx(k, name, 0, kind, (line * (len(data) // len(line) + 1))[:max(1, len(data))])
        return acted
    if how != "unwritable":
        raise ValueError(f"no stage {how}")
    Path(folder).mkdir(parents=True, exist_ok=True)
    for _, path in _files(folder):
        path.chmod(stat.S_IREAD)
    for path in [Path(folder), *(p for p in Path(folder).rglob("*") if p.is_dir() and not p.is_symlink())]:
        if os.name == "nt":
            subprocess.run(["icacls", str(path), "/deny", f"{EVERYONE}:(WD,AD)"], capture_output=True, check=True)
        else:
            path.chmod(stat.S_IREAD | stat.S_IEXEC)
    if key is not None:
        import winreg

        winreg.CreateKey(winreg.HKEY_CURRENT_USER, key).Close()
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                        KEY_DENY.format(company=key.split("\\", 1)[1], how="Add")], capture_output=True, check=True)
    return acted


def unlock(project, root=None):
    """The saved data writable again after an unwritable play."""
    folder, key = places(project, root)
    if key is not None:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                        KEY_DENY.format(company=key.split("\\", 1)[1], how="RemoveAll")], capture_output=True,
                       check=False)
    if folder is None or not Path(folder).is_dir():
        return
    for path in [Path(folder), *(p for p in Path(folder).rglob("*") if p.is_dir() and not p.is_symlink())]:
        if os.name == "nt":
            subprocess.run(["icacls", str(path), "/remove:d", EVERYONE], capture_output=True, check=False)
        else:
            path.chmod(stat.S_IRWXU)
    for _, path in _files(folder):
        path.chmod(stat.S_IREAD | stat.S_IWRITE)


def session_chain(plays, name):
    """The task plays task play `name` continues, the first session first ([] when it continues none)."""
    chain, seen, cur = [], {name}, plays[name]
    while cur.get("continues") and cur["continues"] in plays and cur["continues"] not in seen:
        cur = plays[cur["continues"]]
        seen.add(cur["name"])
        chain.insert(0, cur)
    return chain[-SESSIONS:]


def killed_at_end(played):
    """Whether the probe recorded a scheduled kill and the process exited."""
    return ((played.probe or {}).get("ended") == "killed" and not played.timed_out
            and played.exit_code in (0, -9, 137))


def clean(played):
    """Whether a first session ended cleanly: it ran its time out, or the game quit by its own action (the probe ended
    at the game's shutdown, exit 0, not timed out), so whatever the game saves when it quits ran."""
    ended = (played.probe or {}).get("ended")
    if getattr(played, "ends", None) == "killed":
        return killed_at_end(played)
    return ended == "time" or (ended == "shutdown" and played.exit_code == 0 and not played.timed_out)


def ended_text(played):
    if played.timed_out:
        return "the game was still running at the play's time limit"
    if played.probe is None:
        return f"the play wrote no probe file (exit {played.exit_code})"
    return f"the play ended: {played.probe.get('ended')}, exit {played.exit_code}"
