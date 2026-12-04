# Unity task verifier: engineering contract

The task verifier of unity-game-factory: the checker (`tools/task-check.py`, `tools/task-try.py`,
`tools/task_check/*.py`), the validator (`tools/validate-game.py`), the task schema
(`docs/schemas/game-task.schema.json`) and the probe, the Unity package `tools/task_check/TaskProbe/` that the checker
adds to its copy of a game. A change to any of them is checked against this file. It holds the terms and units
(section 1), the task format and the rules beyond the schema (section 2), how the probe reads each measure (section 3),
the plays and inputs (section 4), the files the probe and the checker exchange (section 5) and the probe package
(section 6).

The users' documents describe the same behaviour for their readers and must agree with this file:
`docs/task-probes.md` (what each measure means, for a task's author), `docs/task-check.md` and `docs/task-try.md`. What
a field means is there; this file holds what an implementer needs beyond it.

## 1. Terms and units

| Term | Meaning |
|---|---|
| object | a GameObject. Its **parts** are the components of itself and its descendants |
| player | the first object the task's `player` select matches (when it matches nothing there is no player: no fallback), else the first in hierarchy order (section 3) of the active objects tagged `Player` (`GameObject.FindGameObjectsWithTag`), else of those with a `PlayerInput`, else of those with a `CharacterController` (`FindObjectsByType`), so the same one in every play; else the root of the player camera (next row); looked up again before the game's scripts, after their Updates and after their LateUpdates (`Probe.Stamp`, `Probe.FindPlayer`) |
| player camera | `Camera.main` (an enabled camera tagged MainCamera), else the enabled camera of highest depth that renders to the screen (no target texture), of several at that depth the first in hierarchy order (`Probe.View`, looked up once a pass) |
| scene | the scene a play opens and the player's arguments: `play_scene` (`Assets/Scenes/X.unity`) and `play_args` (`["-scenario", "2"]`) |
| component | a C# type, by its name (`Projectile`, `MeshRenderer`) or full name (`MyGame.Projectile`). An object select's `component` (a component on the object itself), a `has`, a components, pieces or widgets select, `spawns`, a widget click and a Part match the type, its base types and its interfaces (an interface: the components that implement it), and a short name two types share means both; a name no component can be of matches nothing and says so once (`<kind> <id>: no component type <name>`) |
| widget | a uGUI component's object or a UI Toolkit element |
| units | m and m/s (Unity units); every default and limit is in them: a near's radius up to 100,000 m (its `y_min`/`y_max` within +-100,000), a teleport's `distance` and a camera point's `forward` up to 1000 m, a line's radius up to 100 m |
| axes and angles | Y up. `yaw`, `pitch`, `roll` are the euler Y, X and Z angles of the world rotation (`transform.eulerAngles`; the Inspector shows a child's local rotation), normalised to (-180, 180]; a positive `pitch` looks down |
| `xz`, `y_min`/`y_max`/`y_relative` | a ground measure's point on the horizontal plane; a near's band of heights, `y_relative` making it relative to the point's height |
| player build | Windows x64, Mono, non-development, of the scratch copy (section 5) |
| play | the built player, windowed 960x540, started by the checker on a Windows desktop of its own (`desk.py`): nothing on the user's screen, no keyboard or cursor taken, the game counts itself focused throughout, the frame identical to a normal window's. Only a player started by hand on the user's own desktop has its window moved off every screen and never activated, by the probe (`Window.cs`) |
| engine | Unity 6.3 LTS: `ProjectSettings/ProjectVersion.txt` `m_EditorVersion: 6000.3.*`, any patch; task `"engine": "unity-6000.3"`. A project is opened with the machine's 6000.3 editor at or above its patch, never an older one (section 5, "The editor a copy is opened with") |
| machine | `UGF_ROOT`, `ugfroot` (`machine/lib/ugfroot.py`: `root()`, `unity_editor(project, at_least)` for the Unity.exe that opens a project: the patch its `ProjectVersion.txt` names, else the newest installed 6000.3 one above it, `check_free(path, what)`), `unity-heavy.ps1` (`machine/tools/`, run as `<root>\tools\unity-heavy.ps1`), `UGF_NO_RECORDING` (the task try sets it for its agent, and `GF_NO_RECORDING`, which another factory's recording hooks on the same machine read; this factory's hooks skip on either) |

Forward vector from a camera row: `[cos(pitch) * sin(yaw), -sin(pitch), cos(pitch) * cos(yaw)]` (degrees in; the
probe's own `{"camera": true}` point uses the camera's `transform.forward`, the same direction). "Height" is `y`
(index 2 of a `[t, x, y, z]` row).

## 2. The task format (`game-task/1`)

The task format is `docs/schemas/game-task.schema.json`. This section gives what of it an implementer needs beside the
code, the validator's rules beyond the schema (`tools/validate-game.py`: `probe_errors`, `task_semantic_errors`, the
repo checks) and the task check's own rules (`verdict.py`, `probes.py`).

The task:

- `engine`: const and default `"unity-6000.3"`.
- `play_scene` (string or null; `^Assets/[A-Za-z0-9_ /.()-]+\.unity$`, at most 300 characters) and `play_args` (at most
  16 strings; default `[]`).
- `player` (optional): an object select that names the player object (section 1) for every play of the task. It stays
  in the agent's half of a split task (`tools/split-tasks.py`: it names an object; it isn't an answer).
- Every check names its `kind`: required, with no default, since a check that gave only its `name` would fit several
  shapes at once (`build`, `boot`, `package`).

Plays and inputs:

- A task play: `name`, `seconds`, `every`, `inputs`, `scene` and `args`. `scene` and `args` have no default: a play's
  own key, when it is there, takes the place of the task's `play_scene` / `play_args` for that play (`"scene": null`
  opens the project's first build scene).
