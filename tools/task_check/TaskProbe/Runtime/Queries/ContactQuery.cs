// Opt-in contact (Lab game grader 1.53.0): what the objects `a` selects do where they meet `b` (the objects another
// select matches, or {"static": true}: every collider with no Rigidbody or a kinematic one, not a CharacterController),
// read on the physics clock for each `a` object (the first 16 its select matches at that tick). Each sample drains the
// frames since the previous sample. Row: [t, depth, size, gap, tunnel, step] in metres (contacts.py): depth, how far its
// shapes are sunk into a b collider; size, its smallest extent; gap, how far its shapes are from the nearest b object
// along the line between their centres (null with b static); tunnel, 1 when the path of a shape's centre from where it
// was at the last tick it touched no b collider (the tick before, or before a touch of at most Touched ticks) to where
// it is crosses a b collider, touching none now: it passed through b between ticks (a turn never reads as one); step, how far it moved since the tick before.
// Its shapes are its colliders as the game made
// them, read even when disabled (not its triggers); an object with none is read by each drawn part's own box, turned with it
// (a mesh's bounds; another renderer's world bounds).
using System;
using System.Collections.Generic;
using UnityEngine;

namespace TaskProbe
{
    [ProbeQuery("contact")]
    public sealed class ContactQuery : Query
    {
        const int MaxBodies = 16;  // checks.CONTACT_BODIES
        const int MaxTargets = 16;  // the b objects of a select read at once, at most
        const float Margin = 0.01f;  // m: what is this near an object's shapes touches it
        const int Touched = 2;  // ticks an object may touch b on its way through and still be read as passing through
        Sel a, b;
        bool statics;
        double clock = -1;

        sealed class Body
        {
            public string Id;
            public float Size = -1;
            public List<Shape> Last;  // its shapes at the last tick it touched no b (null: none, or a touch since that was long)
            public int Run;  // the ticks it has touched b since
            public Vector3? At;
            public List<object> Frames = new List<object>();
        }

        readonly Dictionary<int, Body> bodies = new Dictionary<int, Body>();
        readonly List<int> order = new List<int>();

        public override void Load()
        {
            a = Sel.Parse(Json.Obj(Def, "a"), Kind + " " + Id);
            var bDef = Json.Obj(Def, "b");
            statics = Json.Bool(bDef, "static");
            if (!statics) b = Sel.Parse(bDef, Kind + " " + Id);
#if !TASKPROBE_PHYSICS
            Probe.Error(Kind + " " + Id + ": contact requires the 3D Physics module");
#endif
        }

#if TASKPROBE_PHYSICS
        /// <summary>One of an object's shapes, in the world: a box, a sphere or a capsule; the collider itself when it
        /// is on (its penetration read from it), else null (read from the twin).</summary>
        struct Shape
        {
            public int Kind;  // 0 box, 1 sphere, 2 capsule
            public Vector3 Centre, Half, P1, P2;
            public Quaternion Turn;
            public float Radius;
            public Collider Of;
        }

