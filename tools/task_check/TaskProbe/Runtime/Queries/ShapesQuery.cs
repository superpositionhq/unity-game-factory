// shapes: the collision shapes of what `select` matches (Lab game grader 1.52.0; contract section 3, "shapes"), for
// the checker's clearance and overlap (game_grader/scene.py): each matched object (one under another matched object is
// part of it) with its colliders, each a box, a segment or a point swept by a radius.
// "value": {"objects": [{"id", "shapes": [{c, x, y, z, r}]}]}; {"capped": true} past 64 objects with shapes.
using System;
using System.Collections.Generic;
using UnityEngine;

namespace TaskProbe
{
    [ProbeQuery("shapes")]
    public sealed class ShapesQuery : Query
    {
        Sel sel;

        public override void Load()
        {
#if !TASKPROBE_PHYSICS
            Probe.Error(Kind + " " + Id + ": the project has no Physics module: no collider is read");
#endif
            var s = Json.Obj(Def, "select");
            if (s != null) sel = Sel.Parse(s, Kind + " " + Id);
            else Probe.Error(Kind + " " + Id + ": no select");
        }

        public override void Sample(double t, Dictionary<string, object> sample)
        {
            sample["value"] = null;
            if (sel == null) return;
            var objects = new List<object>();
            foreach (var go in SceneKit.Tops(Find.Objects(sel, SceneKit.Objects, out _)))
            {
                var shapes = SceneKit.Shapes(go);
                if (shapes.Count == 0) continue;
                objects.Add(new Dictionary<string, object>(StringComparer.Ordinal)
                {
                    ["id"] = go.GetInstanceID().ToString(System.Globalization.CultureInfo.InvariantCulture), ["shapes"] = shapes,
                });
                if (objects.Count > SceneKit.Cap)
                {
                    sample["value"] = new Dictionary<string, object>(StringComparer.Ordinal) { ["capped"] = true };
                    return;
                }
            }
            sample["value"] = new Dictionary<string, object>(StringComparer.Ordinal) { ["objects"] = objects };
        }
    }
}
