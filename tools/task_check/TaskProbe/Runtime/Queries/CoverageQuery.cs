// coverage: the light over an area (Lab game grader 1.52.0; contract section 3, "coverage"): at each point of a `grid`
// x `grid` lattice over `box` [x0, z0, x1, z1] at height `height` (y; corners and edges included), the light the
// light query reads there (LightQuery.At). "value": {"lux": [...]} (row by row); null without a box.
using System;
using System.Collections.Generic;
using UnityEngine;

namespace TaskProbe
{
    [ProbeQuery("coverage")]
    public sealed class CoverageQuery : Query
    {
        double[] box;
        int grid = 6;
        double height;

        public override void Load()
        {
            if (Def.TryGetValue("box", out var v) && v is List<object> list && list.Count == 4 && Json.TryNumbers(list, 4, out var b))
                box = b;
            else Probe.Error(Kind + " " + Id + ": a coverage query takes box [x0, z0, x1, z1]");
            grid = (int)Math.Min(Math.Max(Math.Floor(Json.Num(Def, "grid", 6) + 0.5), 2), 16);
            height = Json.Num(Def, "height", 0);
        }

        public override void Sample(double t, Dictionary<string, object> sample)
        {
            sample["value"] = null;
            if (box == null) return;
            if (!LightKit.Urp) Probe.Error(Kind + " " + Id + ": the render pipeline isn't URP: the light is URP's, not the frame's");
            var lux = new List<object>(grid * grid);
            for (var i = 0; i < grid; i++)
                for (var j = 0; j < grid; j++)
                {
                    var x = box[0] + (box[2] - box[0]) * j / (grid - 1);
                    var z = box[1] + (box[3] - box[1]) * i / (grid - 1);
                    lux.Add(LightQuery.At(new Vector3((float)x, (float)height, (float)z), out _, out _, out _, out _));
                }
            sample["value"] = new Dictionary<string, object>(StringComparer.Ordinal) { ["lux"] = lux };
        }
    }
}