        public override void PhysicsFrame(float dt)
        {
            if (!(dt > 0)) return;
            clock = clock < 0 ? Probe.Elapsed : clock + dt;
            var targets = new List<GameObject>();
            if (!statics)
                foreach (var go in Find.Objects(b, MaxTargets, out _))
                    targets.Add(go);
            foreach (var go in Find.Objects(a, MaxBodies, out _))
            {
                if (go == null || !go.activeInHierarchy || targets.Contains(go)) continue;
                var shapes = Shapes(go);
                if (shapes.Count == 0) continue;
                var key = go.GetInstanceID();
                if (!bodies.TryGetValue(key, out var body))
                {
                    body = new Body { Id = go.name + "#" + key, Size = SizeOf(shapes) };
                    bodies[key] = body;
                    order.Add(key);
                }
                var depth = 0f;
                var touching = false;
                foreach (var s in shapes)
                {
                    var d = Depth(s, go, targets);
                    touching |= d >= 0;
                    depth = Mathf.Max(depth, d);
                }
                object gap = null;
                if (!statics) gap = touching ? 0.0 : Gap(shapes, go, targets);
                var tunnel = 0;
                if (touching)
                {
                    if (++body.Run > Touched) body.Last = null;
                }
                else
                {
                    if (body.Last != null && body.Last.Count == shapes.Count)
                        for (var i = 0; i < shapes.Count && tunnel == 0; i++)
                            if (Crosses(body.Last[i], shapes[i].Centre - body.Last[i].Centre, go, targets)) tunnel = 1;
                    body.Last = shapes;
                    body.Run = 0;
                }
                var at = go.transform.position;
                var step = body.At.HasValue ? Vector3.Distance(at, body.At.Value) : 0f;
                body.At = at;
                body.Frames.Add(new object[] { clock, (double)depth, (double)body.Size, gap, (double)tunnel, (double)step });
            }
        }

        static List<Shape> Shapes(GameObject go)
        {
            var found = new List<Shape>();
            foreach (var c in go.GetComponentsInChildren<Collider>(true))
            {
                if (c.isTrigger || c is CharacterController) continue;
                var t = c.transform;
                var scale = t.lossyScale;
                var abs = new Vector3(Mathf.Abs(scale.x), Mathf.Abs(scale.y), Mathf.Abs(scale.z));
                if (c is BoxCollider box)
                    found.Add(new Shape { Kind = 0, Centre = t.TransformPoint(box.center), Half = Vector3.Scale(box.size, abs) / 2,
                        Turn = t.rotation, Of = On(c) });
                else if (c is SphereCollider sphere)
                    found.Add(new Shape { Kind = 1, Centre = t.TransformPoint(sphere.center),
                        Radius = sphere.radius * Mathf.Max(abs.x, Mathf.Max(abs.y, abs.z)), Turn = t.rotation, Of = On(c) });
                else if (c is CapsuleCollider capsule)
                {
                    var axis = capsule.direction == 0 ? Vector3.right : capsule.direction == 1 ? Vector3.up : Vector3.forward;
                    var across = capsule.direction == 0 ? Mathf.Max(abs.y, abs.z) : capsule.direction == 1 ? Mathf.Max(abs.x, abs.z) : Mathf.Max(abs.x, abs.y);
                    var along = capsule.direction == 0 ? abs.x : capsule.direction == 1 ? abs.y : abs.z;
                    var radius = capsule.radius * across;
                    var half = Mathf.Max(0, capsule.height * along / 2 - radius);
                    var centre = t.TransformPoint(capsule.center);
                    var dir = t.rotation * axis;
                    found.Add(new Shape { Kind = 2, Centre = centre, P1 = centre + dir * half, P2 = centre - dir * half,
                        Radius = radius, Turn = t.rotation, Of = On(c) });
                }
                else if (c.enabled && c.gameObject.activeInHierarchy)
                    found.Add(new Shape { Kind = 0, Centre = c.bounds.center, Half = c.bounds.extents, Turn = Quaternion.identity,
                        Of = c is MeshCollider mesh && mesh.convex ? c : null });
            }
            if (found.Count > 0) return found;
            // none: each drawn part by its own box, turned with it (a body the game makes solid by its own code)
            foreach (var r in go.GetComponentsInChildren<Renderer>())
            {
                if (!r.enabled || !r.gameObject.activeInHierarchy) continue;
                var t = r.transform;
                var local = r is MeshRenderer && r.TryGetComponent<MeshFilter>(out var mf) && mf.sharedMesh != null
                    ? mf.sharedMesh.bounds : (Bounds?)null;
                if (local.HasValue)
                {
                    var scale = t.lossyScale;
                    var abs = new Vector3(Mathf.Abs(scale.x), Mathf.Abs(scale.y), Mathf.Abs(scale.z));
                    found.Add(new Shape { Kind = 0, Centre = t.TransformPoint(local.Value.center),
                        Half = Vector3.Scale(local.Value.extents, abs), Turn = t.rotation });
                }
                else
                    found.Add(new Shape { Kind = 0, Centre = r.bounds.center, Half = r.bounds.extents, Turn = Quaternion.identity });
                if (found.Count >= 8) break;
            }
            return found;
        }