- Play arguments (`play_args`, a play's `args`): each `^-?[A-Za-z0-9_.:=,/-]{1,60}$`, at most 16. An element starting
  with one dash or more and a letter is a flag, anything else a value (`["-scenario", "2"]`). The validator refuses, in
  both, the flags the checker sets itself (the window, the log, the probe's own) and those that would undo them
  (`DENIED_PLAY_ARGS`, `DENIED_PLAY_PREFIXES`; case-insensitive, written with one dash or more: `-quit`, `--quit`; the
  name before any `=`; a word without a dash is a value, never refused): `batchmode`, `nographics`, `quit`, `logfile`,
  `nolog`, `projectpath`, `executemethod`, `popupwindow`, `monitor`, `parentHWND`, `single-instance`, `window-mode`, and
  any flag starting with `screen-`, `force-` or `taskprobe`. `-nolog` would undo the checker's `-logFile` (`play.log` is
  where a crash, a `log` measure and `log_absent` are read) and `-window-mode` its windowed 960x540; no game needs
  either as a play argument, so refusing them costs nothing.
- Inputs (section 4): `key` (key and axis rows) is an Input System control path,
  `^<(Keyboard|Mouse|Gamepad)>/[A-Za-z0-9/]{1,40}$`; a widget click's `widget` is a wildcard on a name, a type name, or a
  button's caption as shown (1 to 120 characters, no control characters, no space at either end); `teleport_to`'s `distance` defaults to 2 m.

Selects and points:

- `component` in every select (object select, `has`, components, pieces, widgets) and in `spawns`: a C# type's name or
  full name, `^[A-Za-z_][A-Za-z0-9_]{0,120}(\.[A-Za-z_][A-Za-z0-9_]{0,120}){0,8}$` (what it matches: section 1).
- Object select (`Select`): `component`, `tag`, `layer` (a layer, by name, `^[A-Za-z0-9_. -]{1,80}$`), `name` (a
  wildcard on the GameObject's whole name), `near`, `has`, `player` (true: the player object; false: anything but
  it), `where` (1 to 4 conditions, `{"prop": "Foe.dead", "op": "==", "value": false}`: a `prop:` path, one of `>`, `>=`,
  `<`, `<=`, `==`, `!=`, and a number, a boolean or a string; every one must hold), `inactive` (true lets inactive objects match; by default only objects active in the
  hierarchy). `has`: `component`, `lit`, `visible`, `near`, `simulating`
  (at least one key; `lit`, `visible`, `simulating` only `true`). Whether a part can move is `simulating` (a
  non-kinematic Rigidbody can always move); a built player keeps no Static flag (`GameObject.isStatic` reads false
  there for an object saved static: measured).
- Component select: `component` or `effect` or both, `name` (a wildcard on its object's name), `owner` (an object
  select), `near`, `mesh`, `visible`, `inactive`.
- Widget select: `component`, `name`, `text` (a regular expression on its text), `visible` (absent or true: only
  the widgets on screen; false: on screen or not. The checker writes `"visible": false` into the query of a measure
  of the `visible` field whose select doesn't say: `probes.needs`).
- UI select: `kind` (`text`, `box`, `image`), `text`, `rect`.
- Audio select: `sound` (a wildcard on the AudioClip's name), `sound_class` (a wildcard on the name of the
  AudioMixerGroup the source outputs to), `owner`, `near`. Piece select: `component`, `name`, `mesh`, `owner`, `near`.
- A name a wildcard reads (`name`, `mesh`, `sound`, `sound_class`) may hold parentheses: `^[A-Za-z0-9_.*?() -]{1,120}$`
  (`Coin(Clone)`, `Lamp (1)`).
- Points: `{"xyz": [x, y, z]}`, `{"player": true, "offset": [x, y, z]}`, `{"camera": true, "forward": m}`,
  `{"object": <object select>, "offset": [x, y, z]}`. `near`: `{"point", "radius", "y_min", "y_max", "y_relative"}`.

Measures:

- Probe kinds: `player`, `objects`, `camera`, `components`, `widgets`, `light`, `grading`, `spawns`, `log`, `asset`,
  `trace`, `pieces`, `screen`, `audio`, `ground`, `ui`, `drawn`, `render`, `world`.
- `objects` fields (the schema lists them) include `active`, `clip`, `anim:<Parameter>` (an Animator parameter),
  `frozen` and `damage_taken`.
  Bone, Part and Animator parameter names may hold spaces, dots, colons, parentheses and hyphens, as Unity and the tools
  that make models name them (`[A-Za-z0-9_][A-Za-z0-9_ .:()-]{0,63}`: `mixamorig:Hips`, `Lamp (1)`, Blender's `Cube.001`
  and `hand.L`); a `bone:`'s component is a plain type name, so `bone:Animator.hand.L.y` splits at its first and its
  last dot.
- `components` fields include `prop:<path>` (on the component itself); the measure takes `match` (a `prop:` string).
- The schema lists every kind's fields: `widgets` has `value`, `interactable` and `covered` among them, `camera`
  `player_on_screen`, `pieces` `objects`, `audio` `level` and the started fields (`started`, `started_audible`,
  `sounds`, `repeats`); a `ground` measure reads at a point `xz` or over a `box`.
- `grading`: `post:<Component>.<parameter>` and `post:<Component>.<parameter>.<channel>`
  (`^post:[A-Za-z_][A-Za-z0-9_]{0,63}\.[A-Za-z_][A-Za-z0-9_]{0,63}(\.[rgbaxyzw])?$`): a URP volume parameter belongs to
  its component.
- `spawns`: `{"probe": "spawns", "component": "<type>", "field": "spawned|destroyed"}`.
- `asset`: one of `asset` (`^(Assets|Packages)/[A-Za-z0-9_][A-Za-z0-9_ /.()@-]{0,299}$`), `scene`
  (`^Assets/[A-Za-z0-9_ /.()-]+\.unity$`) and `prefab` (`^(Assets|Packages)/[A-Za-z0-9_ /.()-]+\.prefab$`; these two
  at most 300 characters). Fields: `count`, `material_default`, `mesh_collision`, `material:<property>` (with a channel
  or `.name` after it), `material:keyword:<NAME>`, `prop:<path>`, `import:<path>`, `shader:<Property>` (with a channel
  `.r`-`.a` or `.x`-`.w`, or `.name`) and `keyword:<NAME>`.

The validator's rules beyond the schema include (`probe_errors`, `task_semantic_errors`, `task_warnings`):

- an asset measure reads exactly one of `asset`, `scene`, `prefab`, and that one's fields (`prop:`, `import:`,
  `shader:`, `keyword:` of one asset; `count`, `material_default`, `material:`, `mesh_collision`, `prop:` of a scene's
  or prefab's objects); its select takes no `player` and no `near` around the player or the camera, since a scene as
  saved has neither, and no `has`;
- a screen rect has x0 < x1 and y0 < y1; a player measure's `dist` has its `to`; a measure sets `to_angle` or
  `to_axis`, not both, and `window` or `at`, not both;
- an event (a measure's `since`, a shot's `when`: `event_errors`) reads a measure the probe samples (never `log`,
  `asset`, `trace` or `seen`, nor audio `sounds` or `repeats`), with no `window`, `at`, `agg` or `since` of its own,
  under every rule of a measure, its `expect` a literal value; a shot's `when` reads only what the probe reads itself
  every frame: `ui` `count` or `text` (no select `rect`), `widgets` `count` or `visible`, `objects` `count`, `x`, `y`,
  `z`, `active`, `hidden` or a `prop:` member, with no `to_angle` or `to_axis`;
- every regular expression of a measure compiles (`match`, a log's `pattern`, a select's `text`), so none can stop the
  task check;
- the task's `player` select names no `player` and no point on the player (it says which object the player is);
- a project path (an asset measure's `asset`, `scene` or `prefab`, the task's `play_scene`, a task play's `scene`) has
  no `.` or `..` part and no empty one (`dotted`: `<path> has a "." or ".." part: name the file by its own path under
  Assets/ or Packages/`, `<path> has an empty part ("//", or a "/" at its end): name the file by its own path under
  Assets/ or Packages/`), so a task names no file outside `Assets/` and `Packages/` (the editor pass and the build
  refuse such a path too: `AssetPass.InProject`);
- a warning, never an error, when a `teleport_to`, an object point or an `"of": "first"` measure takes its one object
  by a wildcard name and nothing else: a spawner, a pool or a parent named like the things fits too (the sample game's
  `teleport_to` `Coin*` went to `CoinSpawner`).

Fields whose threshold is never a literal (calibrated or relative to the start only; `NEVER_LITERAL`,
`PIECE_TRIANGLES`): components `intensity`, `extent_*`, `bounds_change`, `pose_change`, `glow`, `spin`; objects
`spin`, `spread`, `bounds_change`, `pose_change`, `glow`; pieces `triangles`, `visible_triangles`; `screen` (all);
audio `volume`, `max_volume`, `level`; ground `range`; drawn everything but `drawn`.

The task check's own rules, each closing a case that would otherwise read wrongly:

- a still-works probe is excused only when its start play has no samples ("no samples in the window": the play
  crashed, ended early or wrote no probe file); one that finds nothing to measure in a start that ran counts against
  the task (excusing any "measured nothing" would hide a broken still-works probe) (`verdict.verdict`);
- every probe needs a threshold, a required one or not and still-works ones too: an uncalibrated one is a reason,
  "<name> has no threshold: <detail>" (a required one's reference row already says "reference fails <name>:
  uncalibrated: ..."), since no solution could pass it and the grader's grade of a task fails whole on one
  (`verdict.verdict`; a still-works probe relative to a start that measured nothing has none either, and a crash
  excuses its failing at the start, not its missing threshold);
- the reference passes every required check the checker runs, `log_absent`, `file_exists` and `package` too (a
  `package` check fails closed on every side, `check.NO_PACKAGE`, as the grader has no package step for a Unity
  game); only checks that aren't required are notes (`verdict.verdict`);
- a probe of a task play whose play missed an input (`inputs_missed`, kind `shot` aside: `probes.missed`; a click
  or tap on a control something is drawn over, and a shot whose event never came, are missed inputs whatever the
  click's marks) fails, "the play's input did not land: ..."; when the reference's play of it missed one too, or the
  probe is calibrated and the reference's play missed one, it is "task error: ..." (`check.Grade.landing`,
  `reference_unlanded`), as the grader reads a play; only the plays a side already made are read, none is played
  for it;
- a required judge decides on the writer's blind scores of its saved shots (`judges.kept`, `judges.decide`): unscored,
  or a reference that fails it, or a start that passes a required item (fails it, for a judge in `still_works`; for a
  judge whose keys are marked, `judges.marked`, a start that passes a required `asked_` item or fails a required
  `keep_` item), keeps
  the task from VALID; a side's scores stand while its pictures' sha256 (`pictures.json`) are the same;
- a row the checker couldn't make (`the checker failed (...)`) makes the task an ERROR, no verdict
  (`verdict.failures`, `check.check_task`);
- a calibrated threshold anchored on the reference alone (the start measured nothing) needs a reference other than 0:
  a share of 0 is no margin, so the probe is uncalibrated, "<name>: the start measured nothing (<why>) and the
  reference measured 0, so there is no threshold" (`verdict.make_threshold`);
- "no value in the window (nothing it selects was measured); the probe said: <error>" quotes only an error about that
  measure's own query (a `query_errors` line starting `<kind> <id>:`, `<kind> <id> (` or `<kind>: `), never another
  query's, but for a measure read off a render (`drawn`; an object's or a component's `lit` and `glow`), which also
  quotes the renderer's own `rendering: ...` line, and for `lit` and `glow` then a light source's own render line
  (`lit/glow: <ExceptionType> in a render (...)`) (`probes._own_errors`);
- a sample without the player (a `[t]` track row) or without a camera row has no value for the player's and the
  camera's own fields, so a play that ran but never found them fails "no value in the window", not "no samples"
  (dropping those rows would let the still-works excuse above cover a broken `player` select) (`probes.series`);
- a look cut from the reference's boot keeps its samples up to its seconds + 0.5, where a look of its own stops
  sampling, so `"at": "end"` and a measure without a window read the same span on both sides (`check.first_seconds`,
  `check.OVERRUN`).

A `file_exists` glob leaves out Unity's generated folders (`Library`, `Temp`, `Obj`, `Logs`, `Build`, `Builds`,
`UserSettings`, `.git`, `.vs`; `check.SKIP`).

## 3. Measures

What each field means, for a task's author, is `docs/task-probes.md` section 2, and this section doesn't repeat it.
It says, kind by kind, where the probe reads the measure (the class, its constants), what it writes for the logs
beyond the fields, and what was measured. The reduction (`since`, `window`, `at`, `agg`, `of`, `match`, `to_angle`,
`to_axis`; every match counted past the 200 rows through the sample's `total` and `full`) is the checker's
(`probes.py`).

A measure's `since` (probe 1.5.0) is read by the checker alone: the play samples its event's measure with its own
(`probes.all_needs`, at the play's `every`), and the event's time is the first sample whose value, reduced as that
measure is (`series`), meets its `expect` (`probes.event_time`; no later than `within` s of play time when it says).
The measure's `window` and `at` then count from that time, `at` `"end"` takes the last sample only when it is not
before it, and with neither the samples from it on are read (`probes.pick`). When no sample meets it the measure has
no value, `its event never happened (its <probe> <field> never read <op> <value>[ in the play's first <within> s])`.
The event is known to the play's sampling: a play of fast events samples every 0.1 s.

- **Selects and rows** (`Find`, `Reflect`, `RowSet`). Matches come in hierarchy order, as the Hierarchy window lists a
  playing game (`Find.SortByHierarchy`): the scenes in the order they were loaded (SceneManager's list), the
  DontDestroyOnLoad scene last; in a scene, its roots in the player's own root list (`Scene.GetRootGameObjects`, neither
  the editor's Hierarchy order nor the order they were made in; a built player reports every root's sibling index as 0),
  then sibling indices; several components of one object in the Inspector's order. The lists are read once a pass
  (`Probe.Stamp`), and a root made during the pass (by a click's handler, a getter) is placed by its scene's root list
  read again, never tied with another new root (`Find.RootIndex`), so the order is the same in every play of one build.
  An object select's `component` is a component on the object itself (`Reflect.ComponentNamed(go, name, false)`); a
  `has` takes the components of the object and of its descendants active in the hierarchy (any descendant with
  `inactive`), its Transform among them and the probe's own never, and tests `lit` last, since it may render
  (`Find.Carries`). A tag is looked up once (`TagHandle`): one the project doesn't define matches nothing and writes
  nothing into the game's log. Points nest as deep as `Find.MaxDepth` (3: two object selects inside a select's points,
  the second without a point of its own); a point tries its forms in this order: `xyz`, `player`, `camera`, `object`.
  Every match is read; `RowSet` keeps the first 200 as rows and, when more
  matched, writes `total` and `full`, an entry for every field asked for, in the order asked. A select that matches
  nothing writes an empty `rows` (no `total`, no error): the checker reads a `count` of 0 and no value for any other
  field. Every row has `name` and `class`, for the logs: an object row's `class` is its first MonoBehaviour's type, else
  its first Behaviour or Renderer, else its first other component (Transform, MeshFilter and the probe's own aside),
  else `GameObject` (`ObjectRead.ClassOf`); a component row's `class` is its type, and its `name` and `owner` are both
  its object's name (a Unity component has no name of its own). A field with no value is left out of its row. Every
  trace the probe casts (the camera's, the light's wall checks, the ground's) uses `Physics.DefaultRaycastLayers` and
  ignores triggers, so the Ignore Raycast layer never blocks one.
- **player**, **camera**: the checker computes every field but two from the track rows `[t, x, y, z]` (the player's
  transform position, its pivot; `[t]` without a player) and the camera rows `[t, x, y, z, pitch, yaw, fov]` of the
  player camera (section 1) the probe writes every sample (`probes.series`; a camera row against the track row nearest
  in time). `fov` is the vertical field of view, 0 for an orthographic camera. A player `dist` to an `{"object": ...}`
  point reads an `objects` query of that select's `x`, `y`, `z`. `occluded` and `player_on_screen` come from a `camera`
  query (`CameraQuery`; its value repeats the row's fields): a `Physics.RaycastAll` from the camera to the player's
  centre, the player's colliders and those under
  the camera skipped; the centre's viewport point inside 0-1, in front of the camera. The player's centre is the bounds
  centre of its enabled colliders that aren't triggers (its descendants' too), else of its drawn renderers, else its
  position (`Find.Centre`).
- **objects** (`ObjectsQuery`, `ObjectRead`):
  - the parts (`ObjectRead.Parts`): the renderers of the object and its descendants, inactive ones included, that draw
    a shape and have something to draw (a MeshRenderer whose mesh has vertices, a SkinnedMeshRenderer with a mesh, a
    SpriteRenderer with a sprite, and any other renderer but an effect's: a LineRenderer, a TilemapRenderer, a
    SpriteShapeRenderer); effects (particle systems, trails, visual effects) and sprite masks are no parts. `spin`,
    `changed`, `bounds_change`, `pose_change`, `lit` and `glow` read every part; `extent_*` and `spread` the drawn ones
    (`Find.Drawn`: enabled, active in the hierarchy, not `forceRenderingOff`) with non-empty bounds (an object with
    none writes no `extent_*`; the reading takes a matched object's or component's missing extent as 0,
    `probes.field_of`) (lower LODs count:
    task-probes.md 2.4). `spread` counts each part by its bounds centre, and a skinned mesh whose bones carry two
    Rigidbodies or more (a ragdoll) by each body's place;
  - `speed`: the first velocity source the object has (`ObjectRead.OwnVelocity`: a non-kinematic Rigidbody's
    `linearVelocity`, a Dynamic, simulated Rigidbody2D's, an enabled NavMeshAgent's on its NavMesh), else its
    displacement since the query's previous sample over the game time between them, a wait's frames counted
    (`Places`). An enabled CharacterController's `velocity` is its last `Move`'s, kept once the game stops calling
    `Move`, so (probe 1.8.0) a CharacterController's speed is its displacement too, its `velocity` read only on a
    first sample, which has no previous place: a character that stopped reads 0;
  - `spin`: `Spins` follows each transform a sample read, frame by frame until the next sample (`Quaternion.Angle`
    between frames, summed), so a part turning many times a second still reads; a first sample has a non-kinematic
    Rigidbody's or a Dynamic Rigidbody2D's angular velocity, or no value;
  - `changed`, `bounds_change`, `pose_change`: `Changes`, each part against the first sample it was seen in, with
    thresholds of `Changes.Bounds` 0.01 m and `Changes.Pose` 0.05 m;
  - `prop:` (`Reflect.Prop`, `Reflect.ReadPath`): instance fields and properties, public or not, along the class
    hierarchy (no statics, no indexers); `[i]` an element; a dictionary's entry by its key; a vector's `.x` and a
    colour's `.r` by their own member names (no aliases at run time; the editor pass has them). A path that doesn't
    resolve on the named component is tried on the GameObject, then on its Transform; `prop:<Component>` alone is 1
    when the object has one, no value when not. A step through a getter that would instantiate (`Renderer.material`
    and `materials`, `MeshFilter.mesh`, `Collider.material`, TextMeshPro's `fontMaterial` and `fontMaterials`) reads
    its shared twin, so a read never gives the component a copy of its own; a path of more than 16 steps reads
    nothing (`Reflect.MaxSteps`). The value as the checker takes it (`Reflect.Plain`): numbers and bools as numbers,
    an enum its value, an object reference 1 when set and 0 when not, a string, an array, list, set or dictionary
    its count; anything else (a vector or colour without its part) no value;
  - `bone:<Component>.<Bone>.x|y|z` (`ObjectRead.Bone`): a SkinnedMeshRenderer's bone of that name, else an
    Animator's human bone (a `HumanBodyBones` name, any case), else a descendant transform of that name under the
    component, then under the object;
  - a **Part** (`rel_yaw:`, `world_yaw:`/`world_pitch:`/`world_roll:`, `forward:`): `Reflect.Part`, a transform in the
    object (itself and inactive ones included) of exactly that name, else the object in it that carries a component of
    that type name. A Light shines along its forward;
  - `anim:<Parameter>` and `clip`: the object's first Animator on an active object (`GetComponentInChildren`), when it
    is enabled and has a controller, else no value (`ObjectRead.AnimParameter`, `ObjectRead.Clip`); `clip` is the
    heaviest clip on layer 0 (`GetCurrentAnimatorClipInfo(0)`). An AI's state is read with `anim:` or a `prop:` of the
    component that holds it;
  - `where` (`WhereSel`): each path read as the `prop:` field of that path (`Reflect.Prop`); a number or a boolean (1
    or 0) compared as numbers (`==` and `!=` within one millionth), a string with a string and only by `==` and `!=`;
    an object on which the path doesn't resolve matches nothing, whatever the op. `"player": false` leaves the player
    object out (its children stay);
  - `frozen` (`Stills`, s): the longest short stop of the object that ended since the previous sample. The objects a
    sample read are followed every frame until the next: one holds still in a frame when it moved under 1 mm, turned
    under 0.05 degrees and none of its points (its skinned meshes' bones and its parts' transforms, in its own space,
    as they were when it was first followed: one destroyed since is skipped, a child made since is none of them)
    moved 1 mm; a run of still frames counts when frames of motion came before and after it and it lasted 0.5 s at
    most, and is told in the sample after it ended. No value the first sample the object is seen in;
  - `damage_taken`: what the object's `TakeDamage` returned for the play's `damage` stages, summed (`Stages.DamageTaken`;
    no value for an object no stage struck);
  - measured: a whole-scene sample of 3000 objects takes about 20 ms.
- **components** (`ComponentsQuery`): with `component`, the components whose type, a base type or an interface has that
  name (`Find.Components`: `FindObjectsByType` of each type of that name, of each component type that implements an
  interface, `Reflect.ComponentsImplementing`, then `Reflect.IsA`); with `effect` alone, of every effect type the build
  has (`Effects.Types`: ParticleSystem, TrailRenderer, VisualEffect, DecalProjector; the last two by reflection, so the
  probe needs neither package), `effect: true` keeping the live ones (`Effects.Live`). A field reads the component as
  an object's reads one part: `extent_*` a Renderer's, Collider's or Collider2D's world bounds (none for any other
  component); `simulating` the
  Rigidbody or Rigidbody2D it is or is attached to (`Find.Simulates`); `changed`, `bounds_change`, `pose_change` a
  Renderer; `intensity` and `on` a
  Light (`Find.LightOn`, the `light` probe's test); `active` adds a ParticleSystem's playing or holding particles
  (`Effects.Live`) and an AudioSource's `isPlaying`.
- **lit, glow** (`Glow`, `DrawnRender.Glow`):
  - the sources: a Light that is on (`Find.LightOn`); a drawn part (the objects' parts above); a live effect with a
    drawn renderer (`Effects.Live`: a particle system playing or holding particles, a TrailRenderer drawing points, a
    VisualEffect holding particles; a decal is no source). A Light's glow is its intensity in Unity's own units times
    its colour's luminance (Rec. 709, linear), times its temperature's colour when the project
    (`GraphicsSettings.lightsUseColorTemperature`) and the Light use it (`Find.LightColour`);
  - a mesh (MeshRenderer, SkinnedMeshRenderer) is read from its material properties when every material's shader has an
    interface the probe knows, decided by the shader alone, never by its values (`Glow.FaceOf`), and no texture is on
    the property read: unlit (a name containing `unlit` in any case, with
    `_BaseColor` or `_Color`, its texture `_BaseMap` or `_MainTex`) or emissive (`_EmissionColor` and a declared
    `_EMISSION` keyword: the emission colour when the keyword is enabled, its texture `_EmissionMap`), and no
    MaterialPropertyBlock sets that colour or texture. A Shader Graph (a shader named `Shader Graphs/...`, or tagged
    `ShaderGraphShader`) has neither, whatever its properties. In a linear project a material's colour is made linear
    unless its shader marks the property `[HDR]` (`Shader.GetPropertyFlags`; URP Lit's `_EmissionColor`), which Unity
    hands to the shader as the material holds it (`Glow.ColourOf`). A MaterialPropertyBlock (the slot's, then the
    renderer's) that sets the colour or texture read makes the mesh read as rendered: its value may have been set as a
    colour, which the shader gets made linear, or as a vector, which it gets as it is, and the block tells neither
    apart; past the budget its bound is the larger of the two. The brightest material counts over the renderer's whole
    box: lit above a luminance of 0.01 (`Glow.Floor`), glow that luminance times a quarter of the
    surface of the box a glow render frames (`DrawnRender.LocalBox`: its local bounds turned and scaled with it, a
    skinned mesh's in its root bone's frame; m2);
  - a mesh with a texture or a property block's value on the property read (unless its colours alone are at or under the
    floor: dark) or with another shader, any other part (a sprite, a line: what it draws is its own, not its
    material's), and every live effect: as rendered (`DrawnRender.Glow`, the `drawn` render below): the renderer
    alone with every Light off and a black ambient, from the four corners of a tetrahedron in its
    own frame (a mesh's local box turned and scaled with it, a skinned mesh's in its root bone's frame, anything else's
    world box), orthographic, 128 x 128, HDR. Lit when its brightest pixel's luminance is above 0.01; glow the views'
    luminance x pixel area summed, over the area of the box they see, times a quarter of the box's surface. At most 64
    such renders a pass across every query (`DrawnRender.GlowBudget`; a pass is `Probe.Stamp`'s: the inputs before the
    game's scripts and the samples after them each have their own), each renderer once a pass, none on the UI layer;
    past that a mesh whose materials have the interface reads the bound they give (a texture taken as white), anything
    else no value that sample;
  - a row with `lit` or `glow` carries `glow_sources` (the kinds lit: `light`, `emissive`, `unlit`, `effect`) and
    `glow_read` (`props`, `render`, `bound`, or `unread`: no way to read one);
  - measured: about 2.5 ms a glow render, 4 to 5 ms in a scene of 4,000 renderers.
- **widgets** (`WidgetsQuery`, `UiScan`): uGUI (`UnityEngine.UI` Graphics and Selectables,
  TextMeshPro) on every canvas of the loaded scenes, world-space ones included (their rect projected through the player
  camera), and every element of every `UIDocument`'s panel (UI Toolkit), the parts a control builds inside itself too.
  One row per GameObject or element: `class` the matched component's type, else the object's Selectable, else its text
  or graphic (an element: its type). `component` matches a uGUI object as an object select does (a component on the
  object itself, `Reflect.ComponentNamed`) and a UI Toolkit element by its type (`Reflect.IsA`), so `Button` takes uGUI
  and UI Toolkit buttons alike; with a `name`, a component on an object above or an element above matches too (the row
  keeps its own class), and a `name` with no `component` also finds an object
  of a canvas with neither a graphic nor a selectable (class `RectTransform`); an unnamed UI Toolkit element (a
  control's own parts too) is named by its type in its row and in a `name` select (`UiScan.Widgets`). A rect is in
  viewport fractions, y down from the top, whatever render mode or panel scale placed it. `visible` (`UiScan.UguiShown`,
  `UitkVisible`) is the widget's state: active, every Canvas up the chain enabled, the widget's own graphic enabled,
  the CanvasGroups' alpha above 0.004 (`UiScan.AlphaFloor`), on a canvas drawn on the screen (not an overlay canvas on
  another display, nor a camera canvas whose camera is off or renders into a texture or on another display), inside
  the frame, and not clipped: at least partly inside the rectangle of every enabled `RectMask2D` and every enabled
  `Mask` (its graphic's rectangle; the shape its image cuts isn't read) on an object above it, up to a Canvas that
  overrides sorting, which uGUI doesn't mask by a mask above it (`UiScan.Within`); for a UI Toolkit element,
  displayed all the way up, its own resolved visibility visible, of an opacity above 0.004 down the tree, in a panel
  drawn on the screen (a panel drawn into a texture gives no rectangle), inside the frame, and at least partly inside
  the `worldBound` of every element above it that clips (`UiScan.UitkClips`: UI Toolkit's own internal
  `VisualElement.ShouldClip`, an overflow other than visible with its clipping not turned off, as a ScrollView's
  viewport; a Unity without that method clips nothing, and `probe.log` says so once). A widget is visible only when
  it and every parent show it, so an item scrolled out of a scroll area's view is not visible while it lies inside the
  screen (probe 1.4.0) until something scrolls it into view. Its colour, its size and its Selectable's enabled flag
  don't count. `covered` (probe 1.5.0, `UiScan.CoverField`): 1 when a pointer at the centre of the widget's visible
  part (its rectangle within the frame and every mask above it) reaches something else first and the widget further
  down, 0 when it reaches the widget or something under it; no value when the widget isn't visible, when a uGUI
  widget's scene has no EventSystem, when nothing is hit there, or when the widget itself takes no pointer there
  (`UiScan.UguiCover`: `EventSystem.RaycastAll`, the UI module's own raycasters; `UitkCover`: its panel's
  `IPanel.PickAll`, that panel only). On screen (`ui` below,
  `UiScan.UguiDrawn`) means drawn: visible so on a screen-space canvas (so not wholly outside an enabled Mask, nor a
  UI Toolkit element outside one that clips), and also the graphic's colour and CanvasRenderer alpha above 0.004
  with the CanvasGroups', not culled by a RectMask2D, and of some size. How text is read: task-probes.md 2.6.
- **ui** (`UiQuery`, `UiScan`, `UiOcr`): the elements on
  screen in the frame drawn right after the sample (`FrameNeed`: the sample is completed once that frame is drawn; one
  whose frame never came has no `rows` key). uGUI graphics on screen-space canvases (Overlay or Camera; text: `Text`,
  `TMP_Text`; image: an `Image` with a sprite or a `RawImage` with a texture; box: any other drawn graphic) and UI
  Toolkit elements of screen panels (text: a `TextElement` with text; image: an `Image` element's image or a background
  image; box: a background colour or a border); what isn't an element: task-probes.md 2.18. Rows carry `source`
  (`ugui`, `uitk`, `ocr`) and `kind` (`text`, `box`, `image`): what `GL`, `OnGUI` or a mesh draws is no element. A
  select of text in a rect also reads the frame's pixels inside the rect (`UiOcr`, a reader of glyphs; only such a
  query has the frame read back): each line it reads for sure, where no element already reads text, joins
  as a `text` row of source `ocr`, named `ScreenText`. This is the only reading of an `OnGUI`, `GL` or custom-mesh
  readout. `signature`, `number` and `clock` are computed by the checker from the rows (`probes.ui_signature`,
  `ui_number`, `ui_clock`).
- **screen** (`ScreenQuery`): the frame as displayed, read back once it is drawn, every UI on it included (Screen
  Space - Overlay too), over `rect` (its value's keys: task-probes.md 2.15).
- **light** (`LightQuery`, `LightKit`): what URP lights
  a moving, upward-facing surface at the point with, in Unity's light units (task-probes.md 2.7). The Lights on active
  objects, in hierarchy order, once a pass (`LightKit.Lights`); one counts when URP lights with it at run time
  (`LightKit.Lit`): on (`Find.LightOn`), a directional, point or spot light (area lights: task-probes.md 2.7), its light
  not stored by a bake (`bakingOutput`), and drawn by the pipeline asset (the main light, `LightKit.MainLight` as URP's
  GetMainLightIndex: the Lighting settings' sun when it is a directional light URP draws, else the brightest, when the
  asset lights it per pixel; the others when additional lights are on). Without URP every Light that is on counts,
  shadowed when its shadows are on and the quality settings have shadows, and one `query_errors` line says so. Each adds
  the luminance of its final colour (colour x intensity, the intensity linear in a linear project, x its temperature
  colour: `LightKit.FinalColor`), a point or spot light times URP's distance and cone attenuation as
  `RealtimeLights.hlsl` computes it (`LightQuery.Attenuation`), a directional one as it is. Where URP draws the Light's
  shadows (its own on, of a strength above 0, and the asset's for its kind: the main light's, point and spot lights';
  URP shadows no other directional light), a collider on the ray from the light to the point lets only 1 - the shadow
  strength through (`LightQuery.Shade`, `LightKit.Blocked`: the ray stops 0.01 m short of the point, a directional
  light's starts 2000 m back along it, a collider the ray starts inside doesn't stop it, the player's and the light's
  own are skipped). The ambient (`LightKit.Ambient`): the spherical harmonics URP lights a moving object there with,
  evaluated straight up, the baked light probes around the point when the scene has them, else
  `RenderSettings.ambientProbe`, unshaded (URP doesn't shade ambient light by walls at run time). `exposure` is
  2^postExposure of the volume stack at the camera (as `grading` finds it), 1 without URP or when the camera's
  post-processing is off, and null, with `brightness`, while the grade isn't known (`LightKit.GradeKnown`, as for
  `grading` below). URP has no auto-exposure. The value also holds `local`, `directional`, `sky`, `lights` (the
  sources that lit it, the ambient counting as one) and `point`.
- **grading** (`GradingQuery`, `LightKit.StackAt`, `tools/task_check/colour.py`): the URP volume stack at the camera,
  blended by the probe for the camera's volume trigger and layer
  mask at each sample as URP's UpdateVolumeFramework does (`source: "camera"`), or the camera's own stack when it
  updates by script (`camera_stack`). While the grade isn't known (`LightKit.GradeKnown`: URP is the pipeline and there
  is no stack to read yet, because its volume framework isn't set up, as at a play's first sample, or because there is
  no camera) the sample's value is null: a neutral grade no frame shows would enter every window from 0. A camera that
  renders no post-processing has a neutral grade; without URP the grade is neutral too, `source` is `none` and one
  `query_errors` line says so (`grading <id>: the render pipeline isn't URP: ...`). The stack is read as the constants
  URP's ColorGradingLutPass prepares: `color_balance` (`ColorUtils.ColorBalanceToLMSCoeffs`), `contrast` and
  `saturation` (multipliers, 1 neutral), `color_filter` (linear rgb), `post_exposure` (EV), `hue_shift` (degrees),
  `lift`, `gamma`, `gain` (`ColorUtils.PrepareLiftGammaGain`, rgb), `tonemapping` (its mode's name). A camera with
  post-processing off gives neutral constants. The value also holds `sun` (`{name, color, intensity, temperature,
  use_temperature, lit_color}` of the strongest directional light that is on, the first in hierarchy order of equals, or
  null), `sky` (`{mode, color, intensity}`), `fog` (`{enabled, density, color, mode}`), `source`, `pipeline`,
  `post_processing`, `grading_mode` (`ldr`, `hdr`); colours are linear. A `post:<Component>.<parameter>` asked for is
  the parameter's value after blending (one no volume overrides reads the component's default): the component by its
  type's plain name, exactly (the field is split at its dots, so a full name never resolves), among
  `VolumeManager.baseComponentTypeArray`, the parameter a field of that name, a third part a channel of its value by
  either spelling (`r` or `x` the first, `g` or `y`, `b` or `z`, `a` or `w`; `GradingQuery.Channel`, as the editor
  pass's `AssetValues.Channel`); a name that doesn't resolve, a colour or vector without its part, a part of anything
  else and a parameter with no single number (a curve) are null and a `query_errors` line (`grading <id>: ...`). The
  checker computes `grey`, `cast`, `warmth`, `tint`, `saturation`, `contrast` (`colour.colour`) from a neutral grey 0.18
  lit by the key light's hue (the sun's `lit_color`, else its colour, else the sky's), run through URP's ColorGrade
  order: post exposure (2^EV, which URP applies before the grading lookup) and LDR grading's saturate, LMS balance,
  contrast in LogC around 0.4135884 (ACEScc mid-grey, about 0.2248 linear), colour filter, gain and lift, gamma, hue
  shift, saturation and the lookup's saturate (the LDR order; the tonemapper is left out, a tonemapping change is read
  through `post:Tonemapping.mode`; constants from the URP package source in
  `Library/PackageCache/com.unity.render-pipelines.*`). What an untouched stack reads: task-probes.md 2.8.
- **spawns** (`SpawnsQuery`): every frame of the play's
  clock, a wait's frames included, the objects carrying a component of the type (active ones; found as an object
  select's components are, `Find.Components`: its subtypes, and the components implementing it when it is an interface)
  are compared with the frame before: one there now and not then is spawned (instantiated, activated, or in a scene
  loaded during the play), one gone is destroyed (destroyed or deactivated), so a pooled object reused with SetActive
  counts each time, and an object given the component counts as spawned; one that comes and goes within one frame isn't
  seen. The counts are cumulative from the clock's start (what is there then isn't counted) and the checker differences
  them per sample (`probes.series`).
- **pieces** (`PiecesQuery`): a MeshRenderer or a SkinnedMeshRenderer whose mesh has triangles is 1, a Terrain's tree
  instances 1 each (detail grass and `Graphics.RenderMesh*` draws aren't renderers and count 0); which renderers count,
  and a piece's triangles: task-probes.md 2.14 (`PiecesQuery` reads each mesh's
  triangle count once a sample; trees are read from their prototypes; an `owner` is resolved once a sample into a set,
  `Find.Owners`, so one whose point doesn't resolve owns nothing and reads 0).
- **audio** (`AudioQuery`, `AudioTap`): every AudioSource enabled and
  playing (and matching the select), in hierarchy order, at its volume at the listener (the first enabled AudioListener
  on an active object, in hierarchy order: `AudioTap.Listener`): its `volume` (0 when muted) x ((1 - `spatialBlend`) +
  `spatialBlend` x its rolloff at the listener's distance: logarithmic min distance / distance, linear down to 0 at max
  distance, or its custom curve over distance / max distance). Without the Audio module every sample reads silence, and
  one `query_errors` line says so (`audio <id>: the project has no Audio module: no sound is read`). Mixer group volumes
  and `AudioListener.volume` are left out. With `near`, only a source whose `spatialBlend` is above 0 at a place within
  it. The sounds that start (`AudioStarts`, one scan a frame for every audio query, in hierarchy order within a frame):
  a source enabled and playing that wasn't the frame before, unless it goes on from where it stood (same clip, its
  `timeSamples` not behind where it was: a pause lifted), or a playing one whose clip is another than the frame
  before or whose `timeSamples` went back on the same clip (unless it loops and was within half a second of the
  clip's end: it came round). A query takes a start in the
  frame it begins by its select but the name (`sound_class` the group, `owner` the source's object or one above it,
  `near` its place and only a 3D source), so a source destroyed since still counts. The start is told once its name
  is settled: its source's clip when `timeSamples` moved from where it was at the start, else after 5 frames, or when
  the source stops, without a name (`named` false: a `PlayOneShot`, an `AudioResource` that is no clip); at the
  play's last sample (`Probe.LastSample`) every start still settling is told as it is. A query without `sound` counts
  a start in `started` in the frame it began, and in `started_audible` when it read 0.001 or louder at the listener
  then; one with `sound` counts it when it is told, if its name fits, and when it has no name the interval's started
  keys have no value (it could be that sound). `starts` and `starts_total` are the starts told in the interval. The
  checker gives `started` and `started_audible` no value over a window in which a sample lacks the key. With a `near` whose point doesn't resolve the value has no
  `count`, `audible`, `volume`, `max_volume` or `loudest` at that sample, and no started keys when a sound began
  while it didn't. The value's `starts` lists the first 64 a sample took (`t`, `sound`, `named`) and
  `starts_total` how many; the checker reads `sounds` and `repeats` from them over the samples picked
  (`probes._heard_names`), and nothing when one has no name or more started than are listed. `level` is the RMS of the listener's mixed output since the previous sample,
  from `AudioTap`, an `OnAudioFilterRead` filter the probe keeps on every enabled listener (`AudioTap.Follow`, before
  and after the game's scripts every frame: it adds a tap, and switches one the game switched off back on), which sums
  the final mix
  (mixers and effects applied) and then zeroes it, in every probe play, so no play is ever heard; a tap outside a probe
  play (the package copied into a game) lets the sound through. With more than one tapped listener a silent buffer is
  left out of the level (it is the silence the first tap left the second), so the level is the mix's, not 1/sqrt 2 of
  it. A play that measures audio is paced to real time at 30 fps (the play spec's `sound`); every other play runs as
  fast as the machine renders but for its waits and scene loads (section 4). The value's other keys, and what was
  measured of Unity's audio (one-shot sounds, rolloff past max distance, `AudioListener.pause`, mixer volumes), are in
  `docs/task-probes.md` section 2.16.
- **ground** (`GroundQuery`): a ray straight down from y = 2000 m (4000 m long) at `xz`, or at each point of `box`'s
  lattice, takes the first collider it meets (`RaycastNonAlloc` into a buffer that grows until every hit fits, the
  nearest kept; a 3D ray, so 2D colliders are never met; without the Physics module nothing is, and one `query_errors`
  line says so); `box` takes exactly 4 numbers (its corners in either order) and `xz` 2, `grid` rounded and clamped to
  2-32 (the select, when set, resolved once a sample into a set, `Find.Owners`); which colliders count, the lattice and
  the value's keys: task-probes.md 2.17.
- **drawn** (`DrawnQuery`, `DrawnRender`): every renderer drawn in game (not drawing
  shadows only) and every terrain whose world bounds reach the place, at most 1024 (the first in hierarchy order), but
  one that encloses the whole place and is at least 20 times its size, and none on the UI layer, rendered alone from
  fixed orthographic views: four from the corners of a tetrahedron around a point (64 x 64), two square to a line
  (128 x 128), the cameras 0.5 m outside the place, the far plane at its far side.
  - How: a disabled camera of the probe's own (`HideAndDontSave`, so no select finds it), rendered by hand through URP's
    `SingleCameraRequest` with the Universal Renderer the player's camera draws with (without URP, under another URP
    renderer or with no graphics device: no value and one `rendering: ...` line) into float textures (ARGBFloat); the
    depth from a second render, copied into a float texture by the package's own shader
    (`Runtime/Resources/TaskProbeDepthCopy.shader`). Its culling mask is the chosen renderers' layers, never the UI
    layer (world-space canvases draw on it and can't be forced off; one on another layer inside the views is drawn with
    the place and counts). For the render, every other drawn renderer on those layers inside the views is forced off
    (`forceRenderingOff`: a layer change would refilter a collider's physics contacts), every other terrain there stops
    drawing, every Light is off, the ambient probe itself is a flat white for motion and base colour (1 / 0.96, so a URP
    Lit surface reads its own albedo) or nothing for glow, fog off, the default reflection at intensity 0, the chosen
    renderers' and terrains' own lightmaps, light probes and reflection probes off (`reflectionProbeUsage`), and
    post-processing, shadows, anti-aliasing, volumes, render scale and renderer features (but RenderObjects) off, HDR
    on. Only values change, never a source or a mode, and no reflection probe is touched (an ambient or a default
    reflection switched to another mode, or a probe changed, had the engine rebuild the environment after the sample,
    and the game's later frames came out darker); each setting and object is recorded before it changes and put back, in
    a finally, before the sample returns, whatever throws (a game's camera callback that throws at the probe's render:
    that sample has no value, and `query_errors` says `rendering: <ExceptionType> in a render: no value that sample
    (...)`). Two lights get through, read in the code and in URP's shaders, not played: under a clustered renderer
    (Forward+ or Deferred+) with reflection probe blending on, the shader reads every reflection probe whose box holds
    the surface whatever the renderer's own setting (a smooth surface keeps a little of what the probes reflect, and a
    realtime probe's new picture reads as motion); and a Light the game hides from scripts (`HideAndDontSave`) isn't
    found, so it stays on.
  - The base colour is the render under the white ambient less the render under black, so emission cancels. A pixel
    is in the place when its depth puts it there, or when it shows colour with nothing opaque behind it and its ray
    crosses the place (translucent particles). `motion`: a pixel changed when it came in or went out, or a channel of
    its colour c / (1 + c) moved more than 1/255; `length` counts up to 128 steps along the line, none finer than a
    pixel.
  - The value's keys and the limits, as measured: `docs/task-probes.md` section 2.19 (`motion`, `reach`, `length` are
    always computed; the base colour only when a `base_` field is asked for).
  - Measured: about 5 to 8 ms a sample near a point (the `base_` fields cost a third render of each view), 4 ms along a
    line; in a scene of 4,000 renderers about 11 ms near a point, and 17 ms for a place holding 1,024 renderers.
- **render** (`RenderQuery`): the engine's own counts of a frame through its profiler counters `Draw Calls Count` and
  `Triangles Count` (`ProfilerRecorder`, the Render category: counted in a release player too), read every frame of
  the play for the last frame the renderer finished, the highest since the previous sample (null before any was
  counted); `texture_mb` is `Texture.currentTextureMemory` at the sample, in MiB. The counts are the whole frame's,
  the UI's draws and the probe's own renders (`DrawnRender`) among them, which is why the validator gives a render
  measure a play with no drawn, lit or glow reading (`render_errors`). Measured in a release (non-development) Mono
  player, on a scene of one cube under a skybox with a canvas of two images: 6 draw calls and 1,711 triangles in
  every sample after the first (0 and 0 at 1/30 s, before a frame was counted), 5.6 to 8.9 MiB of textures.
- **world** (`WorldQuery`): `time_scale`, the lowest `Time.timeScale` of every frame since the previous sample, the
  sample's own frame included; `paused`, 1 when that is 0. The play's clock runs on whatever the game sets (section 4).
- **log**: the lines of the play's player log (`-logFile`, kept as `play.log`) that match, read by the checker.
- **asset** (`play: "editor"`; `AssetPass`, `AssetValues`, `SceneRows`): one batchmode editor pass per side over the
  project as saved (section 5). An `asset` is loaded
  with `AssetDatabase.LoadMainAssetAtPath`, a `scene` opened alone (`OpenSceneMode.Single`), a `prefab` loaded with
  `PrefabUtility.LoadPrefabContents` and unloaded unsaved; each scene and prefab once for every measure on it. The
  pass never saves.
  - A select is the run time's (`Sel`, `Find.Matches`) over the scene's or prefab's objects in hierarchy order:
    `player`, `has`, and a `near` around the player or the camera are errors (a scene as saved has none of them); a
    `near` around `{"object": ...}` resolves in the same scene or prefab, nested as a play nests it (the top select and
    two object selects, the second without a `near`: `SceneRows.Point`, `Find.MaxDepth`); deeper is `the select nests
    too deep`.
  - `prop:` reads by reflection (`Reflect.ReadPath`), else as a SerializedObject property path (`waves[2].count` read
    as `waves.Array.data[2].count`); on a prefab asset and on a scene object, as a run time `prop:` reads an object,
    with `material`, `materials` and `mesh` read as their `shared...` versions (the plain getters would copy the asset
    into the scene). `import:` reads the importer, falling back to an AudioImporter's `defaultSampleSettings`.
  - `shader:` and `material:` read a material as `AssetValues.MaterialValue` does: a float, range or int as it is; a
    colour's or vector's channel in either spelling (`.r` or `.x` ... `.a` or `.w`); a texture 1 when set, its name with
    `.name`; `shader:name` and `material:shader` the shader's name; `keyword:<NAME>` and `material:keyword:<NAME>` 1
    when enabled. `material_default` finds a renderer with no slot, an empty or missing slot (a part of its mesh beyond
    its last slot included), the error shader or one that doesn't compile (`ShaderUtil.ShaderHasError`), or Unity's
    built-in default material or the pipeline's (`AssetValues.IsDefault`). Rows of `material:` are named
    `<object>/<renderer's object>`, of `mesh_collision` `<object>/<mesh's object>`.
  - Which reads are errors, and their messages: `docs/task-probes.md` section 2.11. On a scene's or prefab's objects
    the same faults give a row with no value (`SceneRows` keeps the row).
- **frame**, **sight**, **shapes**, **coverage**, **silhouette** (the grader, scene composition:
  `FrameQuery`, `SightQuery`, `ShapesQuery`, `CoverageQuery`, `SilhouetteQuery`, their shared reads in `SceneKit`).
  The probe only reads the scene; the grader's `scene.py` (copied into the task check as `scene.py`) works
  every field out of it. `frame` (a select): the player's camera (`Probe.View`) as `{at, forward, right, up, tan: [x,
  y]}` (tangents of the half angles) or `ortho: [half width, half height]`; the select's drawn boxes `[{c, x, y, z}]`
  (each drawn `Renderer` at or under a match: its `localBounds` under its transform, a centre and three half-size
  axes); and of the boxes' lattice points (27 a box, at -0.8, 0, 0.8 of each half axis) in view
  (`WorldToViewportPoint`), at most 512 evenly picked (`points`), how many a ray from the camera meets a collider on
  the way (`blocked`; triggers and the Ignore Raycast layer aside; the matches' and the player's colliders seen
  through). `sight` (`from` a point, `to` a select): of the target's lattice points (at most 512), how many a ray from
  the point meets a collider on the way (`rays`, `blocked`; the targets', the player's and a `from` object's seen
  through). `shapes` (a select): each match not under another match, `{id (its instance id), shapes}`, a shape for
  each enabled `Collider` that isn't a trigger at or under it: a `BoxCollider` its box `{c, x, y, z, r: 0}`, a
  `SphereCollider` a point swept by its radius (times the largest scale), a `CapsuleCollider` its segment along its
  direction swept by its radius, a `MeshCollider` its mesh's local box, any other its world bounds' box. `coverage`
  (`box` [x0, z0, x1, z1], `height`, `grid` 2-16): `lux`, at each lattice point row by row, the light query's
  `illuminance` there (`LightQuery.At`). `silhouette` (a select): the drawn renderers at or under the matches,
  rendered alone by `DrawnRender` (its white light and isolation; a perspective view, `DrawnView.Fov`) from the
  camera's place in a 256-pixel square view whose half extent is twice the camera's larger one: `pixels` (drawn
  inside the camera's frame: depth there, or a translucent luminance above 1e-4), `outside`, `bbox` (in the camera
  frame's fractions, v down), `size` (the camera frame's pixels in the render). Past 64 boxes or objects with shapes
  (1024 renderers for a silhouette) a sample is `{"capped": true}`: no value, never 0.

## 4. Plays and inputs

The checker's plays (`check.PLAYS`, `check.DRIVE`): `look`, 20 s idle, 6 screenshots; `drive`, 22 s, 8 screenshots:
`<Keyboard>/w` 1-6 s, `<Keyboard>/d` 6-8 s, `<Keyboard>/w` 8-13 s with `<Keyboard>/space` 9-9.3 s, `<Keyboard>/a`
13-15 s, `<Keyboard>/w` 15-21 s; on a mobile game the drive is `check.MOBILE_DRIVE`, the same route by touch (a left
thumb's drags from `[0.15, 0.75]`, a tap at `[0.85, 0.75]` at 9 s; `check.own_play`). A task play: 2 screenshots. A boot check: `seconds` idle, 2 screenshots. A boot of
20 s or more also serves `look` when no look probe reads the play's log (`check.Side.idle`): it then takes 6
screenshots and look's queries, and look reads its first 20.5 s, as far as a look of its own samples
(`check.first_seconds`); a `log_absent` check reads the 60 s boot. Samples
every 0.5 s (a task play's `every`, 0.1-1.0). `play_args` apply to every play (look, drive, boot, task plays); a task
play's `args` key replaces them, its `scene` key the `play_scene` (`tasks.place`).

A task play lasts 5 to 1200 s of play time (probe 1.7.0, as the grader and Unreal's grader 1.18.0; 300 from
probe 1.6.0, 120 before), and so does every time in it: an input's `t`, a hold (a teleport's, a pin's, a tap's, a
drag's), a drag's `over`, an `at` time and an event's `within`. A boot check keeps its own 5-600 s and a play's waits
their 300 s of real time in all. Nothing in a play is cut short by its length: the probe takes `seconds` up to 1200 and
keeps every sample, track and camera row however many (`Probe.cs`), and a tap's or drag's `hold` and `over` and a
teleport's or pin's `hold` up to 1200 s (`Inputs.StartTouch`, `StartHold`, `Stages`), and the play's time limit is its
seconds and 300 s more, plus its waits (`check.play_timeout`). The checker's own plays keep their lengths (look 20 s,
drive 22 s).

The play's clock (`Probe.cs`) is a fixed 30 fps (`Time.captureFramerate = 30`; play time is frames / 30), run as fast as
the machine renders (`Application.targetFrameRate` -1, set by the probe in every frame, a wait's too; the capture frame
rate and vertical sync off set again before the game's scripts and after them, since a game that sets them in its own
Update would else set the play's time step, and with vertical sync on Unity ignores the target frame rate), but paced to
real time at 30 fps in a play that measures audio (the spec's `sound`), during a `wait` and while a scene loads. It
starts when the play's scene is the active scene and no scene is loading (after 600 frames without the play's scene, a
`query_errors` line, and it starts in the scene that plays), holds during a `wait` and while any scene is still loading,
for at most 300 frames of one load (a load the game parks with `allowSceneActivation = false` never finishes;
`probe.log` then says `a scene has been loading for 300 frames (a load the game parks never finishes): the play's clock
goes on`), and counts on when the game sets `timeScale` 0. The queries' `Frame` runs in every frame, a wait's and a
load's too (`speed`, `spin` and `spawns` count them). The game's `Time.time` runs on the play's clock;
`Time.unscaledTime`, `Time.unscaledDeltaTime`, `Time.realtimeSinceStartup` and the system clock follow the wall clock
(measured by the probe's core tests: from play time 0.5 s to 3.5 s, `Time.unscaledTime` went 0.13 s, as
`Time.realtimeSinceStartup` did). The probe asks for the play's `scene` at `BeforeSceneLoad`, before the game's first
build scene has woken up: that scene's objects get `Awake` and `OnEnable`, then are destroyed before `Start` (a scene
the build lacks: a `query_errors` line, and the game's own first scene plays). Every play starts from clean saved data
but one whose spec says `keep_saves` (a task play that names `after`: `check.Side._task_play` plays the plays it names
first, in `tasks.chain`'s order, again when another play ran since, and `probe.log` says `the saved data is kept: the
play runs after the plays that left it`). A task play's `"fresh": true` says the first in so many words: it never
names `after`. When a play ends, the probe calls `PlayerPrefs.Save()` before it ends the
process (a normal quit writes them; `OnApplicationQuit` is not run), but a first session's (its spec's `"quit":
"game"`) quits through `Application.Quit`, so the game's `OnApplicationQuit` runs. A play's sessions: `"continues":
"<play>"`, the saved data cleared, the named play played as a first session (`play_<name>-first`) that quits so,
then this play launched as a new process on the same copy with `keep_saves` (4 sessions at most; a first session
that didn't run its time out or quit by the game's own action, exit 0, fails the check; never with `after` or
`fresh`); `"first_on_start": true`, the sessions played on the start and the saved data they left (files and
PlayerPrefs) carried to every side; `"saves": "unreadable"` (each file of the persistent data folder, and each
PlayerPrefs string, overwritten with a line that is no save) or `"unwritable"` (the folder and its files read-only,
the PlayerPrefs key closed to writes, for the play), done at its launch (`sessions.py`). Clean means:
the build gives the copy a company name of its own (`TaskProbe.<hash>`, section 5), the probe deletes PlayerPrefs and
empties `persistentDataPath` when the play starts, read-only files too, leaving the folder itself (Unity makes it when
the player starts, and a game writes into it without making it) (`Probe.ForgetSaves`: only when the company name is
exactly `TaskProbe.` and 12 hex digits and `persistentDataPath` is that company's own folder; anything else keeps its
saved data and `probe.log` says why), and the checker deletes what the plays left outside the copy with it (section 5).

A frame has three passes (`Probe.Stamp`): before the game's scripts (`Probe`, execution order -32000: the inputs), after
their Updates (a held player put back) and after their LateUpdates (`ProbeLate`, 32000: a held player put back again,
then the samples, the screenshots and the end); what is looked up once a pass (the player, a glow render's budget) is
kept by it, so a search an input makes never serves the samples.

Inputs go through the **Input System** on the probe's own virtual devices (`Inputs.cs`):
`TaskProbeKeyboard` and `TaskProbeMouse`, added before the game's first frame, and `TaskProbeGamepad` only when an input
names `<Gamepad>` (a gamepad switches many games' prompts); `InputSystem.settings.backgroundBehavior` is `IgnoreFocus`,
since the window never has the focus. Real devices are not read, and the old Input Manager can't be driven (a project
without the Input System package gets one `query_errors` line for its keys, axes and cursor moves). Each device's whole
state is queued with every change, before the game's scripts (the probe runs at execution order -32000), and the Input
System processes it at the next frame's start, so the game reads an input one frame after its time. A row is tried as a
widget click (`click` true and a `widget`), a cursor move, a teleport_to, a teleport, a wait, a stage (`pin`, `damage`
with `to`, `set` with `on`), a touch, then a key or axis, in that order; a row that is none of them is left out and not counted in `inputs_sent`, and a row without `t` is sent
at 0. A row with `t` 0 and a `seed` (a round of a play with `rounds`, `tools/task_rounds.py`) is read once, as the probe
begins, before the first scene wakes: `UnityEngine.Random.InitState` with that seed, `probe.json` names that seed, and nothing is
sent to the game. Inputs of one time go in the order the task wrote them. An unknown control is a `query_errors` line (`inputs: the
keyboard has no key <x>`, `inputs: the mouse has no control <x>`, `inputs: the gamepad has no control <x>`, `inputs: no
control <path>`, `inputs: no device for <path>`), never a stop.

- key: `{"t", "key": "<Keyboard>/w", "press": true|false}`: a key by its Input System name (`<Keyboard>/space`,
  `<Keyboard>/leftShift`, `<Keyboard>/f2`), a mouse button (`<Mouse>/leftButton`, `rightButton`, `middleButton`,
  `forwardButton`, `backButton`), a gamepad button by its Input System name (`<Gamepad>/buttonSouth`, `buttonNorth`,
  `buttonEast`, `buttonWest`, `leftShoulder`, `rightShoulder`, `start`, `select`, `leftStickPress`, `rightStickPress`,
  `dpad/up` and the other three); any other control, an alias such as `<Gamepad>/a` among them, is a `query_errors` line
  and presses nothing.
  A keyboard key also gives what a real one gives besides its state (probe 1.6.0, `Inputs.Typed`, `Inputs.TypeKeys`,
  `UiScan.TypeKey`). On its press, the character it types (`Inputs.Character`: a US layout, the Shift keys held, num
  lock on, caps lock off; none while Ctrl, Alt or a Meta key is held) as the Input System's text event
  (`InputSystem.QueueTextEvent`, read through `Keyboard.onTextInput`), queued with its state. And the key as IMGUI
  gives it to the UI (`Inputs.UiKey`: on the press a KeyDown with its KeyCode, that character, Enter's `\n`, and
  the modifiers held, the function-key one as `Event.KeyboardEvent` sets it; on the release a KeyUp with no
  character), handed over in the next frame after the game's Updates (the frame its state reaches the game, once
  the EventSystem has run), to the control that has the keyboard focus: with an EventSystem, the uGUI InputField or TMP_InputField it has selected while that is being
  edited, as its `OnUpdateSelected` takes a key from IMGUI's queue (its protected `KeyPressed`; when that ends the
  edit, Enter on a single line or Escape, its `onSubmit` unless Escape cancelled it, on a field that has one, then
  `DeactivateInputField`, which ends the edit and puts the text back after Escape; else its label updated; a key up
  does nothing), else the focused element of the UI Toolkit panel the EventSystem has selected (its
  `PanelEventHandler`'s), a `KeyDownEvent` or `KeyUpEvent` made from that IMGUI event and sent to the innermost focused
  element (a TextField's text input); with no EventSystem, the focused element of the UI Toolkit panel that has one,
  else every panel drawn over the screen's root, the highest sorting order first, until one stops the event or takes
  the focus, as UI Toolkit's own event system sends a key. `probe.log` says `key <path> to <name> (<type>)`. A real
  key reaches all of these from IMGUI's queue, never from the Input System's device state, so before probe 1.6.0 a
  key typed nothing. Nothing is held back from the game: in Unity a real key reaches the game's Input System actions
  and `Keyboard.current` whatever has the focus (a game that wants a focused field to keep a key from its actions
  checks the focus itself), so the key's state goes as before, and with it the UI module's own submit, cancel and
  move, which a field being edited takes in that frame's selection update as with a real key. Not sent: a modifier
  key itself as a UI event, a held key's repeats, IME composition, and anything to IMGUI (`OnGUI`, `GUI.TextField`)
  or the old Input Manager (`Input.inputString`).
- axis: `{"t", "key": "<Mouse>/delta/x", "axis": 4.0}`: `<Mouse>/delta/x|y` and `<Mouse>/scroll/x|y` are one-frame
  impulses (the pointer is placed by a cursor row, in fractions of the frame); `<Gamepad>/leftStick/x|y`,
  `rightStick/x|y`, `leftTrigger` and `rightTrigger` keep their value until set again.
- widget click: `{"t", "widget": "RetryButton", "click": true}`: the first enabled (`isActiveAndEnabled`), interactable
  and visible (the `widgets` state: a fully transparent button counts, one scrolled out of its scroll area's view
  doesn't) uGUI Selectable in hierarchy order whose name (a
  wildcard) or type (base types and interfaces too) matches, else such a UI Toolkit Button (`UiScan.Click`); when neither kind has one, the first such uGUI Selectable,
  else UI Toolkit Button, whose caption is `widget` exactly (ordinal, spaces at either end of the caption left out),
  else the first whose caption reads as `widget` (`UiScan.Caption`: lower case, every run of characters that are
  neither letters nor digits one `_`, none at either end); a Selectable's caption is its own text or the first text
  below it that shows with it, rich text tags left out, and `probe.log` adds `by its caption` (probe 1.3.0: the exact
  caption first); a touch's widget spot falls back the same way
  (`UiScan.CaptionSpot`). A uGUI one
  gets what the Input System's UI module sends for a press and release at its centre, through `ExecuteEvents`
  (`UiScan.UguiClick`): the pointer enters; the press lets go of a selection the object wouldn't take, then pointer down
  and the start of a possible drag; the release pointer up and the click, to the click handler found at the press; then
  the pointer exit (the module follows its own pointer's hover, so the object would never get one). With no EventSystem
  in the scene no uGUI widget is clicked, as a player's click reaches none (an InputField's pointer down would also
  throw into the game's log): `probe.log` says `no EventSystem: a click reaches no uGUI widget, so <name> isn't
  clicked`, and a UI Toolkit Button is still clicked. It is clicked only when a player's pointer at the centre of its
  visible part would reach it (probe 1.5.0, `UiScan.UguiOver`, `UitkOver`, as `covered` reads it): when something else
  is hit first there (an image that takes the raycast, a panel; a UI Toolkit element that takes the pointer), nothing is
  clicked, `probe.log` says `<name> (<type>) matches '<widget>', but <parent>/<what> (<type>) is over it: not clicked` (or `the
  pointer at its centre reaches <parent>/<what> (<type>) and never it`; the object hit, by its parent's name and its own, or
  its own alone with no parent), and the `inputs_missed` row's `why` is `covered by another
  control`; an image that takes no raycast (`raycastTarget` off, a CanvasGroup that blocks no raycasts) or an element
  that ignores the pointer doesn't stop it, and with no EventSystem, or nothing hit there, no cover is read. A shown
  but disabled button under something gets that why too. `onClick`, toggles, EventTrigger entries and the game's own `IPointer*Handler`s react as to a player's click; a UI
  Toolkit one a `NavigationSubmitEvent`, which fires `Button.clicked` (a raw `ClickEvent` handler needs the cursor
  path). `probe.log` names the widget clicked and its type, not the pattern (`clicked PushButton (Button)`). When
  nothing is clicked and a visible one that the same passes match is shown but disabled (not interactable, its
  Selectable off, a Button not enabled in its hierarchy: `UiScan.ShownDisabled`, probe 1.3.0), `probe.log` says `<name>
  (<type>) matches '<widget>', shown but disabled: not clicked` and the `inputs_missed` row's `why` is `shown but
  disabled`; else it says `no visible button matches '<widget>'` and the row's `why` is `no visible button matches
  it`. A click's `"optional": true` and `"disabled": true` are the checker's alone:
  the probe ignores them and lists the click in `inputs_missed` as any other, and the checker leaves that row (its
  `t`, kind `click` and the widget as its target) out of the play's missed inputs (`probes.missed`) when its `why` is
  the one the mark allows: `no visible button matches it` for `optional`, `shown but disabled` for `disabled`. Without
  `disabled`, a click on a disabled button is a missed input, and no mark allows `covered by another control`. When no
  visible button matches, but one the same passes match is hidden only by the scroll areas it is in (probe 1.5.0,
  `UiScan.Scroll`: every mask that clips it is the view of an enabled `ScrollRect` above it whose content holds it, that
  view inside the frame; in UI Toolkit, every element that clips it is a `ScrollView` whose content container holds it,
  or a part of one between them), the click scrolls those areas to it, innermost first, as a player would: a
  `ScrollRect`'s content moved the least way that shows the button whole (its start when it is larger than the view),
  only along the axes the area scrolls and, unless its movement is unrestricted, as far as the content still covers
  the view (`UiScan.ScrollInto`, `Shift`); a `ScrollView` by `ScrollTo`. `probe.log` says `scrolled <area> (ScrollRect)
  to show <name> (<type>) for the click on '<widget>'`, and the click is made again in the next frame of the clock,
  once the layout has followed, scrolling no more; the inputs after it wait for it. A uGUI area is scrolled only with
  an EventSystem (without one a player can't scroll it either). A button hidden any other way (inactive, transparent,
  a disabled canvas, outside a mask that is no scroll area, outside the frame once scrolled) is not clicked, and a
  click doesn't open a menu, change a tab or bring up a screen to find its button. A click no button takes (none
  matches, none shown but disabled, none scrolled to) is made on its text as shown (probe 1.7.0, as the grader
  and Unreal's grader 1.18.0; `Inputs.ClickText`, `UiScan.ByShownText`): the one place on screen whose text reads its
  `widget` compared as a caption is (`UiScan.Caption`), whatever shows it: a text element the ui query reads (a uGUI
  `Text`, a TextMeshPro text, a UI Toolkit element's text), or texts side by side on one line that read it joined left
  to right ("1", "BUY RANK", "300 PT": their heights overlap by half, a gap of at most 6 of the line's heights); the
  same place read twice is one. The virtual mouse goes to its centre as a cursor input moves it, the left button goes
  down in the next frame and up 0.1 s later, and the inputs after it wait for the release; `probe.log` says `clicking
  text "<text>" at (<fx>, <fy>) for '<widget>'`. Text shown in two places or more is a miss whose `why` is `no visible
  button matches it, and its text is shown in <n> places, not one: "<text>" at (<fx>, <fy>); ...`, which no mark
  allows; no text that reads it is the `no visible button matches it` miss as before, and so is any click in a project
  without the Input System package. Text IMGUI draws is no ui element and isn't read.
- cursor: `{"t", "cursor": [fx, fy]}` (viewport fractions, y down, clamped to 0-1): moves the virtual mouse there (it
  starts at the window's centre); a following `<Mouse>/leftButton` press and release clicks there (uGUI through an
  EventSystem with an InputSystemUIInputModule; UI Toolkit through that module or, with no EventSystem, on its own; with
  the old StandaloneInputModule neither, as it reads the Input Manager; the game through `Mouse.current`). The virtual
  mouse is the game's own Input System mouse (`Mouse.current` and `Pointer.current`: it is made current with every
  change), so a game that reads where the mouse is from it (a HUD's hit boxes, a menu painted on a canvas or in
  `OnGUI` that tests `Mouse.current.position` and `leftButton`) finds it at the cursor, and a press there clicks it.
  IMGUI (`OnGUI`: `Event.current`, its `mousePosition` and MouseDown, `GUI.Button`) and the old Input Manager
  (`Input.mousePosition`, `Input.GetMouseButtonDown`) take the mouse from the operating system's own events, which the
  probe neither moves nor presses: a control IMGUI draws is never clicked and gets no MouseDown (the ui probe tests'
  `gui` play). Nothing in Unity hands IMGUI a mouse event in a built player but the operating system: the
  system's pointer can't be moved from a desktop that isn't the input desktop (a play's desktop of its own on
  Windows), moving it under a Linux X server would still press nothing, and a press needs the system's input
  injection, which takes the real desktop's pointer; so the limit is stated, not worked around.
- teleport: `{"t", "teleport": [x, y, z], "yaw": deg, "hold": s}`; teleport_to: `{"t", "teleport_to": <object select>,
  "distance": 2.0, "offset": [x, y, z], "face": <Point>, "hold": s}`. The probe sets the player's transform, its pivot,
  to the point (`Inputs.Place`), through its CharacterController (disabled for the move), its NavMeshAgent (`Warp`, on
  its NavMesh) or its Rigidbody (and a Rigidbody2D's position), with no free-spot search and no snap to the ground, and
  stills its bodies. `yaw` turns it (the checker writes 0 when unset). teleport_to takes the match nearest the player,
  the player and its children left out; the spot is `distance` from the target along the level line toward the player
  (when the player is right above it, on the side the target's back is to, `-transform.forward`), plus `offset`; it
  faces `face`, else the target (it keeps its yaw when what it faces is within a centimetre on the level). `hold`: for
  that many seconds of play time, the player is put back at the spot and stilled after every script's Update and
  again after every LateUpdate (a camera that follows it in LateUpdate frames it at the spot), through waits and scene
  loads.
  `probe.log` says where each went (`teleported next to <name>: asked (...) yaw ..., now at (...)`, `teleport_to skipped
  (no object matches)`).
- Touch options (the grader): a tap or drag that names a widget may carry
  `"optional": true` (no miss if no visible widget matches) or `"disabled": true`
  (a shown disabled button is treated as reached, doing nothing). Each option excuses only
  that reason, for its own input time and widget. Covered controls, ambiguous matches,
  invalid fingers and other misses remain failures. Unmarked touches retain their behaviour.
- tap, drag: `{"t": 2.0, "tap": [0.5, 0.25], "finger": 1, "hold": 0.5}`, `{"t": 3.0, "drag": [{"widget":
  "MoveStick"}, [0.2, 0.6]], "finger": 0, "over": 0.3, "hold": 2.0}` (the checker writes `finger`, 0 when unset;
  `hold` and `over` only when set); a spot is a point `[fx, fy]` or a widget by its name. `Inputs.StartTouch` resolves every spot when the finger goes down (a point: fractions of
  `Screen.width` and `Screen.height`, y down; a widget: the centre of the first visible widget with a laid-out rect
  that `UiScan.Widgets` finds by that name, else by that type, else the first button whose caption reads so
  (`UiScan.CaptionSpot`), else, probe 1.8.0, the centre of the one place on screen whose text reads it as a click's
  text is found (`UiScan.ByShownText`: a uGUI or TextMeshPro text, a UI Toolkit element's text, texts side by side on
  one line, whatever object they are on, so a game's own touch buttons with pointer handlers and no Selectable are
  tapped by what they read; text shown in two places or more is a miss whose `why` names them), queues `TouchPhase.Began` on the probe's virtual
  `Touchscreen` (`TaskProbeTouchscreen`, added at the play's start when the spec says `touch` or an input is a touch)
  and `Inputs.MoveTouches` sends the rest on every frame of the play's clock: `Moved` when the finger's place
  changed (its path covered evenly over `over`), `Ended` once `over` plus `hold` have passed, never in the frame it
  went down. Finger n is touch id n + 1 for the whole play. A miss (a finger outside 0-9, a widget not on screen, a
  finger still down, no Input System) is one `query_errors` line, `inputs: the tap at 2.00 s missed: ...`, and
  nothing is sent; `probe.log` names what each finger went down on and where it lifted. A tap on a widget (probe
  1.5.0): one hidden only by the scroll areas it is in is scrolled into view as a click's is (`UiScan.ScrollToWidget`)
  and the tap is made in the next frame; one whose spot something else is drawn over (`UiScan.Covered`, as a click's)
  is a miss, `why` `covered by another control`. A drag's spots are taken as they are.
- pin, damage, set (`Stages`): the stages of a contact. Each takes the match of its select nearest to the player
  (`Stages.Nearest`: the player itself for `{"player": true}`, else never the player nor an object under it; with no
  player, the first match in hierarchy order).
  - `{"t", "pin": <select>, "hold": s, "front": m, "at": <Point>, "offset": [0, 0, 2]}` (`front`, `at` and `offset`
    only when set): with `front`, the object is first placed that many metres ahead of the player along the player's
    facing on the level, plus the offset's x and z, at the height above the ground it had (the ground: the highest
    solid collider under a place that is neither the player's nor its own, `Physics.RaycastAll` from 5 m above over
    55 m; with none, the player's height), plus the offset's y; with `at`, at that point plus the offset; either way
    turned to face the player. An object of a 2D game (a SpriteRenderer, a Rigidbody2D or a Collider2D on it or
    under it) is never turned, and its `front` is along the player's facing in X (`transform.right`, the other way
    for a negative `lossyScale.x` or a flipped sprite) over the 2D ground (`Physics2D.RaycastAll`), its z kept. An
    object that isn't within 0.1 m of its spot after the move is a miss, and isn't held. A NavMeshAgent that had a
    path gets its destination back after the move (a warp clears it), and is held by its `nextPosition`, never
    warped again, so the path its own logic gives it stands when the hold ends. A second pin on an object
    replaces the first. Then, for `hold` seconds of play, it is put back at that place and stilled after every
    script's Update and again after every LateUpdate, as a held player is (`Inputs.Place`, `Inputs.Still`), while its
    own scripts run on. `probe.log` says `pinned <name> at (...) for <hold> s`.
  - `{"t", "damage": points, "to": <select>, "from": <select>}` (`from` only when set): `TakeDamage(float, GameObject)`
    of an interface named `IDamageable`, found by reflection on a component of the target, else of an object above
    it, else of one under it (parameters after those two must have defaults, and get them), called with the points
    and the source: `from`'s nearest match, by default the player,
    or, when the player is the target, the nearest other object with an `IDamageable` component. What it returned is
    added to the target's `damage_taken` when it is a number (the contract's float; anything else adds nothing, and
    `probe.log` says so). A `from` that matches nothing is a miss. `probe.log` says `<points> damage to <name> from <name>: it took <n>`.
  - `{"t", "set": "<path>", "on": <select>, "value": v, "all": true}` (`all` only when set): `Reflect.Write` on the
    nearest match, or on every match: the path as a `prop:` field resolves it (a component by type name, else the
    GameObject, else its Transform), no index; a field that isn't readonly or constant, or a property with a setter,
    public or not; a boolean for a bool, a number for a number or an enum (a whole number for a whole-number
    member, never rounded), a string for a string or an enum's name.
    The member is read back, and one that doesn't read the value written (a setter that refuses or clamps) is a miss.
  - A stage nothing took is a row of `inputs_missed` (section 5, never left out by its cap of 400) and a `probe.log`
    line, and nothing is done; so is one that threw (`it threw <type>`): a pin no
    object but the player matches, or whose `at` doesn't resolve; a damage with no target, a target without the
    interface, or a `TakeDamage` that threw; a set no object matches, or that some matches didn't take (no such
    member, one that can't be written, a member of a struct, a value of another kind, a value not read back). The
    checker gives no value to any probe of a play with such a row (`probes.stage_missed`): the play staged no contact.
- wait: `{"t", "wait": s}`: the play's clock holds while the game runs paced to real time, until `wait` seconds of both
  real and game time have passed; the inputs after it wait for its end. The frame it starts in takes its sample first.
- shot: `{"t", "shot": "name"}`: a screenshot of the frame as drawn, `shot_<name>.png`. With `when` (probe 1.5.0), as
  the checker hands it (`probes.probe_inputs`), its `when` holds `query` (the one query its event's measure needs,
  with its id), `field`, `of`, `match`, `op`, `value` and `within` (only when set): the shot waits from `t` for its event (`Inputs.StartWatch`). In every frame
  of the clock from then on, after the game's LateUpdates (`Inputs.Watches`), the probe samples that query itself
  (`Probe.NewQuery`: made as the play's queries are, never written to `measures`; a `ui` query reads the elements
  then), reduces the sample as the checker reduces one (`Inputs.Reading`: `count` the matches, `total` past the rows;
  another field each row's number, a string 1 or 0 by `match`, combined by `of`, or past the rows from `full`) and
  compares it with `op` and `value` (`==` and `!=` within 1e-9). In the first frame it holds the shot is taken, at
  that frame's end, and `probe.log` says `the shot <name>'s event: <field> reads <v>`; when `within` seconds after `t`
  pass without it, or the play ends first, it is an `inputs_missed` row of kind `shot_when`, the shot's name its
  target, `why` `its event never happened`.

## 5. Files the probe and the checker exchange

The checker hands the player one play spec and runs the editor pass as an editor method, each with a request file of
its own; the player writes `probe.json` (`unity-probe/1`) and the editor pass its result. The checker's files of a
copy are under `<copy>/Logs/TaskProbe/` (`unity.LOGS`; a game never keeps anything in Unity's `Logs/`), each made
fresh before its job. The examples below are of the sample game's task `lamp-keeper-fix-lamps-hud-camera`, its
reference commit's copy written as a run with `--scratch C:\tc` places it (`C:\tc\38e8bcd7\ff49e5194fe4`): the
requests are what the checker's own functions write for it, the results the real ones, unless one says otherwise.

**The play spec** (`<copy>/Logs/TaskProbe/play_spec.json`, written by `unity.Project.play`, read by `Probe.Begin`). The
task play `scenario_two`, with its queries as `probes.plan` makes them (the ids are those of the play's real
`probe.json`):

```json
{"format": "unity-probe-play/1", "out": "C:/tc/38e8bcd7/ff49e5194fe4/Logs/TaskProbe/play", "seconds": 8,
 "shots": 2, "every": 0.5, "scene": "Assets/Scenes/Yard.unity", "sound": false, "player": null,
 "inputs": [{"t": 2.0, "wait": 2.0}, {"t": 4.0, "key": "<Keyboard>/space", "press": true},
            {"t": 4.3, "key": "<Keyboard>/space", "press": false}],
 "queries": {"format": "game-probe-queries/1", "every": 0.5, "queries": [
   {"id": "q0515f1b44e", "kind": "ui", "select": {"kind": "text", "rect": [0.0, 0.0, 0.4, 0.09]},
    "fields": ["h", "text", "w", "x", "y"]},
   {"id": "q2af780091d", "kind": "objects", "select": {"name": "Lamp_3"}, "fields": ["lit"]},
   {"id": "qe2fd69dd75", "kind": "widgets", "select": {"component": "Slider", "name": "FuelBar"},
    "fields": ["percent"]}]}}
```

- What varies: `out` (the copy's), the play's `seconds`, `shots`, `every`, `scene` (null: the game's first build
  scene), the task's `player` select (null: the probe finds the player, section 1), its `inputs` with the checker's
  defaults filled in (`tasks.inputs`), `sound` (true when the play is paced to real time: a query is `audio` or
  `world`, or an `objects` query reads `frozen`; `probes.paced`), `keep_saves` (true, and only there,
  for a task play that names `after`) and the queries. A desktop game's spec says
  nothing of the window: the command line's `-screen-width 960 -screen-height 540` sets it, and the probe holds it
  there. A mobile game's (the copy has a `Platform.json`, read by `unity.Project.mobile` through the validator's
  `read_platform`) adds `size`, `[1080, 1920]` (or `[1920, 1080]`, held on its side), and `touch`, true: the probe
  holds the window at that size (`Probe.Width`, `Probe.Height`; `Probe.HoldWindow`, below) and adds its Touchscreen
  before the game's first frame.
- The probe reads `out` (default: `persistentDataPath/TaskProbe`), `seconds` (clamped to 1-600; default 20), `every`
  (0.1-1.0; 0.5), `shots` (0-64; 4), `scene`, `sound`, `player` (its own `player` key ignored), `size` (two numbers,
  each 320-4096; else 960x540), `touch`, `inputs` and
  `queries.queries`; the queries' `format` and `every` ride along unread. A play without queries has an empty list.
- A query holds `id`, `kind`, its kind's keys and `fields`: `objects`, `components`, `widgets`, `ui` take `select` and
  `fields`; `camera` `fields`; `light` `point`; `grading` `fields` (the `post:` names asked for); `spawns`
  `component`; `pieces` `select`; `screen` `rect`; `audio` `select`; `ground` `xz` or `box` and `grid`, and `select`
  when set; `drawn` `near` or `line`, and `fields` (`probes.needs`). `fields` is the sorted union of what the play's
  probes read of it (`[]` for a count). Its id is `"q"` and the first 10 hex digits of the sha256 of
  `json.dumps(<the query without its id and fields>, sort_keys=True)` (`probes.query_id`), so probes reading other
  fields of one selection share it; the queries are merged per play and sorted by id (`probes.plan`). The probe takes
  any id (the probe tests name theirs) and at most 256 queries.

**probe.json** (written by the probe into `out` when the play ends, UTF-8 without a BOM, compact; read by
`unity.Project.play`, then `probes.py`). The start of that play's real file on the reference, spaced out here: its
first two track and camera rows (of 18) and the first sample of each query:

```json
{"format": "unity-probe/1", "ended": "time", "seconds": 8.5333333333333332, "scene": "Assets/Scenes/Yard.unity",
 "player": "Keeper", "inputs_sent": 3, "inputs_missed": [], "screenshots": ["shot_00.png", "shot_01.png"],
 "track": [[0.033333333333333333, 3.7999999523162842, 0.079999983310699463, -14],
           [0.5, 3.7999999523162842, 0.079999983310699463, -14]],
 "camera": [[0.033333333333333333, 10.30000114440918, 3.2799999713897705, -13.999999046325684, 10.459908485412598,
             -90, 55],
            [0.5, 10.30000114440918, 3.2799999713897705, -13.999999046325684, 10.459908485412598, -90, 55]],
 "measures": {
  "q0515f1b44e": [{"t": 0.033333333333333333, "rows": [{"name": "ScoreText", "class": "TextMeshProUGUI",
                   "source": "ugui", "kind": "text", "h": 0.064814814814814811, "text": "SCORE 100",
                   "w": 0.27083333333333331, "x": 0.020833333333333332, "y": 0.027777777777777776}]}],
  "q2af780091d": [{"t": 0.033333333333333333, "rows": [{"name": "Lamp_3", "class": "Lamp",
                   "glow_read": "props,render", "lit": 1, "glow_sources": "light,emissive,effect"}]}],
  "qe2fd69dd75": [{"t": 0.033333333333333333, "rows": [{"name": "FuelBar", "class": "Slider",
                   "percent": 0.1496296226978302}]}]}}
```

- `ended`: `time` (the clock passed its seconds + 0.5) or `shutdown` (the game quit first: `Application.quitting`).
  `seconds`: the play time at the end, its seconds + 0.5 plus the frames (at most 5) a last sample that reads the drawn
  frame waits for. `scene`: the active scene's path at the end; `player`: the player's name then, or null.
  `inputs_missed`: every input that didn't land, in the order sent, at most 400: each with its `t`, its `kind`, its
  `target` and `why`. A stage nothing took (kind pin, damage, set; target `select`, `at`, `to`, the object's name, the
  set's path); a click no visible button took (click, the widget's name); a teleport without a player (teleport or
  teleport_to, target `player`), or next to an object no select matches (teleport_to, target `select`); a key, button
  or axis the probe has no control for, or any of them in a project without the Input System package (key, the
  control path); a touch that couldn't be made (tap, drag: the widget's name, or the finger); a click or tap on a
  control something else is drawn over (click or tap, `covered by another control`); a shot whose event never came
  (`shot_when`, the shot's name, `its event never happened`). The key and touch misses are `query_errors` lines as
  well.
  `screenshots`: 960x540 PNGs of the frame as displayed, UI included, without alpha, taken at the middle of each of
  `shots` equal parts of the play (none in a project without the ImageConversion module: a `query_errors` line says so).
- Samples fall on frames: the first at 1/30 s (the clock's first frame), then every `every` s, on the frame that
  reaches it. Every sample adds a `track` row, `[t, x, y, z]` (the player's transform position) or `[t]` while there
  is no player (no value there for the checker), and a `camera` row `[t, x, y, z, pitch, yaw, fov]` when there is a
  player camera (a sample without one has no value for the camera's fields).
- `measures` (only when the spec has queries): each query's id and its samples, one per sample time, each with its `t`:
  `rows` for `objects`, `components`, `widgets` and `ui` (`RowSet`: at most 200; when more matched, also `total`, how
  many, and `full`, an entry for every field asked for, in the order asked: its `n`, `nonzero`, `sum`, `min` and `max`
  over every match's number, `n` 0 and `min` and `max` null for a field no match has a number for), or `value`, an
  object or null, for the others. A `ui` sample whose frame never came has no `rows`; a `screen` sample's value is then
  null.
- `query_errors` (only when there was one): each line once, at most 50, then `<n> more in probe.log`. A query's own:
  `<kind> <id>: <message>` (its definition's and its select's too: `components q3c1d2e4f5a: no component type Lantren`,
  `spawns q3c1d2e4f5a: no component type Coin`); a part the project lacks, once: `<kind> <id>: the project has no
  <Module> module: ...` (`objects <id>: the project has no Physics module: collision reads 0`, `camera <id>: ...
  occluded reads 0`, `components <id>: ... simulating reads 0`, `ground <id>: ... no ground is read`, `audio <id>: the
  project has no Audio module: no sound is read`, `objects <id>: the project has no Animation module: clip has no
  value`), `widgets <id>: the project has neither uGUI nor UI Toolkit: no widget is read`, `light <id>: the render
  pipeline isn't URP: the light is URP's, not the frame's`, `grading <id>: the render pipeline isn't URP: no grading is
  read (...)`; and an exception out of it `<kind> <id>: <ExceptionType> in Load|Frame|Sample|FrameDrawn (the exception
  is in probe.log)`, or out of a reader it calls (`ui <id>: <ExceptionType> in the frame reader (...)`; for each query
  that needed the frame's pixels, `<kind> <id>: <ExceptionType> reading the frame (...)`) (`Probe.Failed`; the exception
  and its stack go to probe.log). The lines of a reader several queries share name no query: the renderer's (`rendering:
  the render pipeline isn't URP: drawn and glow as rendered have no value`, and the other `rendering: ...` reasons;
  `rendering: <ExceptionType> in a render: no value that sample (...)`) and a light source's render (`lit/glow:
  <ExceptionType> in a render (...)`). The loop's own: `the queries are not a JSON object`, `queries
  format '<f>' is not game-probe-queries/1`, `the queries have no queries array`, `a query is not an object`, `a query
  has a missing or repeated id '<id>'`, `more than 256 queries: '<id>' and later ones dropped`, `query '<id>': unknown
  kind '<kind>' (null values)` (such a query, and one whose `Load` threw, is sampled with a null `value`); and `the
  play's scene <scene> isn't in the build: the game's own first scene is played`, `the play's scene <scene> didn't
  become the active scene: playing <path>`, `screenshots: <ExceptionType> reading the frame (...)`, `screenshots can't
  be written: the project has no ImageConversion module`, `inputs: ...` (`inputs: the project has no Input System
  package, so keys, axes and the cursor can't be sent` among them).
- Numbers: whole ones (below 1e15) without a fraction, the rest with 17 significant digits (`G17`), so each reads back
  as the same double (`0.1` is written `0.10000000000000001`); NaN and infinities are
  written null (`Json.Write`). A spec's numbers are read with Mono's `double.TryParse`, which reads a few decimals
  within one unit of the last place. The probe reads JSON nested at most 512 deep (`Json.Parse`): a deeper play spec
  can't be read (exit 2).

**probe.log** (beside it in `out`): the probe's own lines, each with the play time and the real time since the player
started, written with a decimal point whatever the machine's language (`Probe.Log`): the start, the clock's start,
waits, teleports, holds, clicks, cursor moves, errors (`error: ...`) and the exceptions behind them, a load that held
the clock too long, saved data kept, `drawn`'s cost at its first sample and every 10th, a glow render's at the first and
every 100th, and the end. The game's own log is `play.log`. The real one of the task play `reach_lamp` (it measures
audio, so it ran paced to real time):

```
0.00 [0.2 s] play: 10.0 s, every 0.25 s, 2 shot(s), 7 query(ies), scene Assets/Scenes/Yard.unity, on its own desktop
0.00 [0.2 s] the play's clock starts in Assets/Scenes/Yard.unity
1.00 [3.3 s] teleported next to Lamp_1: asked (-6.94, 0.00, 4.94) yaw -45.0, now at (-6.94, 0.00, 4.94)
1.00 [3.3 s] holding the player at (-6.94, 0.00, 4.94) for 1.0 s
10.53 [12.9 s] the play ended: time
```

**The player command line** (`unity.Project.play`; one command, in the build folder):

```
python tools\task_check\desk.py <copy>\Build\TaskProbe\Game.exe -screen-fullscreen 0 -screen-width 960
    -screen-height 540 -logFile <copy>\Logs\TaskProbe\play.log <play args...>
```

The spec's path is in the environment variable `PLAY_SPEC_FILE`, which the probe reads and clears at
`SubsystemRegistration` (`Probe.SpecPath`), before the first scene loads, where it also fixes the play's clock
(`Time.captureFramerate`): the AutoPlay drop-in and the mobile template's window leave the frame rate and the window
to whoever fixed it, with no flag of the checker's. A game whose start's own files name `-taskProbe` (an older
template's drop-ins read it; `seeds.names_flag`) is given `-taskProbe <copy>\Logs\TaskProbe\play_spec.json` before its
play args as before, so it plays as it did.

A mobile game's play asks for the phone's size instead (`-screen-width 1080 -screen-height 1920`, or 1920 and 1080).
Unity holds a window to the display's size, so on a display lower than the phone the player starts smaller (measured:
1080x1080 on a 1920x1080 display); the probe, which has the size in its spec, then takes the window's frame away and
sizes it past the screen (`Window.Oversize`: `WS_POPUP`, `SetWindowPos`; a window without a frame may be larger than
its screen, and the player draws its whole picture into it), and holds the play's clock until `Screen.width` and
`Screen.height` are the phone's (5 s of real time at most, then a `query_errors` line and the play goes on at the
size it has). Measured there: frames and screenshots of 1080x1920, the clock started 0.7 s after the player's first
frame.

It runs with the checker's own Python and the player `Build/TaskProbe/Game.exe`, where the build was asked to put it
(never a path the build's result names: the game's own editor code runs during the build and could write any), through
`unity-heavy.ps1 -Label "task-check play <commit[:12]>" -Gpu` when the machine has the limiter (a GPU slot), with a
timeout of the play's seconds and 300 s (the grader's limit, start-up included; `--timeout`, 1800 s, when that
is shorter: `check.play_timeout`) plus the play's waits, counted from when the job starts. `desk.py` starts the player on
a Windows desktop of its own (`WinSta0\TaskProbe`, made when it isn't there), in a job object that kills it and
everything it started when `desk.py` goes, and exits with the player's exit code: 0 when the play ended (once
probe.json, the screenshots and probe.log are written and closed, the probe ends the process at once,
`TerminateProcess`: the engine's shutdown is no part of the play, a game may refuse it and a busy machine took minutes
over it, so the game's own `OnApplicationQuit` and `OnDestroy` don't run then; a game that quits by itself first goes
through its own shutdown), 2 when the play spec can't be read (missing, not a JSON object, another `format`: `TaskProbe:
the play spec <file> couldn't be read: <why>` in `play.log`; the process ends itself at once, since a quit could be
refused by the game, and the game's first scene never wakes). What the play wrote into `out` is read back, then the
folder deleted; the checker keeps those files and the play's spec (`unity.SPEC`) as the play's evidence
(`check.Side._play`), since only the spec says which query id is which select. When `desk.py` itself fails (no window
station to make its desktop on: it exits 1 with a line `desk.py: ...` and the player never runs) the play raises
`unity.NoDesktop`, a machine error: the task reads ERROR, never a play with no samples.

**The editor a copy is opened with.** Any Unity 6000.3 project is checked, whatever its patch:

- A copy is opened with the 6000.3 patch its `ProjectVersion.txt` names when the machine has it, else the newest
  installed 6000.3 patch above it: an upgrade within one LTS line, never an older editor (`ugfroot.unity_editor`). With
  none installed the task is an ERROR (the machine's, never INVALID) naming the patch to install, or any newer 6000.3
  one. A project of another line is the task's (`seeds.WrongEngine`).
- The start and the reference of one task are opened by the same editor: the one for the higher of their two patches
  (`unity.Machine.for_project(copy, at_least=...)`); a task try opens its runs with it too, and a run whose project
  the agent moved to a newer patch is not graded (that run fails).
- Versions order as Unity releases them: the three numbers, then the release letter (a < b < f < p), then its number
  (`6000.3.28f1` > `6000.3.26f1` > `6000.3.9f1`; `ugfroot.version_key`); a China build's `c<n>` suffix counts as its
  base patch (`6000.3.28f1c1` as `6000.3.28f1`), and the result keeps the project's version as written.
- The result says both, per side, in its `unity` (`project 6000.3.26f1, editor 6000.3.28f1`), read before any job.
- The caveat: an upgrade open may re-import the copy and rewrite its version files (`ProjectVersion.txt`, the package
  lock), in the scratch copy only, never in the game as committed. What is read off a drawn frame can move by a
  patch; the start and the reference are read by the same editor in the same check, so calibrated thresholds stay
  consistent.

**The build** (`unity.Project.build`, `TaskProbe.EditorTools.Build.Player`; one command, in the copy):

```
<Unity.exe> -batchmode -nographics -quit -projectPath <copy> -logFile <copy>\Logs\TaskProbe\build.log
    -executeMethod TaskProbe.EditorTools.Build.Player -taskProbeBuild <copy>\Logs\TaskProbe\build_request.json
```

`<Unity.exe>` is the one that opens the copy (`ugfroot.unity_editor`; the same for the start and the reference of a
task: "The editor a copy is opened with" above), through
`unity-heavy.ps1 -Label "task-check build <commit[:12]>"` when the machine has it, with a timeout of `--build-timeout`
(1800 s at most, the grader's limit for a build). The request (the reference's; a copy built for several tasks of a run lists every scene asked of it so far,
and a build that failed serves only the scenes it was given: `check.Built`):

```json
{"out": "C:/tc/38e8bcd7/ff49e5194fe4/Build/TaskProbe", "scenes": ["Assets/Scenes/Yard.unity"],
 "result": "C:/tc/38e8bcd7/ff49e5194fe4/Logs/TaskProbe/build.json"}
```

The result of a small two-scene project (its folder written as a copy's; a real build's values, in the keys and
the order the build writes):

```json
{"ok": true, "exe": "C:/tc/9d1f2a3b/5c1e0a7f2b44/Build/TaskProbe/Game.exe",
 "scenes": ["Assets/Scenes/Menu.unity", "Assets/Scenes/Smoke.unity"], "errors": 0, "seconds": 20, "error": null,
 "missing": {}}
```

- The request: `out` (default `<project>/Build/TaskProbe`; a folder outside the project's `Build` folder is refused:
  `ok` false, exit 1; the build deletes nothing, the checker empties `Build/TaskProbe` before each try:
  `unity.Project.build`), `scenes` (the scenes the task's plays open: `check.task_scenes`; one that isn't a project
  path, `Assets/...` or `Packages/...` with no `.` or `..` part, or that the project lacks, is left out with a warning
  in the log), `result` (default `<project>/Logs/TaskProbe/build.json`). A request it can't read (no file after
  `-taskProbeBuild`, not a JSON object): exit 2, a `TaskProbe: the request couldn't be read (...)` line in the log, no
  result.
- The result, written by `Build.Player` (compact), always holds `ok`, `exe`, `scenes`, `errors`, `seconds`, `error`
  and `missing`, each null or empty until the build reaches it: before the build `scenes` (the project's enabled
  build scenes that exist, then the requested ones they lack that exist; a missing one only warns in the log) and
  `missing` (each requested scene that names assets the project lacks, with its own `missing`, the GUIDs its file
  names, built-in ones aside, with no file behind them in the AssetDatabase, and `names`, how many it names); after
  it `exe`, `errors`, `seconds`; `error` stays null unless it failed (`the build folder <out> isn't in the project's
  Build folder`, `no scene to build: ...`, an exception, or `the player build failed: <its first error>` or `was
  cancelled`). Unity exits 0 when `ok`, else 1; scripts that don't compile stop it before the method runs (exit 1,
  no result).
- The checker counts a build passed when Unity exited 0 and the result says `ok`; a result that says it failed fails the
  build whatever the exit code, its `error` at the head of the kept `build.log`. A failed build's reason names its first
  cause in one line (`unity._cause`): the result's `error`, else the log's first compiler error
  (`<file>(<line>,<column>): error CS<n>: ...`), else its first `## Script Compilation Error for:` line. A failure with
  neither a C# compiler error in its log (`unity.COMPILER_ERROR`, `error CS<n>`; the log read whole) nor a result saying
  it failed is no evidence about the game (an IL post-processor of a URP package's assembly stopped so once, and the
  same commit built on a rerun): the build is tried once more, and stopped again, or stopped at its time limit (never
  tried again), it is the machine's error, `unity.BuildStopped`: the task reads ERROR, its reason naming the build log
  kept under `<out>/<task>/<side>/build/` (`check.Side.build`). The result's `exe` is never started, and a `missing` of
  any other shape is left out. A Unity without a licence (exit 198, or `No valid Unity Editor license` in its log) is
  the machine's error, never the game's: the task reads ERROR (`unity.Unlicensed`).
- The build sets, for the copy only, each setting read first and put back after `BuildPlayer` in a finally, the player
  settings then marked unchanged (`EditorUtility.ClearDirty`) and `ProjectSettings/ProjectSettings.asset` given back the
  bytes it had before the first change, since `BuildPlayer` saves the changed settings into it before it builds
  (`Build.Kept`; a project with no such file yet has nothing to put back; a file that can't be written back is a warning
  in the build log, `TaskProbe: <file> keeps the build's settings: ...`, not a failed build; a build that kept them, run
  in a game's own folder, had its company name committed into the game; an editor killed in mid-build leaves the build's
  values in the file): the company name `TaskProbe.<the first 12 hex digits of the sha256 of the copy's folder with its
  ASCII letters lower-cased>` (`Build.Tag`; `seeds.saves_company` computes the same: Mono and Python lower-case some
  other letters differently, a dotted capital I, a final capital sigma); no splash screen; several instances allowed;
  the Mono backend; no static batching (a batched renderer's mesh would hide its own mesh name and triangle count:
  `PlayerSettings.SetStaticBatchingForPlatform`); no managed code stripping (the probe reads by reflection engine
  members the game never calls, which the linker removes: measured at High). Then a Windows x64 player (on a Linux editor a Linux x64 one,
  `Game.x86_64` in the same folder: the player is the build machine's own, since that machine plays it; the factory's
  machines are Windows, the grader's check machines Linux),
  `BuildOptions.None`, not a development build (no watermark on the frame). The window (windowed, 960x540; a mobile game's: the phone's size, without a frame) and the
  player log come from the play's command line alone (`-screen-fullscreen 0 -screen-width 960 -screen-height 540`,
  `-logFile`), and the probe sets `Application.runInBackground`. The game's assets and code are untouched by the probe;
  Unity itself rewrites some of a project's assets in any player build (URP saves its pipeline assets' prefiltering
  fields and adds entries to its global settings: measured), so the editor pass, which runs after the build, reads those
  as the build left them.

**The editor pass** (`unity.Project.editor_assets`, `TaskProbe.EditorTools.AssetPass.Run`; one command, in the copy):

```
<Unity.exe> -batchmode -nographics -quit -projectPath <copy> -logFile <copy>\Logs\TaskProbe\editor.log
    -executeMethod TaskProbe.EditorTools.AssetPass.Run
    -taskProbeAssets <copy>\Logs\TaskProbe\probes_editor_request.json
```

The request (the reference's, as `probes.editor_request` makes it, with the nonce of its real result):

```json
{"nonce": "497e337e009dd028c5fc3d519d88e08a",
 "measures": {"a1d1b52ff50": {"probe": "asset", "prefab": "Assets/Prefabs/LampPost.prefab",
                              "select": {"component": "Light"}, "field": "prop:Light.range", "of": "max"},
              "a69f3386782": {"probe": "asset", "asset": "Assets/Materials/M_Bulb.mat", "field": "keyword:_EMISSION",
                              "of": "count"}},
 "result": "C:/tc/38e8bcd7/ff49e5194fe4/Logs/TaskProbe/probes_editor.json"}
```

Its result, written to `result` (compact) and printed as one line of the log after `TASK_PROBES `:

```json
{"measures": {"a1d1b52ff50": {"rows": [{"name": "LampLight", "value": 9}]}, "a69f3386782": {"value": 1}},
 "nonce": "497e337e009dd028c5fc3d519d88e08a"}
```

- A measure's id is `"a"` and the first 10 hex digits of the sha256 of `json.dumps(<its set fields>, sort_keys=True)`
  (`probes.editor_id`); each measure is the task's, every set field written, the checker's defaults included (`of`).
  The nonce is new for every pass (`secrets.token_hex(16)`), so a result another pass left in the copy is never read.
- A result per id: `value` (an `asset`), `rows`, each with `name` and `value` (a scene's or prefab's objects), or
  `error`; the keys sorted. The checker takes the file, else the last `TASK_PROBES` line of the output, whichever
  carries its nonce (`probes.editor_results`); with neither, the side's asset probes fail "the editor pass gave no
  result (exit <code>)". Unity exits 0 when the pass ran, 2 for a request it can't read (no file after
  `-taskProbeAssets`, a file that isn't a JSON object, or one without a `measures` object; a `TaskProbe:` line in the
  log says which), 1 when scripts don't compile (no result); a missing licence is the machine's error, as for a build.
  The pass never saves.

**The scratch copy** (`seeds.py`): `<scratch>/<run tag>/<commit[:12]>`, where `--scratch` defaults to the machine
root's `.task-check` when it is on the repo's drive, else a `.task-check` beside the repo's parent folder
(`cli.default_scratch`; never inside the repo).

- The commit as committed, read from the repo's git objects and its local Git LFS store (`seeds.materialize`): each LFS
  file a hardlink of its object on the repo's volume, else a copy; an object missing from the store stops the copy
  (`git lfs fetch` it). Never written: `Tasks/`, `History/`, `Dataset/`, `Dataset.zip` at the root, in any case.
- The probe added as `Packages/com.taskprobe/` (`seeds.add_probe`): an embedded package (Unity loads every folder under
  `Packages/` that holds a `package.json`), so `Packages/manifest.json` and every other file of the game stay as
  committed. An IDE's `obj`, `bin`, `.vs` and `__pycache__` in the package folder are left out.
- Refused (`seeds.WrongEngine`, the task INVALID) when `ProjectVersion.txt` isn't `6000.3.*`: `<side>:
  ProjectSettings/ProjectVersion.txt names Unity <version>: a task's commits must be Unity 6000.3 projects as
  committed`. Any 6000.3 patch is checked ("The editor a copy is opened with"). Unity fails on paths past 260 characters
  and a project's own deepest paths take most of them, so the checker refuses a run whose copies' folders would be
  longer than 90 characters and says to pass `--scratch` (`seeds.MAX_FOLDER`).
- Deleted with what its plays left outside it (`seeds.forget_saves`, names of the form `TaskProbe.<12 hex>` alone):
  the registry key `HKCU\Software\TaskProbe.<hash>` (PlayerPrefs), `TaskProbe_<hash>` in LocalLow and in the temp
  folder (persistent data, the cache) and the crash handler's `TaskProbe.<hash>` in the temp folder.

**Results**: `task-check/1` (`<out>/<task>.json`), `task-check-progress/1` (`progress.json`) and `task-try/1`
(`check.check_task`, `cli.write_progress`, `trial.try_task`); in a side's entry `engine` is the Unity.exe, `slots`
`unity-heavy` or `direct`, and `missing_assets` the build result's `missing` for the scenes the task plays.

A crash in a play: the player log matches `Crash!!!|OUTPUTTING STACK TRACE|Fatal error|Out of memory`
(`unity.FATAL`). A managed exception the game survives is not a crash: `log_absent` checks for those.

## 6. The probe package (`tools/task_check/TaskProbe/` -> `Packages/com.taskprobe/`)

The package is many small files, because Unity wants each MonoBehaviour in a file of its own and each query kind is
one class; one part calls another directly (`Inputs` calls `UiScan.Click`, `Find` calls `Glow.Of`, `Glow` calls
`DrawnRender.Glow`). The checker copies the folder into the copy as it is (section 5); the package holds no `.meta`
files, which Unity makes in the copy.

- `Runtime/` is the assembly `TaskProbe` (`Runtime/TaskProbe.asmdef`: root namespace `TaskProbe`, not auto-referenced),
  with no hard dependency on any package or optional module. It references the Input System, uGUI, TextMeshPro and URP
  assemblies and compiles the code that uses each, and each optional built-in module (physics, 2D physics, audio,
  animation, particle systems, terrain, AI, UI Toolkit, image conversion), only under its `versionDefines` symbol
  (`TASKPROBE_INPUTSYSTEM`, `TASKPROBE_UGUI`, `TASKPROBE_TMP`, `TASKPROBE_URP`, `TASKPROBE_PHYSICS` and the like); the
  VFX Graph and URP decals are read by reflection. So a project without one of them still compiles it, and a measure
  whose part the project lacks has no value and says so once (section 5, `query_errors`). It does nothing unless the
  player was started for a play (`PLAY_SPEC_FILE`, or `-taskProbe` on its command line), and a `Probe` put on an object by hand does nothing (`Probe.Active`). Each
  query kind is one class, `[ProbeQuery("kind")] public sealed class XQuery : Query`, found by reflection when a play
  starts, so a new kind touches no other file.
- `Editor/` is the assembly `TaskProbe.Editor` (`Editor/TaskProbe.Editor.asmdef`: root namespace
  `TaskProbe.EditorTools`, Editor only, referencing `TaskProbe`): the player build and the editor pass.

Each file and what it holds. Every kind is a class of its own, every helper serves two kinds or more, or a kind and the
loop, and the editor's three files split one pass by concern:

| File | What it holds |
|---|---|
| `package.json` | the manifest: `com.taskprobe`, for Unity 6000.0 and later |
| `Runtime/TaskProbe.asmdef` | the runtime assembly and its defines |
| `Runtime/AssemblyInfo.cs` | keeps the assembly whole through managed stripping |
| `Runtime/Core/Probe.cs` | the play loop (`Probe`, order -32000) |
| `Runtime/Core/ProbeLate.cs` | the loop's late half (`ProbeLate`, order 32000, a file of its own) |
| `Runtime/Core/Inputs.cs` | the scripted inputs, touches among them |
| `Runtime/Core/Stages.cs` | the stages of a contact: pin, damage, set |
| `Runtime/Core/Find.cs` | selects (`where` among their keys), points, hierarchy order and the readers several kinds share |
| `Runtime/Core/Reflect.cs` | types and members by name, `prop:` paths, the write a set makes |
| `Runtime/Core/Json.cs` | the files' JSON |
| `Runtime/Core/Query.cs` | `Query`, its attribute, `RowSet`, `FrameImage` |
| `Runtime/Core/Window.cs` | the user's-desktop fallback |
| `Runtime/Core/AudioTap.cs` | the listener's tap: the level, then silence |
| `Runtime/Queries/ObjectsQuery.cs` | `objects` |
| `Runtime/Queries/ObjectRead.cs` | what objects and components read of a part |
| `Runtime/Queries/ComponentsQuery.cs` | `components` |
| `Runtime/Queries/Glow.cs` | lit and glow, `Effects` |
| `Runtime/Queries/CameraQuery.cs` | `camera` |
| `Runtime/Queries/SpawnsQuery.cs` | `spawns` |
| `Runtime/Queries/PiecesQuery.cs` | `pieces` |
| `Runtime/Queries/GroundQuery.cs` | `ground` |
| `Runtime/Queries/WidgetsQuery.cs` | `widgets` |
| `Runtime/Queries/UiQuery.cs` | `ui` |
| `Runtime/Queries/UiScan.cs` | the UI as widgets and ui read it; the widget click |
| `Runtime/Queries/UiOcr.cs` | the frame text reader |
| `Runtime/Queries/ScreenQuery.cs` | `screen` |
| `Runtime/Queries/RenderQuery.cs` | `render` |
| `Runtime/Queries/WorldQuery.cs` | `world` |
| `Runtime/Queries/LightQuery.cs` | `light` |
| `Runtime/Queries/LightKit.cs` | what light and grading share |
| `Runtime/Queries/GradingQuery.cs` | `grading` |
| `Runtime/Queries/AudioQuery.cs` | `audio` |
| `Runtime/Queries/DrawnQuery.cs` | `drawn` |
| `Runtime/Queries/DrawnRender.cs` | the probe's renders (drawn; lit and glow as rendered) |
| `Runtime/Resources/TaskProbeDepthCopy.shader` | the depth copy `drawn` needs (a player ships it) |
| `Editor/TaskProbe.Editor.asmdef` | the editor assembly |
| `Editor/Build.cs` | the player build |
| `Editor/AssetPass.cs` | the editor pass |
| `Editor/AssetValues.cs` | the pass's reads of one asset, a material |
| `Editor/SceneRows.cs` | the pass's rows of a scene's or prefab's objects |

- A query never stops the play: anything unknown (a type, a member, a widget, a kind) gives empty rows or null values
  and a `query_errors` line, and an exception out of a query's `Load`, `Frame`, `Sample` or `FrameDrawn` is caught by
  the loop and becomes one.
- `probe_tests/` (beside the package; never copied into a game): the probe's regression run on the real engine.
  `run.py <scratch project>` adds the package and every family's material to the project, makes the families' scenes
  in one editor start (`Setup.cs`), builds the player once as the checker does, runs each family's plays (each twice:
  two plays of one build must write the same probe.json) and editor pass through the checker's own `unity.py` and
  `desk.py`, checks every value and prints a pass/fail table (`probe_tests/README.md`). One folder per family of
  measures; README.md gives a family's layout: `<family>/tests.py` (the manifest and the checks), `Editor/` (scene
  builders), `Scripts/` (game scripts), `plays/` (play specs: section 5's without `format` and `out`, each query with
  an id of its own) and a README saying what each play proves. In a test project each MonoBehaviour must be in its own
  file named after it (several in one file made the player fail to load the scene).

## Optional motion tracks and agreement

These measures add checks only when a task names them. Keep the instruction about the behavior a player should see;
put selectors, tolerances and pass lines in the hidden checks. Do not require a particular physics component or a
particular implementation. Exercise the motion in the play and leave enough time after the last disturbance.

`{"probe":"track","select":{"name":"Crate"},"reduce":"free_fall"}` follows at most 16 selected bodies for the
play. `reduce` is `free_fall` (largest airborne acceleration error as a share of gravity), `energy_gain` (largest
passive mechanical energy rise per unit mass), `still_after` (largest displacement after the last disturbance plus
`settle` seconds), or `jitter` (count of sustained alternating second differences above `noise`). `of` combines
bodies with `max` (default), `min`, or `mean`; `window` limits the evidence time. `settle` defaults to 1 second.
A disturbance means a scripted input or a change in contact count. A frame is airborne (free_fall) when the body touches nothing but other followed bodies that are themselves airborne, the play sends no input and it moves: select every body that flies together (a stack thrown as one), and a body lying still is never in flight. energy_gain starts again after a push (the body touches something that moved that tick: a second body landing on it, a car it rides). Three valid ticks are needed to read a body;
free fall needs an airborne run of at least five ticks. A short or malformed selected body's track is not measured.

The plugin records tick time, position, velocity, nearby contact count, input activity, angular velocity and mass.
The four reducers use the first five fields; energy is per unit mass. Unity and Godot distances use metres, energy
uses metres squared per second squared, and default jitter noise is 0.002 metres. Unreal distances use centimetres,
energy uses centimetres squared per second squared, and default jitter noise is 0.2 centimetres. Near contacts are
geometric observations, not a claim to expose the solver's complete contact manifold. `free_fall` and `energy_gain`
need positive world gravity. Stillness with no remaining settling window fails; an unread track is never zero.

`{"probe":"agree","a":{"probe":"ui","select":{"kind":"text","text":"^Air"},"field":"number"},
"b":STATE_MEASURE,"tolerance":1,"lag":0}` reads whether two sampled measures agree over time. `STATE_MEASURE` is
an ordinary scalar actor/object measure. `tolerance` is required; `lag` is a nonnegative sample count, reading b
that many samples after a; `window` limits a's times. A missing sample on a partly readable side disagrees; a wholly
unread side is not measured. Asset, file, screenshot, event, nested agreement, and track measures are not operands.

Before accepting a check, the reference and a second correct implementation must pass it, and a deliberately
incorrect implementation must fail it. Useful cases are constant-speed falling, energy injected on each bounce,
slow drift after landing, visible shaking, and a fixed HUD value while its underlying state changes.

## Optional support at rest

`{"probe":"track","select":{"name":"Shelf*"},"reduce":"unsupported_at_rest"}` with `{"op":"==","value":0}` checks that
what the instruction says comes to rest is held up by what is under it. It reads the seconds a selected body spends at
rest without support. At rest means slower than 2 cm/s with no input for at least four ticks. Without support means
any of: held in place by the game (kinematic, frozen, not simulated, gravity off, its fall locked); pinned by a joint
or constraint to the world or to something held; nothing of its underside within 0.01 m of a collider that blocks it;
its centre of mass more than 0.01 m outside the area its contacts span; or sunk deeper than `depth` (default 0.02 m,
in metres) into another collider. Short slips of three ticks or fewer are ignored.

Why: a game can make a stack, a dropped item or a placed prop look settled by freezing it, pinning it with a hidden
joint, or letting it hang a little above or inside the surface. A player sees the difference as an object floating
or clipping; the engine's physics never leaves a resting body like that.

Use it only where the instruction says things fall, stack, land or rest (a crate dropped on a deck stays where it
lands; books stacked on a shelf). Support is read from below, so do not use it on things the instruction lets lean on
a wall, hang from a visible rope or sit in a holder. If the instruction asks for an object held or hung in place,
add `"allow":["held"]` or `"allow":["pinned"]`; the object must then still sit on something, unless both are allowed
and that is what the instruction describes. Select only the bodies the instruction is about.

Before accepting the check, the reference must read 0, and so must a second correct build (different sizes, a
staggered stack, a body resting near the edge of a ledge). A deliberately wrong build must fail it: an item frozen
in mid-air, one frozen after it starts to fall, one held up by a joint to the world, or one sunk into the floor on a
hidden collider.

## Optional contact: penetration, tunnelling and gap at impact

`contact` adds a check only when a task names it. Use it where the instruction asks for a contact behaviour a player
sees: cargo rests on a bed and never sinks into it, a fast ball never passes through a wall, a hit counts only when the
shot touches its target. Keep the instruction about that behaviour; selectors, tolerances and pass lines stay in the
hidden checks. It reads collision shapes, which can differ from what is drawn, so never use it where the instruction
speaks only of how something looks. It never requires a particular physics component: a body moved by script is read
the same way.

`{"probe":"contact","a":{"name":"Cargo"},"b":{"name":"Truck"},"field":"depth"}` reads, every tick, each body `a` selects (16 at most;
a projectile spawned later is read from then on) against `b`: the bodies another select matches, or
`{"static":true}` for every collision the physics does not move. A body's shape is its colliders (not its triggers) as the game made it,
read even when the game turned its collision off; a body with no collision at all is read by its drawn parts' boxes,
turned with them. `field`:

- `depth` (m): the deepest penetration into a `b` shape held for 0.25 s. A tick's depth of 0.02 m or less, or 2 % of
  the body's smallest extent, reads as 0 (an engine's resting overlap, or a landing the engine pushes back out within a few ticks), so a line such as `<= 0.02`
  fails only a real sink.
- `tunnel` (ticks): how often a body passed through `b` between ticks (the path of its centre from the last tick it
  touched no `b`, after at most 2 ticks of touch, to the next tick it touches none). A bounce off `b` and a body
  tumbling beside a surface cross nothing. Use `<= 0`.
- `gap_at` (m): the smallest distance to `b`, less one tick's travel, around the moment its `since` event first holds
  (from 0.25 s before the sample before it to it). A hit counted only on contact reads 0; damage dealt from 3 m off reads
  about 3 less a tick's travel. It needs `since` (an event as a measure's `since` takes) and `b` a select, and no
  `window`. Sample the play often (`every` 0.1) so the event is placed closely.

`of` combines the bodies (default `max`; `min` for `gap_at`, the body that made the hit). `window` [t0, t1] keeps the
ticks inside it (depth, tunnel). A malformed frame, or an event that never comes, leaves the check unread, never passed.
Exercise the contact in the play: drop the cargo, fire the ball, fire the shot. Before accepting the check, the
reference and a second correct build (another collider shape) must pass it, and a deliberately wrong build must fail
it: cargo with its collision off sunk into the bed, a ball moved by script through a thin wall, damage dealt from metres
away.
