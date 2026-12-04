// Opt-in body tracks, sampled on the physics clock. Each sample drains the frames since the previous sample.
// Row: [t, x, y, z, vx, vy, vz, contacts, input, wx, wy, wz, mass]. Metres, seconds and radians.
// A query with "support" (Lab game grader 1.54.0, WP7: unsupported_at_rest) adds [held, pinned, support, sink] (Rest),
// read only while the object moves slower than RestSpeed (nulls otherwise).
using System;
using System.Collections.Generic;
using UnityEngine;

namespace TaskProbe
{
    [ProbeQuery("track")]
    public sealed class TrackQuery : Query
    {
        const int MaxBodies = 16;
        const float Margin = 0.01f;
        const float Reach = 0.01f;  // m: a point of a body's underside this near a collider below it rests on it (tracks.REACH)
        const float RestSpeed = 0.1f;  // m/s: support is read below this speed (tracks.REST_SPEED, 0.02, with room)
        const int Grid = 7;  // columns a side under a body where its support is looked for, and one under its centre of mass
        Sel select;
        bool support;
#if TASKPROBE_PHYSICS
        Joint[] joints;  // the scene's joints, found again at the first read after each sample
#endif
        sealed class Body
        {
            public GameObject Go;
            public string Id;
            public Vector3 Last;
            public bool HasLast;
            public List<object> Frames = new List<object>();
        }
        readonly List<Body> bodies = new List<Body>();
        double clock = -1;

        public override void Load()
        {
            select = Sel.Parse(Json.Obj(Def, "select"), Kind + " " + Id);
            support = Json.Bool(Def, "support");
#if !TASKPROBE_PHYSICS
            Probe.Error(Kind + " " + Id + ": track requires the 3D Physics module");
#endif
        }

        public override void PhysicsFrame(float dt)
        {
#if TASKPROBE_PHYSICS
            if (!(dt > 0)) return;
            clock = clock < 0 ? Probe.Elapsed : clock + dt;
            if (bodies.Count == 0)
                foreach (var go in Find.Objects(select, MaxBodies, out _))
                    bodies.Add(new Body { Go = go, Id = go.name + "#" + go.GetInstanceID() });
            foreach (var body in bodies)
            {
                var go = body.Go;
                if (go == null || !go.activeInHierarchy) continue;
                var pos = go.transform.position;
                var rb = go.GetComponent<Rigidbody>();
                var vel = rb != null && !rb.isKinematic ? rb.linearVelocity
                    : body.HasLast ? (pos - body.Last) / dt : Vector3.zero;
                var angular = rb != null ? rb.angularVelocity : Vector3.zero;
                body.Last = pos;
                body.HasLast = true;
                var row = new List<object> { clock, (double)pos.x, (double)pos.y, (double)pos.z,
                    (double)vel.x, (double)vel.y, (double)vel.z, (double)Contacts(go), Probe.Acting ? 1.0 : 0.0,
                    (double)angular.x, (double)angular.y, (double)angular.z, rb != null ? (object)(double)rb.mass : null };
                if (support) row.AddRange(Rest(go, rb, vel));
                body.Frames.Add(row);
            }
#endif
        }

#if TASKPROBE_PHYSICS
        static bool Held(Rigidbody rb) => rb == null || rb.isKinematic || !rb.useGravity
            || (rb.constraints & RigidbodyConstraints.FreezePositionY) != 0;

        static bool Blocks(Collider own, Collider other) => !Physics.GetIgnoreCollision(own, other)
            && !Physics.GetIgnoreLayerCollision(own.gameObject.layer, other.gameObject.layer);

        /// <summary>[held, pinned, support, sink] (1.54.0): held 1 when physics does not move it down (no Rigidbody,
        /// kinematic, gravity off, its Y frozen); pinned 1 when a joint ties it to the world or to something held;
        /// support, how far (m) its centre of mass lies outside the hull of its support points, -1 with none: the
        /// columns of a Grid x Grid grid over its colliders' bounds (and the one under its centre of mass) where its
        /// underside, below its centre of mass, is within Reach of a collider that blocks it; sink, how deep (m) its
        /// colliders sit in any other collider. Nulls while it moves faster than RestSpeed.</summary>
        object[] Rest(GameObject go, Rigidbody rb, Vector3 vel)
        {
            if (vel.magnitude >= RestSpeed) return new object[] { null, null, null, null };
            if (joints == null) joints = UnityEngine.Object.FindObjectsByType<Joint>(FindObjectsSortMode.None);
            double held = Held(rb) ? 1 : 0, pinned = Pinned(rb) ? 1 : 0;
            var own = new List<Collider>();
            foreach (var c in go.GetComponentsInChildren<Collider>())
                if (c.enabled && !c.isTrigger && c.gameObject.activeInHierarchy) own.Add(c);
            if (own.Count == 0) return new object[] { held, pinned, -1.0, 0.0 };
            var bounds = own[0].bounds;
            foreach (var c in own) bounds.Encapsulate(c.bounds);
            var com = rb != null ? rb.worldCenterOfMass : bounds.center;
            var points = new List<Vector2>();
            for (int k = 0; k <= Grid * Grid; k++)
            {
                var x = k == Grid * Grid ? com.x : Mathf.Lerp(bounds.min.x, bounds.max.x, (k % Grid) / (float)(Grid - 1));
                var z = k == Grid * Grid ? com.z : Mathf.Lerp(bounds.min.z, bounds.max.z, (k / Grid) / (float)(Grid - 1));
                var up = new Ray(new Vector3(x, bounds.min.y - 1f, z), Vector3.up);
                Collider lowest = null;
                var under = Vector3.zero;
                var best = float.PositiveInfinity;
                foreach (var c in own)
                    if (c.Raycast(up, out var hit, bounds.size.y + 2f) && hit.distance < best)
                    {
                        best = hit.distance;
                        under = hit.point;
                        lowest = c;
                    }
                if (lowest == null || under.y > com.y) continue;
                foreach (var hit in Physics.RaycastAll(under + Vector3.up * Reach, Vector3.down, 2 * Reach, ~0,
                    QueryTriggerInteraction.Ignore))
                {
                    if (hit.collider.transform.IsChildOf(go.transform) || !Blocks(lowest, hit.collider)) continue;
                    points.Add(new Vector2(x, z));
                    break;
                }
            }
            double sink = 0;
            foreach (var c in own)
            {
                var b = c.bounds;
                foreach (var other in Physics.OverlapBox(b.center, b.extents, Quaternion.identity, ~0,
                    QueryTriggerInteraction.Ignore))
                {
                    if (other.transform.IsChildOf(go.transform)) continue;
                    if (Physics.ComputePenetration(c, c.transform.position, c.transform.rotation, other,
                        other.transform.position, other.transform.rotation, out _, out var distance))
                        sink = Math.Max(sink, distance);
                }
            }
            return new object[] { held, pinned, points.Count == 0 ? -1.0 : Outside(new Vector2(com.x, com.z), points), sink };
        }

