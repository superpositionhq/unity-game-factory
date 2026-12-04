// What the scene composition queries share (Lab game grader 1.52.0; contract section 3, "frame", "sight", "shapes",
// "coverage", "silhouette"): a select's drawn boxes and their lattice points, the rays aimed at them, the camera as the
// checker projects with it, each object's collision shapes. Every number the checker reads is worked out of these by
// the Lab's game_grader/scene.py; this file only reads the scene.
using System;
using System.Collections.Generic;
using UnityEngine;

namespace TaskProbe
{
    public static class SceneKit
    {
        public const int Cap = 64;  // boxes, or objects with shapes, a query reads at most: past that "capped", no value
        public const int Rays = 512;  // rays a sample casts at most (frame, sight): past that every n-th point
        public const int Objects = 4096;  // objects a select is read over at most
        static readonly float[] Lattice = { -0.8f, 0f, 0.8f };  // a box's lattice points, as fractions of its half sizes

        /// <summary>A box as the checker reads one: {c, x, y, z} (a centre and three half-size axes, world metres), and
        /// "r" for a shape.</summary>
        public static Dictionary<string, object> Box(Vector3 c, Vector3 x, Vector3 y, Vector3 z, double? r = null)
        {
            var box = new Dictionary<string, object>(StringComparer.Ordinal)
            {
                ["c"] = Json.Vec(c), ["x"] = Json.Vec(x), ["y"] = Json.Vec(y), ["z"] = Json.Vec(z),
            };
            if (r.HasValue) box["r"] = r.Value;
            return box;
        }

        /// <summary>The drawn boxes of `objects` (every drawn Renderer at or under each: its local bounds under its
        /// transform), with each box's centre and half axes in `raw`; false past Cap.</summary>
        public static bool Boxes(List<GameObject> objects, List<Dictionary<string, object>> boxes, List<Vector3[]> raw)
        {
            foreach (var go in objects)
                foreach (var r in go.GetComponentsInChildren<Renderer>(false))
                {
                    if (!Find.Drawn(r) || Find.IsOwn(r)) continue;
                    var local = r.localBounds;
                    if (local.size == Vector3.zero) continue;
                    var tr = r.transform;
                    var c = tr.TransformPoint(local.center);
                    var x = tr.TransformVector(new Vector3(local.extents.x, 0f, 0f));
                    var y = tr.TransformVector(new Vector3(0f, local.extents.y, 0f));
                    var z = tr.TransformVector(new Vector3(0f, 0f, local.extents.z));
                    boxes.Add(Box(c, x, y, z));
                    raw.Add(new[] { c, x, y, z });
                    if (boxes.Count > Cap) return false;
                }
            return true;
        }

        /// <summary>Every box's 27 lattice points, in box order.</summary>
        public static List<Vector3> Points(List<Vector3[]> raw)
        {
            var out_ = new List<Vector3>(raw.Count * 27);
            foreach (var b in raw)
                foreach (var i in Lattice)
                    foreach (var j in Lattice)
                        foreach (var k in Lattice)
                            out_.Add(b[0] + b[1] * i + b[2] * j + b[3] * k);
            return out_;
        }

        /// <summary>At most Rays of `points`, evenly picked.</summary>
        public static List<Vector3> Thinned(List<Vector3> points)
        {
            if (points.Count <= Rays) return points;
            var out_ = new List<Vector3>(Rays);
            var step = (double)points.Count / Rays;
            for (var i = 0; i < Rays; i++) out_.Add(points[(int)(i * step)]);
            return out_;
        }

#if TASKPROBE_PHYSICS
        static RaycastHit[] hits = new RaycastHit[64];
#endif

        /// <summary>Whether a collider that isn't a trigger (nor on the Ignore Raycast layer) and isn't at or under one of
        /// `through` meets the ray from `from` to `to`. Without the physics module nothing can.</summary>
        public static bool Blocked(Vector3 from, Vector3 to, List<Transform> through)
        {
#if TASKPROBE_PHYSICS
            var d = to - from;
            var length = d.magnitude;
            if (length < 1e-5f) return false;
            var n = Physics.RaycastNonAlloc(from, d / length, hits, length, Physics.DefaultRaycastLayers, QueryTriggerInteraction.Ignore);
            while (n == hits.Length)
            {
                hits = new RaycastHit[hits.Length * 2];
                n = Physics.RaycastNonAlloc(from, d / length, hits, length, Physics.DefaultRaycastLayers, QueryTriggerInteraction.Ignore);
            }
            for (var i = 0; i < n; i++)
            {
                var c = hits[i].collider;
                if (c == null) continue;
                var skip = false;
                foreach (var t in through)
                    if (t != null && c.transform.IsChildOf(t)) { skip = true; break; }
                if (!skip) return true;
            }
#endif
            return false;
        }

        /// <summary>The camera as the checker projects with it: {at, forward, right, up, tan: [x, y]} (tangents of the
        /// half angles), or "ortho": [half width, half height].</summary>
        public static Dictionary<string, object> View(Camera cam)
        {
            var tr = cam.transform;
            var view = new Dictionary<string, object>(StringComparer.Ordinal)
            {
                ["at"] = Json.Vec(tr.position), ["forward"] = Json.Vec(tr.forward), ["right"] = Json.Vec(tr.right),
                ["up"] = Json.Vec(tr.up),
            };
            if (cam.orthographic)
                view["ortho"] = new List<object> { (double)cam.orthographicSize * cam.aspect, (double)cam.orthographicSize };
            else
            {
                var t = Math.Tan(cam.fieldOfView * Mathf.Deg2Rad / 2.0);
                view["tan"] = new List<object> { t * cam.aspect, t };
            }
            return view;
        }

