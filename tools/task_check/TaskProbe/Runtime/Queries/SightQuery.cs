// sight: whether one place can see another (Lab game grader 1.52.0; contract section 3, "sight"): rays from the point
// `from` to the lattice points of the drawn boxes of what `to` selects (27 inside each), and how many a collider
// blocks; the objects `to` selects, the player and an object `from` names are seen through (triggers aside).
// "value": {"rays", "blocked"}; {"capped": true} past 64 boxes; null when `from` doesn't resolve or nothing `to`
// selects draws.
using System;
using System.Collections.Generic;
using UnityEngine;

namespace TaskProbe
{
    [ProbeQuery("sight")]
    public sealed class SightQuery : Query
    {
        Dictionary<string, object> from;
        Sel to, source;

        public override void Load()
        {
            from = Json.Obj(Def, "from");
            var s = Json.Obj(Def, "to");
            if (s != null) to = Sel.Parse(s, Kind + " " + Id);
            if (from == null || to == null) Probe.Error(Kind + " " + Id + ": a sight query takes `from` (a point) and `to` (a select)");
            var o = from != null ? Json.Obj(from, "object") : null;
            if (o != null) source = Sel.Parse(o, Kind + " " + Id);
        }

        public override void Sample(double t, Dictionary<string, object> sample)
        {
            sample["value"] = null;
            if (from == null || to == null || !Find.Point(from, out var at)) return;
            var targets = Find.Objects(to, SceneKit.Objects, out _);
            var boxes = new List<Dictionary<string, object>>();
            var raw = new List<Vector3[]>();
            if (!SceneKit.Boxes(targets, boxes, raw))
            {
                sample["value"] = new Dictionary<string, object>(StringComparer.Ordinal) { ["capped"] = true };
                return;
            }
            if (boxes.Count == 0) return;
            var through = new List<Transform>();
            foreach (var go in targets) through.Add(go.transform);
            if (Probe.Player != null) through.Add(Probe.Player.transform);
            var first = source != null ? Find.First(source) : null;
            if (first != null) through.Add(first.transform);
            var aimed = SceneKit.Thinned(SceneKit.Points(raw));
            var blocked = 0;
            foreach (var p in aimed)
                if (SceneKit.Blocked(at, p, through)) blocked++;
            sample["value"] = new Dictionary<string, object>(StringComparer.Ordinal)
            {
                ["rays"] = (double)aimed.Count, ["blocked"] = (double)blocked,
            };
        }
    }
}