        bool Pinned(Rigidbody rb)
        {
            if (rb == null) return false;
            foreach (var j in joints)
            {
                if (j == null || !j.gameObject.activeInHierarchy) continue;
                var a = j.GetComponent<Rigidbody>();
                var b = j.connectedBody;
                if (a != rb && b != rb) continue;
                var other = a == rb ? b : a;
                if (other == null || Held(other)) return true;
            }
            return false;
        }

        /// <summary>How far c lies outside the convex hull of points (0 inside or on it).</summary>
        static double Outside(Vector2 c, List<Vector2> points)
        {
            points.Sort((p, q) => p.x != q.x ? p.x.CompareTo(q.x) : p.y.CompareTo(q.y));
            var hull = new List<Vector2>();
            for (int pass = 0; pass < 2; pass++)
            {
                var start = hull.Count;
                for (int i = 0; i < points.Count; i++)
                {
                    var p = points[pass == 0 ? i : points.Count - 1 - i];
                    while (hull.Count >= start + 2 && Cross(hull[hull.Count - 2], hull[hull.Count - 1], p) <= 0)
                        hull.RemoveAt(hull.Count - 1);
                    hull.Add(p);
                }
                hull.RemoveAt(hull.Count - 1);
            }
            if (hull.Count == 0) return Vector2.Distance(c, points[0]);
            var inside = hull.Count >= 3;
            var nearest = double.PositiveInfinity;
            for (int i = 0; i < hull.Count; i++)
            {
                var a = hull[i];
                var b = hull[(i + 1) % hull.Count];
                if (hull.Count >= 3 && Cross(a, b, c) < 0) inside = false;
                var ab = b - a;
                var t = ab.sqrMagnitude > 0 ? Mathf.Clamp01(Vector2.Dot(c - a, ab) / ab.sqrMagnitude) : 0f;
                nearest = Math.Min(nearest, Vector2.Distance(c, a + ab * t));
            }
            return inside ? 0.0 : nearest;
        }

        static float Cross(Vector2 o, Vector2 a, Vector2 b) => (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);

        static int Contacts(GameObject go)
        {
            var seen = new HashSet<int>();
            foreach (var own in go.GetComponentsInChildren<Collider>())
            {
                if (!own.enabled || own.isTrigger || !own.gameObject.activeInHierarchy) continue;
                var bounds = own.bounds;
                foreach (var other in Physics.OverlapBox(bounds.center, bounds.extents + Vector3.one * Margin,
                    Quaternion.identity, ~0, QueryTriggerInteraction.Ignore))
                {
                    if (other.transform.IsChildOf(go.transform) || Physics.GetIgnoreCollision(own, other)
                        || Physics.GetIgnoreLayerCollision(own.gameObject.layer, other.gameObject.layer)) continue;
                    var point = other.ClosestPoint(bounds.center);
                    if ((point - own.ClosestPoint(point)).sqrMagnitude > Margin * Margin) continue;
                    seen.Add(other.attachedRigidbody != null ? other.attachedRigidbody.GetInstanceID() : other.GetInstanceID());
                }
            }
            return seen.Count;
        }
#endif

        public override void Sample(double t, Dictionary<string, object> sample)
        {
            var rows = new List<object>();
            foreach (var body in bodies)
            {
                rows.Add(new Dictionary<string, object> { ["name"] = body.Id, ["frames"] = body.Frames });
                body.Frames = new List<object>();
            }
#if TASKPROBE_PHYSICS
            joints = null;
#endif
            sample["rows"] = rows;
#if TASKPROBE_PHYSICS
            sample["gravity"] = (double)-Physics.gravity.y;
#endif
        }
    }
}