        public static bool InView(Camera cam, Vector3 p)
        {
            var v = cam.WorldToViewportPoint(p);
            return v.z > 0f && v.x >= 0f && v.x <= 1f && v.y >= 0f && v.y <= 1f;
        }

        /// <summary>An object's collision shapes (every enabled Collider at or under it that isn't a trigger), each
        /// {c, x, y, z, r}: a box, a segment (a capsule) or a point (a sphere) swept by a radius; a mesh collider or
        /// another kind as its bounds' box (a mesh's local bounds, else the world bounds). An object with no collider at
        /// all: each drawn part's box, turned with it (a mesh's local bounds, another renderer's world bounds).</summary>
        public static List<Dictionary<string, object>> Shapes(GameObject go)
        {
            var out_ = new List<Dictionary<string, object>>();
#if TASKPROBE_PHYSICS
            foreach (var col in go.GetComponentsInChildren<Collider>(false))
            {
                if (!col.enabled || col.isTrigger || Find.IsOwn(col)) continue;
                var tr = col.transform;
                var s = tr.lossyScale;
                var abs = new Vector3(Math.Abs(s.x), Math.Abs(s.y), Math.Abs(s.z));
                switch (col)
                {
                    case BoxCollider b:
                        out_.Add(Box(tr.TransformPoint(b.center), tr.TransformVector(new Vector3(b.size.x / 2f, 0f, 0f)),
                            tr.TransformVector(new Vector3(0f, b.size.y / 2f, 0f)), tr.TransformVector(new Vector3(0f, 0f, b.size.z / 2f)), 0.0));
                        break;
                    case SphereCollider sp:
                        out_.Add(Box(tr.TransformPoint(sp.center), Vector3.zero, Vector3.zero, Vector3.zero,
                            sp.radius * Math.Max(abs.x, Math.Max(abs.y, abs.z))));
                        break;
                    case CapsuleCollider cap:
                    {
                        var axis = cap.direction == 0 ? Vector3.right : cap.direction == 1 ? Vector3.up : Vector3.forward;
                        var across = cap.direction == 0 ? Math.Max(abs.y, abs.z) : cap.direction == 1 ? Math.Max(abs.x, abs.z) : Math.Max(abs.x, abs.y);
                        var along = cap.direction == 0 ? abs.x : cap.direction == 1 ? abs.y : abs.z;
                        var r = cap.radius * across;
                        var half = Math.Max(cap.height * along / 2.0 - r, 0.0);
                        var dir = tr.TransformDirection(axis).normalized * (float)half;
                        out_.Add(Box(tr.TransformPoint(cap.center), dir, Vector3.zero, Vector3.zero, r));
                        break;
                    }
                    case MeshCollider mc when mc.sharedMesh != null:
                    {
                        var local = mc.sharedMesh.bounds;
                        out_.Add(Box(tr.TransformPoint(local.center), tr.TransformVector(new Vector3(local.extents.x, 0f, 0f)),
                            tr.TransformVector(new Vector3(0f, local.extents.y, 0f)), tr.TransformVector(new Vector3(0f, 0f, local.extents.z)), 0.0));
                        break;
                    }
                    default:
                    {
                        var w = col.bounds;
                        out_.Add(Box(w.center, new Vector3(w.extents.x, 0f, 0f), new Vector3(0f, w.extents.y, 0f), new Vector3(0f, 0f, w.extents.z), 0.0));
                        break;
                    }
                }
            }
#endif
            if (out_.Count > 0) return out_;
            // none: each drawn part by its own box, turned with it (an object the game makes solid by its own code)
            foreach (var rd in go.GetComponentsInChildren<Renderer>(false))
            {
                if (!rd.enabled || Find.IsOwn(rd)) continue;
                var tr = rd.transform;
                if (rd is MeshRenderer && rd.TryGetComponent<MeshFilter>(out var mf) && mf.sharedMesh != null)
                {
                    var local = mf.sharedMesh.bounds;
                    out_.Add(Box(tr.TransformPoint(local.center), tr.TransformVector(new Vector3(local.extents.x, 0f, 0f)),
                        tr.TransformVector(new Vector3(0f, local.extents.y, 0f)), tr.TransformVector(new Vector3(0f, 0f, local.extents.z)), 0.0));
                }
                else
                {
                    var w = rd.bounds;
                    out_.Add(Box(w.center, new Vector3(w.extents.x, 0f, 0f), new Vector3(0f, w.extents.y, 0f), new Vector3(0f, 0f, w.extents.z), 0.0));
                }
            }
            return out_;
        }

        /// <summary>`objects` without those under another of them (a child of a matched object is part of it).</summary>
        public static List<GameObject> Tops(List<GameObject> objects)
        {
            var set = new HashSet<GameObject>(objects);
            var out_ = new List<GameObject>();
            foreach (var go in objects)
            {
                var under = false;
                for (var t = go.transform.parent; t != null && !under; t = t.parent)
                    under = set.Contains(t.gameObject);
                if (!under) out_.Add(go);
            }
            return out_;
        }
    }
}