        static Collider On(Collider c) => c.enabled && c.gameObject.activeInHierarchy ? c : null;

        // the twin: colliders of the probe's own, off but for the moment a penetration of a shape whose own collider is
        // off (or that has none) is read from them; no physics step runs while one is on, so nothing touches it
        static GameObject twinObject;
        static BoxCollider twinBox;
        static SphereCollider twinSphere;
        static CapsuleCollider twinCapsule;

        static Collider Twin(Shape s, out Quaternion turn)
        {
            if (twinObject == null)
            {
                twinObject = new GameObject("ContactTwin") { hideFlags = HideFlags.HideAndDontSave, layer = 2 };
                twinObject.transform.position = new Vector3(0, -100000, 0);
                twinBox = twinObject.AddComponent<BoxCollider>();
                twinSphere = twinObject.AddComponent<SphereCollider>();
                twinCapsule = twinObject.AddComponent<CapsuleCollider>();
                twinBox.enabled = twinSphere.enabled = twinCapsule.enabled = false;
            }
            turn = s.Turn;
            if (s.Kind == 1)
            {
                twinSphere.radius = s.Radius;
                return twinSphere;
            }
            if (s.Kind == 2)
            {
                var axis = s.P1 - s.P2;
                turn = axis.sqrMagnitude > 1e-12f ? Quaternion.FromToRotation(Vector3.up, axis) : Quaternion.identity;
                twinCapsule.direction = 1;
                twinCapsule.radius = s.Radius;
                twinCapsule.height = axis.magnitude + 2 * s.Radius;
                return twinCapsule;
            }
            twinBox.size = s.Half * 2;
            return twinBox;
        }

        static float SizeOf(List<Shape> shapes)
        {
            var low = new Vector3(float.MaxValue, float.MaxValue, float.MaxValue);
            var high = -low;
            foreach (var s in shapes)
            {
                var r = s.Kind == 0 ? Abs(s.Turn * new Vector3(s.Half.x, 0, 0)) + Abs(s.Turn * new Vector3(0, s.Half.y, 0)) + Abs(s.Turn * new Vector3(0, 0, s.Half.z))
                    : Vector3.one * s.Radius;
                var ends = s.Kind == 2 ? new[] { s.P1, s.P2 } : new[] { s.Centre };
                foreach (var e in ends)
                {
                    low = Vector3.Min(low, e - r);
                    high = Vector3.Max(high, e + r);
                }
            }
            var size = high - low;
            return Mathf.Max(0, Mathf.Min(size.x, Mathf.Min(size.y, size.z)));
        }

        static Vector3 Abs(Vector3 v) => new Vector3(Mathf.Abs(v.x), Mathf.Abs(v.y), Mathf.Abs(v.z));

        bool IsB(Collider other, GameObject self, List<GameObject> targets)
        {
            if (other == null || other.isTrigger || other.transform.IsChildOf(self.transform)) return false;
            if (statics)
                return !(other is CharacterController) && (other.attachedRigidbody == null || other.attachedRigidbody.isKinematic);
            foreach (var t in targets)
                if (t != null && other.transform.IsChildOf(t.transform)) return true;
            return false;
        }

        static Collider[] Near(Shape s, float grow) =>
            s.Kind == 1 ? Physics.OverlapSphere(s.Centre, s.Radius + grow, ~0, QueryTriggerInteraction.Ignore)
            : s.Kind == 2 ? Physics.OverlapCapsule(s.P1, s.P2, s.Radius + grow, ~0, QueryTriggerInteraction.Ignore)
            : Physics.OverlapBox(s.Centre, s.Half + Vector3.one * grow, s.Turn, ~0, QueryTriggerInteraction.Ignore);

