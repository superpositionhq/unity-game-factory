using UnityEngine;

namespace ProbeTests.Objects
{
    // Moves along x at `speed` m/s through its CharacterController until `until` s of game time, then never calls Move
    // again: the controller keeps that last Move's velocity, though it stands still.
    [RequireComponent(typeof(CharacterController))]
    public class ObjMoveThenStop : MonoBehaviour
    {
        public float speed = 3f, until = 2f;
        CharacterController cc;

        void Awake() { cc = GetComponent<CharacterController>(); }

        void Update()
        {
            if (Time.timeSinceLevelLoad < until) cc.Move(new Vector3(speed * Time.deltaTime, 0f, 0f));
        }
    }
}
