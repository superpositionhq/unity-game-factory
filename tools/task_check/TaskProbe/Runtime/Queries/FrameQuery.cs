// frame: how the player's camera frames what `select` matches (Lab game grader 1.52.0; contract section 3, "frame"):
// its drawn boxes, the camera as the checker projects with it, and how many of the boxes' lattice points in view a ray
// from the camera finds hidden by a collider that isn't the selected objects' or the player's (triggers aside). The
// checker works on_screen, area, offset, third and occluded out of it (game_grader/scene.py).
// "value": {"camera": {at, forward, right, up, tan | ortho}, "boxes": [{c, x, y, z}], "points", "blocked"};
// {"capped": true} past 64 boxes; null without a camera or with nothing selected that draws.
using System;
using System.Collections.Generic;
using UnityEngine;

namespace TaskProbe
{
    [ProbeQuery("frame")]
    public sealed class FrameQuery : Query
    {
        Sel sel;

        public override void Load()
        {
            var s = Json.Obj(Def, "select");
            if (s != null) sel = Sel.Parse(s, Kind + " " + Id);
            else Probe.Error(Kind + " " + Id + ": no select");
        }

        public override void Sample(double t, Dictionary<string, object> sample)
        {
            sample["value"] = null;
            var cam = Probe.View;
            if (sel == null || cam == null) return;
            var objects = Find.Objects(sel, SceneKit.Objects, out _);
            var boxes = new List<Dictionary<string, object>>();
            var raw = new List<Vector3[]>();
            if (!SceneKit.Boxes(objects, boxes, raw))
            {
                sample["value"] = new Dictionary<string, object>(StringComparer.Ordinal) { ["capped"] = true };
                return;
            }
            if (boxes.Count == 0) return;
            var through = new List<Transform>();
            foreach (var go in objects) through.Add(go.transform);
            if (Probe.Player != null) through.Add(Probe.Player.transform);
            var seen = new List<Vector3>();
            foreach (var p in SceneKit.Points(raw))
                if (SceneKit.InView(cam, p)) seen.Add(p);
            var aimed = SceneKit.Thinned(seen);
            var blocked = 0;
            var from = cam.transform.position;
            foreach (var p in aimed)
                if (SceneKit.Blocked(from, p, through)) blocked++;
            sample["value"] = new Dictionary<string, object>(StringComparer.Ordinal)
            {
                ["camera"] = SceneKit.View(cam), ["boxes"] = boxes, ["points"] = (double)aimed.Count, ["blocked"] = (double)blocked,
            };
        }
    }
}