        /// <summary>How far one shape is sunk into a b collider (0 touching); -1 when it touches none.</summary>
        float Depth(Shape s, GameObject self, List<GameObject> targets)
        {
            var deepest = -1f;
            foreach (var other in Near(s, Margin))
            {
                if (!IsB(other, self, targets)) continue;
                deepest = Mathf.Max(deepest, 0);
                if (s.Of != null)
                {
                    if (Physics.ComputePenetration(s.Of, s.Of.transform.position, s.Of.transform.rotation, other,
                            other.transform.position, other.transform.rotation, out _, out var d))
                        deepest = Mathf.Max(deepest, d);
                    continue;
                }
                var twin = Twin(s, out var turn);
                twin.enabled = true;
                try
                {
                    if (Physics.ComputePenetration(twin, s.Centre, turn, other, other.transform.position,
                            other.transform.rotation, out _, out var d))
                        deepest = Mathf.Max(deepest, d);
                }
                finally { twin.enabled = false; }
            }
            return deepest;
        }

        RaycastHit[] Cast(Shape s, Vector3 dir, float distance) =>
            s.Kind == 1 ? Physics.SphereCastAll(s.Centre, s.Radius, dir, distance, ~0, QueryTriggerInteraction.Ignore)
            : s.Kind == 2 ? Physics.CapsuleCastAll(s.P1, s.P2, s.Radius, dir, distance, ~0, QueryTriggerInteraction.Ignore)
            : Physics.BoxCastAll(s.Centre, s.Half, dir, s.Turn, distance, ~0, QueryTriggerInteraction.Ignore);

        /// <summary>How far a shape moves along `motion` before it touches a b collider (0 when it starts on one); null
        /// when it reaches none.</summary>
        float? Reach(Shape s, Vector3 motion, GameObject self, List<GameObject> targets)
        {
            var distance = motion.magnitude;
            if (distance < 1e-6f) return null;
            float? best = null;
            foreach (var hit in Cast(s, motion / distance, distance))
                if (IsB(hit.collider, self, targets) && (best == null || hit.distance < best)) best = hit.distance;
            return best;
        }

        object Gap(List<Shape> shapes, GameObject self, List<GameObject> targets)
        {
            double? best = null;
            foreach (var t in targets)
            {
                if (t == null || !t.activeInHierarchy) continue;
                foreach (var s in shapes)
                {
                    var line = t.transform.position - s.Centre;
                    var d = (double)(Reach(s, line, self, targets) ?? line.magnitude);
                    if (best == null || d < best) best = d;
                }
            }
            return best.HasValue ? (object)best.Value : null;
        }

        /// <summary>Whether the path of a shape's centre from where it was, along `motion`, crosses a b collider (its
        /// turn on the way left out: a body tumbling beside a surface never moves its centre across it).</summary>
        bool Crosses(Shape before, Vector3 motion, GameObject self, List<GameObject> targets)
        {
            var distance = motion.magnitude;
            if (distance < Margin) return false;
            foreach (var hit in Physics.RaycastAll(before.Centre, motion / distance, distance, ~0, QueryTriggerInteraction.Ignore))
                if (IsB(hit.collider, self, targets)) return true;
            return false;
        }
#endif

        public override void Sample(double t, Dictionary<string, object> sample)
        {
            var rows = new List<object>();
            foreach (var key in order)
            {
                var body = bodies[key];
                if (body.Frames.Count == 0) continue;
                rows.Add(new Dictionary<string, object> { ["name"] = body.Id, ["frames"] = body.Frames });
                body.Frames = new List<object>();
            }
            sample["rows"] = rows;
        }
    }
}
