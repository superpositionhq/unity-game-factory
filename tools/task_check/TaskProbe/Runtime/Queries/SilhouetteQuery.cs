// silhouette: what `select` matches drawn alone from the player's camera (Lab game grader 1.52.0; contract section 3,
// "silhouette"): the renderers at or under the selected objects that are drawn, rendered alone (DrawnRender, its
// light and isolation) from the camera's place in a square view twice as wide and high as the camera's, so what falls
// just outside the frame is counted too; a pixel is drawn where an opaque surface is, or a translucent one shows.
// "value": {"pixels" (drawn inside the camera's frame), "outside" (drawn past it), "bbox" [u0, v0, u1, v1] (in the
// camera's frame fractions, v down; null when nothing is drawn), "size" [w, h] (the camera frame's pixels in the
// render)}; {"capped": true} past 1024 renderers; null without a camera, with nothing selected that draws, or when
// the render can't be made (the probe says why).
using System;
using System.Collections.Generic;
using UnityEngine;

namespace TaskProbe
{
    [ProbeQuery("silhouette")]
    public sealed class SilhouetteQuery : Query
    {
        const int Size = 256;
        const int Cap = 1024;
        const double Faint = 1.0e-4;  // as DrawnQuery: a translucent pixel with nothing opaque behind it counts above it
        Sel sel;
        readonly List<Component> show = new List<Component>();
        readonly List<DrawnView> views = new List<DrawnView>(1);
        readonly List<DrawnImage> images = new List<DrawnImage>(1);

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
            var owners = new HashSet<GameObject>(Find.Objects(sel, SceneKit.Objects, out _));
            if (owners.Count == 0) return;
            DrawnRender.Drawn(out var drawn, out _);
            show.Clear();
            foreach (var c in drawn)
                if (c != null && Find.OwnedBy(c, owners)) show.Add(c);
            if (show.Count > Cap)
            {
                sample["value"] = new Dictionary<string, object>(StringComparer.Ordinal) { ["capped"] = true };
                return;
            }
            if (show.Count == 0) return;
            // the camera's half extents (tangents, or an orthographic camera's half sizes) and the square view's: twice
            // the larger of them
            double hx, hy;
            if (cam.orthographic) { hy = cam.orthographicSize; hx = hy * cam.aspect; }
            else { hy = Math.Tan(cam.fieldOfView * Mathf.Deg2Rad / 2.0); hx = hy * cam.aspect; }
            var half = 2.0 * Math.Max(hx, hy);
            views.Clear();
            views.Add(new DrawnView
            {
                Position = cam.transform.position, Rotation = cam.transform.rotation, Far = cam.farClipPlane,
                Width = cam.orthographic ? (float)(2.0 * half) : 0f,
                Fov = cam.orthographic ? 0f : (float)(2.0 * Math.Atan(half) * Mathf.Rad2Deg),
            });
            if (!DrawnRender.Render(show, views, Size, DrawnLight.White, true, images)) return;
            var image = images[0];
            // the camera's frame in the render: the middle hx/half by hy/half of it
            double fw = Size * hx / half, fh = Size * hy / half, x0 = (Size - fw) / 2.0, y0 = (Size - fh) / 2.0;
            int inside = 0, outside = 0, loX = Size, loY = Size, hiX = -1, hiY = -1;
            for (var y = 0; y < Size; y++)
                for (var x = 0; x < Size; x++)
                {
                    var at = y * Size + x;  // row 0 at the bottom
                    var c = image.Colour[at];
                    if (float.IsInfinity(image.Depth[at]) && Find.Luminance(c.r, c.g, c.b) <= Faint) continue;
                    var top = Size - 1 - y;
                    loX = Math.Min(loX, x); hiX = Math.Max(hiX, x);
                    loY = Math.Min(loY, top); hiY = Math.Max(hiY, top);
                    if (x + 0.5 >= x0 && x + 0.5 < x0 + fw && top + 0.5 >= y0 && top + 0.5 < y0 + fh) inside++;
                    else outside++;
                }
            object bbox = null;
            if (hiX >= 0)
                bbox = new List<object> { (loX - x0) / fw, (loY - y0) / fh, (hiX + 1 - x0) / fw, (hiY + 1 - y0) / fh };
            sample["value"] = new Dictionary<string, object>(StringComparer.Ordinal)
            {
                ["pixels"] = (double)inside, ["outside"] = (double)outside, ["bbox"] = bbox,
                ["size"] = new List<object> { fw, fh },
            };
        }
    }
}
