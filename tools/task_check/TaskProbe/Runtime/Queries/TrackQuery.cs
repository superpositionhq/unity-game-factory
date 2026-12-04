// Opt-in body tracks, sampled on the physics clock. Each sample drains the frames since the previous sample.
// Row: [t, x, y, z, vx, vy, vz, contacts, input, wx, wy, wz, mass]. Metres, seconds and radians.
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
        Sel select;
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
                body.Frames.Add(new object[] { clock, (double)pos.x, (double)pos.y, (double)pos.z,
                    (double)vel.x, (double)vel.y, (double)vel.z, (double)Contacts(go), Probe.Acting ? 1.0 : 0.0,
                    (double)angular.x, (double)angular.y, (double)angular.z, rb != null ? (object)(double)rb.mass : null });
            }
#endif
        }

#if TASKPROBE_PHYSICS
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
            sample["rows"] = rows;
#if TASKPROBE_PHYSICS
            sample["gravity"] = (double)-Physics.gravity.y;
#endif
        }
    }
}
