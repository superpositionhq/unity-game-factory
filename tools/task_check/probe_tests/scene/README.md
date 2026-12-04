# The scene family

The scene composition measures (the Lab's game grader 1.52.0; docs/scene-composition.md, docs/task-probes.md
section 2.24): `frame`, `sight`, `clearance` and `overlap` (the `shapes` query), `spacing` (the `objects` query),
`coverage` and `silhouette`.

`MarketLab` holds one object, `Market` (`Scripts/SceneMarket.cs`), which builds a market square at run time from the
player's `-layout` argument: a road along x, a gate at its west end, a watchtower, four stalls 1 m clear of the road,
crates, five street lamps, a closed tavern with its hearth inside, a fountain, and the player (`Player`, a
CharacterController) with the main camera at eye height. Every play stands the player at the gate looking down the
road at 0.5 s and reads every line of `tests.py` (the worked example's checks) as the checker reads it.

| play | layout | must |
|---|---|---|
| `market_reference` | the reference | pass every line |
| `market_second` | the same composition built otherwise: stalls on the far side, six lamps at another spacing, the tower elsewhere in the gate's view, crates elsewhere | pass every line |
| `market_out_of_shot` | the tower behind the gate | fail `tower_framed` |
| `market_walled` | a wall between the gate and the tower | fail `tower_seen_from_gate` |
| `market_stall_on_road` | a stall on the road | fail `stalls_off_the_road` |
| `market_crates_sunk` | two crates sunk 0.3 m into each other | fail `props_never_sunk` |
| `market_lamps_bunched` | four lamps bunched at one end | fail `lamps_evenly_spaced` |
| `market_dark` | the lamps off | fail `square_lit` |
| `market_cut` | the tower so near the gate that the frame cuts it | fail `tower_whole_in_frame` |

`python tools/task_check/probe_tests/scene/tests.py` writes the plays' specs from `LINES`. Untested here: an
orthographic camera, a mesh collider's box, more than 64 boxes.
