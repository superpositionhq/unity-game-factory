// The scene family's scene (probe_tests/scene): one empty scene with the market's builder, and the tags the market's
// objects carry. The market itself is built at run time from the player's -layout argument (SceneMarket).
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace ProbeTests.Scenery
{
    public static class SceneScenes
    {
        const string Made = "Assets/ProbeTests/scene/Made";
        static readonly string[] Tags = { "Gate", "Watchtower", "Stall", "Road", "StreetLamp", "Prop", "TavernHearth", "Fountain" };

        public static void Build()
        {
            if (!AssetDatabase.IsValidFolder(Made)) AssetDatabase.CreateFolder("Assets/ProbeTests/scene", "Made");
            foreach (var tag in Tags) AddTag(tag);
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            new GameObject("Market").AddComponent<SceneMarket>();
            EditorSceneManager.SaveScene(scene, Made + "/MarketLab.unity");
            AssetDatabase.SaveAssets();
        }

        static void AddTag(string tag)
        {
            var manager = new SerializedObject(AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/TagManager.asset")[0]);
            var tags = manager.FindProperty("tags");
            for (var i = 0; i < tags.arraySize; i++)
                if (tags.GetArrayElementAtIndex(i).stringValue == tag) return;
            tags.InsertArrayElementAtIndex(tags.arraySize);
            tags.GetArrayElementAtIndex(tags.arraySize - 1).stringValue = tag;
            manager.ApplyModifiedProperties();
        }
    }
}
