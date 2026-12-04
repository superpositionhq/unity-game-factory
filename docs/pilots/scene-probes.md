# Scene composition probe reference (pilot only)

**Pilot only — Researcher tasks.** These seven measures are not available for ordinary task writing yet. The content review does not understand them until WP8 adds calibrated support. Use this material only for Researcher pilot tasks; do not submit or distribute it as a default writing skill. WP8 will remove this restriction and restore the how-to to the default skills after review support is ready.

### 2.24 Scene composition: `frame`, `sight`, `clearance`, `overlap`, `spacing`, `coverage`, `silhouette`

How objects sit together and how the camera frames them, each read as one number (Lab game grader 1.52.0). Framing,
sight and silhouette read what is **drawn** (an object's Renderers); clearance and overlap read **collision** (an
object with no collider at all: its drawn parts' boxes, turned with them; else its Colliders); spacing reads places;
coverage reads light. Every one is sampled like any measure (`window`, `at`, `agg`; default `last`) and none takes
`since`. A select that matches more than 64 boxes or objects with shapes (1024 parts for a silhouette) has no value
that sample, never 0. How to write a scene task with them: [scene-composition.md](scene-composition.md).

- **`frame`** `{"probe": "frame", "select": <object select>, "field": F}`: how the player's camera frames what the
  select matches, by the drawn boxes of its Renderers (27 lattice points inside each box). `on_screen`: the
  share of the lattice points in view (0-1). `area`: the share of the frame the boxes' outlines cover. `offset`: how
  far their middle on screen is from the frame's centre (viewport fractions: 0 centred, 0.5 at the middle of an edge).
  `third`: how far it is from the nearest crossing of the thirds lines. `occluded`: the share of the points in view a
  ray from the camera finds hidden by a collider (not a trigger) that is neither the selected objects' nor the player's. Put the
  camera where the shot is with the play's inputs (`teleport_to` with `face`, `view`) and read it with `at` or a
  window after them. No value without a camera.
- **`sight`** `{"probe": "sight", "from": <point>, "to": <object select>, "field": "clear"}`: the share of rays from
  the point to the lattice points of the target's drawn boxes that no collider blocks (0-1). The targets, the
  player and an `object` the point names are seen through. Lift the point to eye height with `offset`.
- **`clearance`** `{"probe": "clearance", "select": A, "to": B, "field": "distance", "of": "min"}`: each object A
  selects gives its signed distance (m) to the nearest object B selects (never itself), by their Colliders; below 0 it
  is how deep they sink into each other. `of` combines the A objects (default `min`: the closest one). A box, sphere
  or capsule collider is read exactly; a mesh collider as its mesh's box.
- **`overlap`** `{"probe": "overlap", "select": S, "depth": 0.02, "field": "pairs" | "deepest"}`: of the objects the
  select matches, `pairs` counts the pairs that sink into each other deeper than `depth` m (default 0.02); `deepest`
  is how deep the deepest pair sinks (m, 0 when none touch). An object under another matched object is part of it. No value without readable collision or past 200 pairs; split larger selections into sets of at most 20 objects.
- **`spacing`** `{"probe": "spacing", "select": S, "field": F}` by the objects' places: `nn_min`, `nn_max`,
  `nn_mean` (m, each one's distance to its nearest neighbour); `nn_spread` (the spread of those distances over their
  mean: 0 evenly spaced, whatever the spacing); `span` (m, the two furthest apart); `mirror` with `"plane": {"axis":
  "x", "at": 0}` (m, the worst distance from one's mirror image to the nearest one: 0 symmetric); `inside` with
  `"box": [x0, z0, x1, z1]` (how many stand in it). Needs two objects (one for mirror and inside); no value when more
  match than the rows hold (200).
- **`coverage`** `{"probe": "coverage", "box": [x0, z0, x1, z1], "height": y, "grid": 6, "field": F}`: the light at
  each point of a `grid` x `grid` lattice over the box at that height (corners and edges included) the `light`
  probe's `illuminance` there (section 2.7). `share` with `"above": L` (the share of points at L or more), `min`,
  `mean`. The values are Unity's light units: read them on the reference in the task check before choosing `above`.
- **`silhouette`** `{"probe": "silhouette", "select": S, "field": F}`: the select drawn alone from the player's camera,
  in a view twice as wide and high as the camera's. `drawn` (1 when any of it is), `area` (the share of the frame it
  covers), `inside` (the share of it inside the frame: 1 when nothing is cut off), `aspect` (its outline's width over
  its height on screen). It renders, so a play that reads `render` takes none.

```json
{"name": "tower_framed_from_gate", "kind": "probe", "required": true, "weight": 2, "needs": ["boots_clean"],
 "describe": "Standing at the gate and facing the watchtower, the whole tower is in the frame.",
 "play": {"name": "gate_view", "seconds": 8, "every": 0.1,
          "inputs": [{"t": 0.5, "teleport_to": {"tag": "Gate"}, "distance": 1.5, "face": {"object": {"tag": "Watchtower"}}}]},
 "measure": {"probe": "frame", "select": {"tag": "Watchtower"}, "field": "on_screen", "window": [1, 8], "agg": "min"},
 "expect": {"op": ">=", "value": 0.9}}
```

