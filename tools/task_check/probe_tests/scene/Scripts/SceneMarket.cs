// The market square, for the scene composition measures (frame, sight, shapes, coverage, silhouette): a road, a gate,
// a watchtower, stalls, crates, street lamps, a closed tavern with a hearth inside, a fountain and a player with the
// main camera at eye height. Its layout comes from the command line, -layout <name>: reference, second (the same
// composition built otherwise), and one fake a check must fail: out_of_shot, walled, stall_on_road, crates_sunk,
// lamps_bunched, dark, cut. The same market as the Godot factory's probe tests (market.gd), in Unity.
using System;
using UnityEngine;

namespace ProbeTests.Scenery
{
    public sealed class SceneMarket : MonoBehaviour
    {
        const float RoadHalf = 2f;

        void Awake()
        {
            var layout = "reference";
            var args = Environment.GetCommandLineArgs();
            for (var i = 0; i + 1 < args.Length; i++)
                if (args[i] == "-layout") layout = args[i + 1];
            Debug.Log("MARKET layout " + layout);
            RenderSettings.ambientMode = UnityEngine.Rendering.AmbientMode.Flat;
            RenderSettings.ambientLight = Color.black;
            Box("Ground", "Untagged", new Vector3(0, -0.5f, 0), new Vector3(80, 1, 80));
            Box("Road", "Road", new Vector3(0, 0.05f, 0), new Vector3(40, 0.1f, 2 * RoadHalf));
            Marker("Gate", "Gate", new Vector3(-19, 0, 0));
            Box("GatePostN", "Untagged", new Vector3(-19, 2, 3), new Vector3(0.6f, 4, 0.6f));
            Box("GatePostS", "Untagged", new Vector3(-19, 2, -3), new Vector3(0.6f, 4, 0.6f));
            var tower = new Vector3(10, 6, 8);
            if (layout == "second") tower = new Vector3(14, 6, -6);
            else if (layout == "out_of_shot") tower = new Vector3(-30, 6, 0);
            else if (layout == "cut") tower = new Vector3(-15, 6, 0.5f);
            Box("Watchtower", "Watchtower", tower, new Vector3(3, 12, 3));
            if (layout == "walled") Box("Wall", "Untagged", new Vector3(-6, 5, 3), new Vector3(1, 10, 14));
            var side = layout == "second" ? -1f : 1f;
            var stallZ = side * (RoadHalf + 1f + 0.75f);
            var stalls = layout == "second" ? new[] { -12f, -7f, -2f, 3f } : new[] { -10f, -4f, 2f, 8f };
            foreach (var x in stalls)
                Box("Stall", "Stall", new Vector3(x, 1, layout == "stall_on_road" && x == 2f ? 0.5f : stallZ), new Vector3(2, 2, 1.5f));
            Vector3[] crates = { new Vector3(-14, 0.3f, 6), new Vector3(-12.5f, 0.3f, 6), new Vector3(4, 0.3f, -5), new Vector3(5.5f, 0.3f, -5) };
            if (layout == "second") crates = new[] { new Vector3(12, 0.3f, 4), new Vector3(14, 0.3f, 4), new Vector3(-8, 0.3f, 6) };
            else if (layout == "crates_sunk") crates[1] = new Vector3(-13.7f, 0.3f, 6);
            foreach (var at in crates) Box("Crate", "Prop", at, new Vector3(0.6f, 0.6f, 0.6f));
            var lamps = new[] { -16f, -8f, 0f, 8f, 16f };
            if (layout == "second") lamps = new[] { -15f, -9f, -3f, 3f, 9f, 15f };
            else if (layout == "lamps_bunched") lamps = new[] { -16f, -14.5f, -13f, -11.5f, 16f };
            foreach (var x in lamps) Lamp(new Vector3(x, 0, -side * (RoadHalf + 0.5f)), layout != "dark");
            var room = new Vector3(-6, 0, -14);
            Box("TavernFloor", "Untagged", room + new Vector3(0, 0.05f, 0), new Vector3(6, 0.1f, 6));
            Box("TavernN", "Untagged", room + new Vector3(0, 1.75f, 3), new Vector3(6, 3.5f, 0.3f));
            Box("TavernS", "Untagged", room + new Vector3(0, 1.75f, -3), new Vector3(6, 3.5f, 0.3f));
            Box("TavernE", "Untagged", room + new Vector3(3, 1.75f, 0), new Vector3(0.3f, 3.5f, 6));
            Box("TavernW", "Untagged", room + new Vector3(-3, 1.75f, 0), new Vector3(0.3f, 3.5f, 6));
            Box("TavernRoof", "Untagged", room + new Vector3(0, 3.6f, 0), new Vector3(6.4f, 0.2f, 6.4f));
            Marker("Hearth", "TavernHearth", room + new Vector3(-1.5f, 0, 0));
            Marker("Fountain", "Fountain", new Vector3(0, 0, 8));
            var player = new GameObject("Player") { tag = "Player" };
            player.transform.position = new Vector3(-19, 1, 0);
            var body = player.AddComponent<CharacterController>();
            body.radius = 0.3f;
            body.height = 1.8f;
            var eye = new GameObject("Eye") { tag = "MainCamera" };
            eye.transform.SetParent(player.transform, false);
            eye.transform.localPosition = new Vector3(0, 0.7f, 0);
            eye.AddComponent<Camera>().fieldOfView = 75f;
        }

        static GameObject Box(string name, string tag, Vector3 at, Vector3 size)
        {
            var go = GameObject.CreatePrimitive(PrimitiveType.Cube);
            go.name = name;
            go.tag = tag;
            go.transform.position = at;
            go.transform.localScale = size;
            return go;
        }

        static void Marker(string name, string tag, Vector3 at)
        {
            var go = new GameObject(name) { tag = tag };
            go.transform.position = at;
        }

        static void Lamp(Vector3 at, bool on)
        {
            var pole = Box("Lamp", "StreetLamp", at + new Vector3(0, 1.5f, 0), new Vector3(0.2f, 3, 0.2f));
            var bulb = new GameObject("Bulb");
            bulb.transform.SetParent(pole.transform, false);
            bulb.transform.position = at + new Vector3(0, 3.1f, 0);
            var light = bulb.AddComponent<Light>();
            light.type = LightType.Point;
            light.range = 9f;
            light.intensity = 2f;
            light.shadows = LightShadows.None;
            light.enabled = on;
        }
    }
}
