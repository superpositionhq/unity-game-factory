// The task checker's probe (unity-game-factory tools/task_check): a timed, scripted play of the game for a task
// check. The player is started with the spec file's path in the environment variable PLAY_SPEC_FILE, which the probe
// clears before the first scene loads (an older game: with -taskProbe <spec file>; contract section 5): `shots`
// screenshots evenly over `seconds` of play time, the scripted inputs at their times, the player's position and the
// camera every `every` seconds, the spec's queries sampled with them, then probe.json in `out` and a clean exit.
// Without either it does nothing. The window is 960x540, or the spec's `size` (a mobile game's play: the phone's size, also on a
// display too small to hold it: Window.Oversize; its clock starts once the window is that size).
//
// The play's clock is a fixed 30 fps (Time.captureFramerate): every frame is 1/30 s of play, however fast the machine
// renders, and it counts whether or not the game pauses itself (timeScale 0). It starts once the play's scene has
// loaded, and holds while a scene is still loading (an async load takes real time, not game time; at most ten
// seconds of frames, since a load the game parks never finishes) and during a wait.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace TaskProbe
{
    [DefaultExecutionOrder(-32000)]  // before the game's scripts: this frame's inputs are queued first
    [AddComponentMenu("")]
    public sealed class Probe : MonoBehaviour
    {
        public const int Fps = 30;
        /// <summary>The play's window: 960x540, or the spec's `size` (a mobile game's play, at the phone's size).</summary>
        public static int Width { get; private set; } = 960;
        public static int Height { get; private set; } = 540;
        const int MaxQueries = 256, MaxErrors = 50;
        const int MaxLoadFrames = 10 * Fps;  // the clock holds this long for one load at most
        const string SpecFormat = "unity-probe-play/1", QueriesFormat = "game-probe-queries/1";
        /// <summary>The spec file's path, read from here and cleared, so the game's own code never finds it.</summary>
        public const string SpecEnv = "PLAY_SPEC_FILE";
        static bool specRead;
        static string specPath;
        // the company name Editor/Build.cs gives the checker's build of a scratch copy, and nothing else has
        static readonly Regex OwnCompany = new Regex("^TaskProbe\\.[0-9a-f]{12}$", RegexOptions.CultureInvariant);

        public static Probe Active { get; private set; }
        /// <summary>Goes up before the game's scripts, after their Updates and after their LateUpdates. What is looked
        /// up once for one pass over the scene (the player, a select's order, a render's budget) is kept by it: a
        /// search an input makes before the game's scripts never serves the samples taken after them.</summary>
        public static int Stamp { get; private set; }
        static StreamWriter logFile;

        Dictionary<string, object> spec;
        string outDir, scene;
        double seconds = 20.0, every = 0.5;
        bool killAtEnd;
        int shots;
        bool sound;
        Sel playerSel;
        Inputs inputs;
        readonly List<Query> queries = new List<Query>();
        readonly Dictionary<string, List<object>> measures = new Dictionary<string, List<object>>(StringComparer.Ordinal);
        readonly List<string> errors = new List<string>();
        readonly HashSet<string> errorsSeen = new HashSet<string>(StringComparer.Ordinal);
        readonly List<object> track = new List<object>(), cameraRows = new List<object>(), shotNames = new List<object>();
        readonly List<object> inputsMissed = new List<object>();

        bool started, done, sceneAsked, sized;
        int sizeFrames;
        float sizeSince = -1f;
        bool counted;  // this frame is one of the play's clock (not one of a wait or of a scene loading)
        int frames, framesWaited, shotsTaken, startFrames, loadFrames, errorsLeftOut;
        double nextSample;
        GameObject player;
        Camera view;
        int playerStamp = -1, viewStamp = -1;

        readonly List<string> pendingShots = new List<string>();
        readonly List<FramesQuery> frameQueries = new List<FramesQuery>();
        readonly List<KeyValuePair<Query, Dictionary<string, object>>> pendingFrames = new List<KeyValuePair<Query, Dictionary<string, object>>>();
        Texture2D frameTexture;

        /// <summary>Play time, seconds.</summary>
        public double Elapsed => frames / (double)Fps;
        public bool Acting => inputs != null && inputs.Acting(Elapsed);

        // ---------------------------------------------------------------- start

        /// <summary>At the earliest moment scripts run. On the user's own desktop (a play started by hand, not by the
        /// checker) the window goes away at once; Unity activates it again a little later, so Begin moves it once more.</summary>
        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.SubsystemRegistration)]
        static void Hide()
        {
            if (SpecPath() == null) return;
            // the play's clock is fixed from the first moment (Begin fixes it again): a drop-in of the game's own that
            // leaves the frame rate and the window to whoever fixed the clock (the factory's AutoPlay, a mobile
            // template's window) finds it so before the first scene loads, without a flag of the checker's
            Time.captureFramerate = Fps;
            Application.runInBackground = true;
            Window.MoveAway();
        }

        /// <summary>The play spec's path, read once: SpecEnv's, which is cleared then (the game's code runs after this
        /// subsystem's registration, so it never finds it), else the one after -taskProbe on the command line (an older
        /// game, whose own drop-ins read the flag); "" for the flag with no file after it, null when the player wasn't
        /// started for a play.</summary>
        public static string SpecPath()
        {
            if (specRead) return specPath;
            specRead = true;
            var named = Environment.GetEnvironmentVariable(SpecEnv);
            if (!string.IsNullOrEmpty(named))
            {
                Environment.SetEnvironmentVariable(SpecEnv, null);
                return specPath = named;
            }
            var args = Environment.GetCommandLineArgs();
            var at = Array.FindIndex(args, a => string.Equals(a, "-taskProbe", StringComparison.OrdinalIgnoreCase));
            return specPath = at < 0 ? null : at + 1 < args.Length ? args[at + 1] : "";
        }

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.BeforeSceneLoad)]
        static void Boot()
        {
            var path = SpecPath();
            if (path == null) return;
            Dictionary<string, object> spec = null;
            var why = "no file is named";
            if (path != "")
            {
                try
                {
                    spec = Json.Obj(Json.Parse(File.ReadAllText(path, Encoding.UTF8)));
                    why = spec == null ? "it isn't a JSON object" : Json.Str(spec, "format") != SpecFormat ? "its format isn't " + SpecFormat : null;
                }
                catch (Exception e) { why = e.Message; }
            }
            if (why != null)
            {
                // no play can come of it: the player ends at once, not at the checker's timeout as a game left running
                Debug.LogError("TaskProbe: the play spec" + (path != "" ? " " + path : "") + " couldn't be read: " + why);
#if UNITY_STANDALONE_WIN && !UNITY_EDITOR
                TerminateProcess(GetCurrentProcess(), 2);  // at once: a quit is asked of the game, which may say no
#else
                Application.Quit(2);
#endif
                return;
            }
            var go = new GameObject("TaskProbe");
            DontDestroyOnLoad(go);
            // not an object of the game: its searches (FindObjectsByType and the like leave out what isn't saved) never
            // find the probe, so a game that destroys every object it finds to start over leaves the play running
            go.hideFlags = HideFlags.HideAndDontSave;
            var probe = go.AddComponent<Probe>();
            go.AddComponent<ProbeLate>();
            probe.Begin(spec);
        }

        /// <summary>A round of a play with hidden seeded rounds (its inputs' {"t": 0, "seed": n} row; tools/task_rounds.py):
        /// the game's global random (UnityEngine.Random) seeded with the round's seed before the first scene wakes; the
        /// row sends nothing to the game. A System.Random the game makes keeps its own seed.</summary>
        void SeedRound()
        {
            var rows = Json.Arr(spec, "inputs");
            if (rows == null) return;
            foreach (var item in rows)
            {
                if (!(item is Dictionary<string, object> row) || !row.ContainsKey("seed")) continue;
                roundSeed = (int)Math.Min(Math.Max(Json.Num(row, "seed", 0.0), 0.0), int.MaxValue);
                UnityEngine.Random.InitState(roundSeed);
                return;
            }
        }

        int roundSeed = -1;  // a round's seed (SeedRound); -1: none

        void Begin(Dictionary<string, object> play)
        {
            Active = this;
            spec = play;
            outDir = Json.Str(spec, "out") ?? Path.Combine(Application.persistentDataPath, "TaskProbe");
            // before anything is written: without `out` the play's folder is in the saved data
            var kept = Json.Bool(spec, "keep_saves") ? "the saved data is kept: the play runs after the plays that left it" : ForgetSaves();
            Directory.CreateDirectory(outDir);
            logFile = new StreamWriter(Path.Combine(outDir, "probe.log"), false, new UTF8Encoding(false)) { AutoFlush = true };
            if (kept != null) Log(kept);
            seconds = Math.Min(Math.Max(Json.Num(spec, "seconds", 20.0), 1.0), 1200.0);  // a play up to checks.PLAY_SECONDS (probe 1.7.0)
            killAtEnd = Json.Str(spec, "ends") == "killed";
            every = Math.Min(Math.Max(Json.Num(spec, "every", 0.5), 0.1), 1.0);
            shots = (int)Math.Min(Math.Max(Json.Num(spec, "shots", 4.0), 0.0), 64.0);
            scene = Json.Str(spec, "scene");
            sound = Json.Bool(spec, "sound");
            if (spec.TryGetValue("size", out var size) && Json.TryNumbers(size, 2, out var wh) && wh[0] >= 320 && wh[0] <= 4096
                && wh[1] >= 320 && wh[1] <= 4096)
            {
                Width = (int)wh[0];
                Height = (int)wh[1];
                sized = true;
            }
            if (Json.Obj(spec, "player") is Dictionary<string, object> select)
            {
                playerSel = Sel.Parse(select, "the play's player select");
                playerSel.Player = false;
            }

            Application.runInBackground = true;
            QualitySettings.vSyncCount = 0;
            Time.captureFramerate = Fps;
            Pace(false);
            Window.MoveAway();

            SeedRound();
            LoadQueries();
            inputs = new Inputs(this, Json.Arr(spec, "inputs"), Json.Bool(spec, "touch"));
            inputs.Start();
            Application.quitting += OnQuitting;
            StartCoroutine(AfterUpdates());
            StartCoroutine(EndOfFrames());
            // The play's scene is asked for before the game's first scene has woken up: that scene's objects still get
            // Awake and OnEnable (Unity has already loaded it), but it is replaced before their Start and first Update.
            if (scene != null)
            {
                sceneAsked = true;
                if (SceneUtility.GetBuildIndexByScenePath(scene) < 0) Error("the play's scene " + scene + " isn't in the build: the game's own first scene is played");
                else SceneManager.LoadScene(scene, LoadSceneMode.Single);
            }
            Log(FormattableString.Invariant($"play: {seconds:F1} s, every {every:F2} s, {shots} shot(s), {queries.Count} query(ies), {Width}x{Height}, scene {scene ?? "(the game's own)"}")
                + (Window.OnOwnDesktop() ? ", on its own desktop" : ", on the user's desktop (window moved off-screen)"));
        }

        /// <summary>A fresh start every play but one whose spec says `keep_saves` (a task play that runs after others):
        /// what an earlier play saved (PlayerPrefs, the persistent data folder) is gone. Only ever in the checker's own build of a scratch copy: its company name is "TaskProbe." and 12 hex
        /// digits, so the registry key and the folder are that build's alone, never a game's own. Anything else (the
        /// package copied into a real project, a real game started with -taskProbe) keeps its saved data: the line
        /// for probe.log saying so, else null.</summary>
        static string ForgetSaves()
        {
            var company = Application.companyName ?? "";
            if (!OwnCompany.IsMatch(company)) return "the saved data is kept: '" + company + "' isn't the company name of the checker's build";
            var folder = Application.persistentDataPath ?? "";
            // <user>/AppData/LocalLow/<company>/<product>; Unity writes the company's dot as an underscore
            var owner = Path.GetFileName(Path.GetDirectoryName(folder.TrimEnd('/', '\\')) ?? "");
            if (owner != company.Replace('.', '_') && owner != company) return "the saved data is kept: " + folder + " isn't this build's own folder";
            PlayerPrefs.DeleteAll();
            try
            {
                if (Directory.Exists(folder))
                {
                    // a read-only file would stop the delete half way
                    foreach (var file in Directory.GetFiles(folder, "*", SearchOption.AllDirectories)) File.SetAttributes(file, FileAttributes.Normal);
                    Directory.Delete(folder, true);
                }
                // the folder itself stays: Unity made it when the player started, and a game writes into it as it is
                Directory.CreateDirectory(folder);
            }
            catch (Exception e) { return "the saved data couldn't be cleared: " + e.Message; }
            return null;
        }

        /// <summary>Real-time pacing: on during a wait and a scene load, and always in a play that measures audio (sound
        /// plays in real time); else the play runs as fast as the machine renders.</summary>
        public void Pace(bool realTime)
        {
            Application.targetFrameRate = realTime || sound ? Fps : -1;
        }

        static Dictionary<string, Type> queryKinds;

        /// <summary>Every query kind, by the name its [ProbeQuery] gives it.</summary>
        static Dictionary<string, Type> Kinds()
        {
            if (queryKinds != null) return queryKinds;
            var kinds = new Dictionary<string, Type>(StringComparer.Ordinal);
            Type[] types;
            try { types = typeof(Probe).Assembly.GetTypes(); }
            catch (ReflectionTypeLoadException e) { types = e.Types; }
            foreach (var type in types)
            {
                var mark = type?.GetCustomAttribute<ProbeQueryAttribute>();
                if (mark != null && typeof(Query).IsAssignableFrom(type) && !type.IsAbstract) kinds[mark.Kind] = type;
            }
            return queryKinds = kinds;
        }

        /// <summary>A query of an input's own (a shot that waits for its event: Inputs.StartWatch), made and loaded as
        /// the play's queries are but never sampled with them; null, with an error, when its kind is unknown or it
        /// can't load.</summary>
        internal Query NewQuery(string id, Dictionary<string, object> def)
        {
            var kind = Json.Str(def, "kind", "");
            if (!Kinds().TryGetValue(kind, out var type))
            {
                Error("query '" + id + "': unknown kind '" + kind + "'");
                return null;
            }
            try
            {
                var q = (Query)Activator.CreateInstance(type);
                Fill(q, id, kind, def);
                q.Load();
                return q;
            }
            catch (Exception e)
            {
                Failed(kind + " " + id + ": {0} in Load", e);
                return null;
            }
        }

        void LoadQueries()
        {
            var kinds = Kinds();
            var file = Json.Obj(spec, "queries");
            if (file == null)
            {
                if (spec.TryGetValue("queries", out var given) && given != null) Error("the queries are not a JSON object");
                return;
            }
            var format = Json.Str(file, "format", "");
            if (format != QueriesFormat) { Error("queries format '" + format + "' is not " + QueriesFormat); return; }
            var asked = Json.Arr(file, "queries");
            if (asked == null) { Error("the queries have no queries array"); return; }
            foreach (var item in asked)
            {
                if (!(item is Dictionary<string, object> def)) { Error("a query is not an object"); continue; }
                var id = Json.Str(def, "id", "");
                if (id.Length == 0 || measures.ContainsKey(id)) { Error("a query has a missing or repeated id '" + id + "'"); continue; }
                if (queries.Count >= MaxQueries) { Error("more than " + MaxQueries + " queries: '" + id + "' and later ones dropped"); break; }
                var kind = Json.Str(def, "kind", "");
                Query q = null;
                if (!kinds.TryGetValue(kind, out var type)) Error("query '" + id + "': unknown kind '" + kind + "' (null values)");
                else
                {
                    try
                    {
                        q = (Query)Activator.CreateInstance(type);
                        Fill(q, id, kind, def);
                        q.Load();
                    }
                    catch (Exception e)
                    {
                        Failed(kind + " " + id + ": {0} in Load (null values)", e);
                        q = null;
                    }
                }
                if (q == null) Fill(q = new NoQuery(), id, kind, def);
                queries.Add(q);
                if (q is FramesQuery framesQuery) frameQueries.Add(framesQuery);
                measures[id] = new List<object>();
            }
        }

        void Fill(Query q, string id, string kind, Dictionary<string, object> def)
        {
            q.Id = id;
            q.Kind = kind;
            q.Def = def;
            q.Probe = this;
            foreach (var field in Json.Strings(def, "fields"))
                if (field.Length > 0 && !q.Fields.Contains(field)) q.Fields.Add(field);
        }

        /// <summary>A query the probe can't run (an unknown kind, a definition its kind can't load): null values.</summary>
        sealed class NoQuery : Query
        {
            public override void Sample(double t, Dictionary<string, object> sample) { sample["value"] = null; }
        }

        // ---------------------------------------------------------------- what queries read

        /// <summary>The probe's own objects are never selected.</summary>
        public static bool IsOwn(GameObject go) => Active != null && go != null && go.transform.root == Active.transform;

        /// <summary>The player object (contract section 1), looked up once a pass (Stamp); null when the scene has none.</summary>
        public GameObject Player
        {
            get
            {
                if (playerStamp != Stamp)
                {
                    playerStamp = Stamp;
                    // a play's samples and its end read the player: a select that throws must stop neither
                    try { player = FindPlayer(); }
                    catch (Exception e)
                    {
                        player = null;
                        Failed("the player couldn't be found: {0}", e);
                    }
                }
                return player;
            }
        }

        static readonly Regex ShotName = new Regex("^[a-z_][a-z0-9_]{0,31}$", RegexOptions.CultureInvariant);

        /// <summary>A screenshot now, with the UI, named shot_&lt;name&gt;.png beside the evenly spaced ones (a `shot`
        /// input).</summary>
        public void Shot(string name)
        {
            if (name == null || !ShotName.IsMatch(name)) { Error("a shot named '" + name + "' isn't taken: a letter or _ first, then letters, digits, _"); return; }
#if TASKPROBE_IMAGECONVERSION
            var file = "shot_" + name + ".png";
            pendingShots.Add(file);
            shotNames.Add(file);
            Log(FormattableString.Invariant($"screenshot {file} at {Elapsed:F2} s"));
#else
            Error("screenshots can't be written: the project has no ImageConversion module");
#endif
        }

        /// <summary>The play opens another scene (a `scene` input), as the game's own load does; the clock stands still
        /// while it loads.</summary>
        public void LoadScene(string path)
        {
            if (SceneUtility.GetBuildIndexByScenePath(path) < 0) { Error("the scene " + path + " isn't in the build: no load"); return; }
            SceneManager.LoadScene(path, LoadSceneMode.Single);
            Log(FormattableString.Invariant($"scene {path} loads at {Elapsed:F2} s"));
        }

        GameObject FindPlayer()
        {
            if (playerSel != null) return Find.First(playerSel);
            var found = new List<GameObject>();
            try { found.AddRange(GameObject.FindGameObjectsWithTag("Player")); }
            catch (UnityException) { }  // the project has no such tag
            foreach (var name in new[] { "PlayerInput", "CharacterController" })
            {
                if (found.Count > 0) break;
                var type = Reflect.TypeNamed(name);
                if (type == null || !typeof(Component).IsAssignableFrom(type)) continue;
                foreach (var o in FindObjectsByType(type, FindObjectsSortMode.None))
                    if (o is Component c) found.Add(c.gameObject);
            }
            if (found.Count > 0)
            {
                Find.SortByHierarchy(found);  // of several, the first in the hierarchy: the same one in every play
                return found[0];
            }
            var view = View;
            return view != null ? view.transform.root.gameObject : null;
        }

        /// <summary>The camera the player sees through: the main camera, else the enabled screen camera of highest depth.</summary>
        public Camera View
        {
            get
            {
                if (viewStamp == Stamp) return view;
                viewStamp = Stamp;
                view = Camera.main;
                if (view != null) return view;
                // of several at the highest depth the first in the hierarchy: the same one in every play
                var cameras = new List<Camera>(Camera.allCameras);
                Find.SortByHierarchy(cameras);
                foreach (var c in cameras)
                    if (c.targetTexture == null && (view == null || c.depth > view.depth)) view = c;
                return view;
            }
        }

        /// <summary>Something a query couldn't read; goes to probe.json "query_errors" (once each, at most 50).</summary>
        public void Error(string message)
        {
            if (!errorsSeen.Add(message)) return;  // a query that fails every sample says so once
            Log("error: " + message);
            if (errors.Count < MaxErrors) errors.Add(message);
            else errorsLeftOut++;
        }

        /// <summary>Whether the sample being taken is the play's last: what a query still holds back goes into it.</summary>
        public bool LastSample { get; private set; }

        /// <summary>An input that didn't land (a stage nothing took, a touch on a widget that isn't on screen): one row
        /// of probe.json "inputs_missed", {t, kind, target, why}, and a line of probe.log.</summary>
        public void Missed(double t, string kind, string target, string why)
        {
            target = target ?? "";
            why = why ?? "";
            // a stage that missed is always listed: the checker reads it (the play staged no contact)
            if (inputsMissed.Count < 400 || kind == "pin" || kind == "damage" || kind == "set")
                inputsMissed.Add(new Dictionary<string, object>(StringComparer.Ordinal)
                {
                    ["t"] = t, ["kind"] = kind, ["target"] = target.Length > 200 ? target.Substring(0, 200) : target,
                    ["why"] = why.Length > 1000 ? why.Substring(0, 1000) : why,
                });
            Log(FormattableString.Invariant($"{kind} {target} at {t:F2} s did not land: {why}"));
        }

        /// <summary>An exception out of a query or an input: an error that reads the same each time it happens (`what`
        /// with {0} for the exception's type), and the exception with its stack in probe.log.</summary>
        public void Failed(string what, Exception e)
        {
            if (e is TargetInvocationException && e.InnerException != null) e = e.InnerException;
            var message = what.Replace("{0}", e.GetType().Name) + " (the exception is in probe.log)";
            if (errorsSeen.Contains(message)) return;
            Error(message);
            Log(e.ToString());
        }

        /// <summary>A line in the play's probe.log (beside probe.json), not in the game's own log.</summary>
        public static void Log(string message)
        {
            // numbers as "1.50" whatever the machine's language: the line is read by tools
            try
            {
                logFile?.WriteLine((Active != null ? Active.Elapsed.ToString("F2", CultureInfo.InvariantCulture) : "0.00") + " ["
                                   + Time.realtimeSinceStartup.ToString("F1", CultureInfo.InvariantCulture) + " s] " + message);
            }
            catch { }
        }

        // ---------------------------------------------------------------- the frame, before the game's scripts

        /// <summary>Whether the clock holds this frame for a scene that is still loading. One load holds it for
        /// MaxLoadFrames at most: a load the game parks (allowSceneActivation false, a level kept ready) never
        /// finishes, and the play must.</summary>
        bool Loading()
        {
            var loading = false;
            for (var i = 0; i < SceneManager.sceneCount && !loading; i++) loading = !SceneManager.GetSceneAt(i).isLoaded;
            if (!loading) { loadFrames = 0; return false; }
            if (loadFrames < MaxLoadFrames) { loadFrames++; return true; }
            if (loadFrames++ == MaxLoadFrames)
                Log("a scene has been loading for " + MaxLoadFrames + " frames (a load the game parks never finishes): the play's clock goes on");
            return false;
        }

        void Update()
        {
            if (Active != this) return;  // only the probe Boot made: the script put on an object by hand does nothing
            Stamp++;
            counted = false;
            if (done) return;
#if TASKPROBE_AUDIO
            AudioTap.Follow();  // every frame, before the clock starts too: a listener without its tap is heard
#endif
            if (Time.captureFramerate != Fps) Time.captureFramerate = Fps;
            // with vertical sync on, Unity ignores the target frame rate: a play that measures audio would run at the
            // screen's rate instead of 30 frames a second of real time
            if (QualitySettings.vSyncCount != 0) QualitySettings.vSyncCount = 0;
            var loading = Loading();
            if (!started)
            {
                // the play's scene (asked for in Begin) must be the one in play before the clock starts
                if (scene != null && sceneAsked && SceneUtility.GetBuildIndexByScenePath(scene) >= 0
                    && !string.Equals(SceneManager.GetActiveScene().path, scene, StringComparison.OrdinalIgnoreCase))
                {
                    if (startFrames++ < 600) return;
                    Error("the play's scene " + scene + " didn't become the active scene: playing " + SceneManager.GetActiveScene().path);
                }
                if (loading) return;
                // a play at a size of its own (a mobile game's) starts once its window is that size: the player was
                // started at the display's size where the phone's is larger
                if (sized && !WindowRight())
                {
                    if (sizeSince < 0f) sizeSince = Time.realtimeSinceStartup;
                    if (Time.realtimeSinceStartup - sizeSince < 5f)   // real time: these frames come as fast as they render
                    {
                        if ((sizeFrames++ & 7) == 0) HoldWindow();
                        return;
                    }
                }
                if (sized && !WindowRight())
                    Error(FormattableString.Invariant($"the window is {Screen.width}x{Screen.height}, not {Width}x{Height}: the play goes on at that size"));
                started = true;
                Log("the play's clock starts in " + SceneManager.GetActiveScene().path);
            }
            if (inputs.Waiting)
            {
                Pace(true);  // whatever frame rate the game asked for meanwhile
                inputs.WaitTick();
                FrameQueries();
                return;
            }
            if (loading)
            {
                Pace(true);  // let the loader work in real time; the clock holds
                FrameQueries();  // the game runs on meanwhile, as in a wait
                return;
            }
            Pace(false);
            frames++;
            counted = true;
            FrameQueries();
            inputs.Send(Elapsed);
        }

        /// <summary>After every script's Update and before any LateUpdate: a held player goes back to its spot, so a
        /// camera that follows it in LateUpdate stands where it stands for a player at the spot; and the keys of an
        /// earlier frame go to the control that has the keyboard focus.</summary>
        IEnumerator AfterUpdates()
        {
            while (!done)
            {
                yield return null;
                Stamp++;
                if (!started || done) continue;
                HoldPlayer();
                // a key sent in an earlier frame, to the control that has the keyboard focus (Inputs.TypeKeys)
                try { inputs.TypeKeys(); }
                catch (Exception e) { Failed("inputs: {0} handing a key to the control that has the keyboard focus", e); }
            }
        }

        void HoldPlayer()
        {
            try { inputs.Hold(Elapsed); }
            catch (Exception e) { Failed("inputs: {0} holding the player", e); }
        }

        void FrameQueries()
        {
            foreach (var q in queries)
            {
                try { q.Frame(1f / Fps); }
                catch (Exception e) { Failed(q.Kind + " " + q.Id + ": {0} in Frame", e); }
            }
        }

        void FixedUpdate()
        {
            if (!started || done || !counted) return;
            foreach (var q in queries)
                try { q.PhysicsFrame(Time.fixedDeltaTime); }
                catch (Exception e) { Failed(q.Kind + " " + q.Id + ": {0} in PhysicsFrame", e); }
        }

        // ---------------------------------------------------------------- the frame, after the game's scripts

        internal void Late()
        {
            Stamp++;
            if (done) return;
#if TASKPROBE_AUDIO
            // after the game's scripts as well: Unity takes up a new listener in the frame's audio update, which comes
            // after LateUpdate, so one that came on in this frame has its tap before it is heard
            AudioTap.Follow();
#endif
            // again after the game's scripts: the next frame's time step is taken before any script runs, so a game that
            // sets these in its own Update every frame would else set the play's clock
            if (Time.captureFramerate != Fps) Time.captureFramerate = Fps;
            if (QualitySettings.vSyncCount != 0) QualitySettings.vSyncCount = 0;
            if (!started) return;
            if ((Time.frameCount & 15) == 0)
            {
                if (!WindowRight()) HoldWindow();
                Window.KeepAway();
            }
            var t = Elapsed;
            HoldPlayer();  // after every frame's game logic, the clock running or not: a hold lasts through a wait
            if (!counted) return;  // a frame of a wait or of a scene loading: the clock stands still
            inputs.Watches(t);  // a shot whose event came in this frame is taken at its end
            if (t >= nextSample - 1e-9)
            {
                nextSample += every;
                LastSample = nextSample > seconds + 0.5 + 1e-9;
                TakeSample(t);
            }
            if (shots > 0 && shotsTaken < shots && t >= seconds * (shotsTaken + 0.5) / shots)
            {
#if TASKPROBE_IMAGECONVERSION
                var name = $"shot_{shotsTaken:D2}.png";
                pendingShots.Add(name);
                shotNames.Add(name);
#else
                Error("screenshots can't be written: the project has no ImageConversion module");
#endif
                shotsTaken++;
            }
            if (killAtEnd && t >= seconds - 1e-9)
            {
                // Close the probe files without entering Finish's PlayerPrefs.Save or Application.Quit path.
                Finish("killed", false);
#if UNITY_STANDALONE_WIN && !UNITY_EDITOR
                TerminateProcess(GetCurrentProcess(), 0);
#elif UNITY_STANDALONE_LINUX && !UNITY_EDITOR
                raise(9);  // SIGKILL
#endif
                return;
            }
            if (t >= seconds + 0.5)
            {
                // a sample that reads the frame drawn after it waits for that frame (a few frames at most)
                if ((pendingFrames.Count > 0 || pendingShots.Count > 0) && framesWaited++ < 5) return;
                Finish("time");
            }
        }

        static bool WindowRight() => !Screen.fullScreen && Screen.width == Width && Screen.height == Height;

        /// <summary>The window back at the play's size: Unity's own windowed mode, or, for a size the display can't
        /// hold (a phone held upright), the window sized past the screen (Window.Oversize).</summary>
        void HoldWindow()
        {
            var display = Screen.currentResolution;
            if (sized && !Screen.fullScreen && (display.width < Width || display.height < Height) && Window.Oversize(Width, Height)) return;
            Screen.SetResolution(Width, Height, FullScreenMode.Windowed);
        }

        void TakeSample(double t)
        {
            var who = Player;
            var row = new List<object> { t };
            if (who != null)
            {
                var p = who.transform.position;
                row.Add((double)p.x);
                row.Add((double)p.y);
                row.Add((double)p.z);
            }
            track.Add(row);
            var view = View;
            if (view != null)
            {
                var p = view.transform.position;
                var e = view.transform.eulerAngles;
                cameraRows.Add(new List<object>
                {
                    t, (double)p.x, (double)p.y, (double)p.z, Find.Angle(e.x), Find.Angle(e.y),
                    view.orthographic ? 0.0 : (double)view.fieldOfView,
                });
            }
            foreach (var q in queries)
            {
                var sample = new Dictionary<string, object>(StringComparer.Ordinal) { ["t"] = t };
                try { q.Sample(t, sample); }
                catch (Exception e) { Failed(q.Kind + " " + q.Id + ": {0} in Sample", e); }
                measures[q.Id].Add(sample);
                if (q.Needs != FrameNeed.None) pendingFrames.Add(new KeyValuePair<Query, Dictionary<string, object>>(q, sample));
            }
        }

        // ---------------------------------------------------------------- the frame as drawn

        IEnumerator EndOfFrames()
        {
            var wait = new WaitForEndOfFrame();
            while (!done)
            {
                yield return wait;
                var capture = started && !done && frameQueries.Exists(q => q.WantsFrame(Elapsed));
                if (!capture && pendingShots.Count == 0 && pendingFrames.Count == 0) continue;
                FrameImage frame = null;
                var wantPixels = capture || pendingShots.Count > 0;
                foreach (var pending in pendingFrames)
                    if (pending.Key.Needs == FrameNeed.Pixels) wantPixels = true;
                if (wantPixels)
                {
                    try { frame = ReadFrame(); }
                    catch (Exception e)
                    {
                        // once for each query that needed the pixels, by its kind and id: its measure can then say why
                        // it has no value
                        foreach (var pending in pendingFrames)
                            if (pending.Key.Needs == FrameNeed.Pixels) Failed(pending.Key.Kind + " " + pending.Key.Id + ": {0} reading the frame", e);
                        if (pendingShots.Count > 0) Failed("screenshots: {0} reading the frame", e);
                        if (capture) Failed("frames: {0} reading the frame", e);
                    }
                }
                if (capture && frame != null)
                    foreach (var query in frameQueries)
                        if (query.WantsFrame(Elapsed)) query.Capture(frame);
#if TASKPROBE_IMAGECONVERSION
                if (frame != null)
                    foreach (var name in pendingShots)
                    {
                        try { File.WriteAllBytes(Path.Combine(outDir, name), frameTexture.EncodeToPNG()); }
                        catch (Exception e) { Failed("a screenshot couldn't be written: {0}", e); }
                    }
#endif
                pendingShots.Clear();
                foreach (var pending in pendingFrames)
                {
                    try { pending.Key.FrameDrawn(frame, pending.Value); }
                    catch (Exception e) { Failed(pending.Key.Kind + " " + pending.Key.Id + ": {0} in FrameDrawn", e); }
                }
                pendingFrames.Clear();
            }
        }

        FrameImage ReadFrame()
        {
            int w = Screen.width, h = Screen.height;
            if (frameTexture == null || frameTexture.width != w || frameTexture.height != h)
            {
                if (frameTexture != null) Destroy(frameTexture);
                frameTexture = new Texture2D(w, h, TextureFormat.RGB24, false);  // no alpha: a screenshot is opaque
            }
            frameTexture.ReadPixels(new Rect(0, 0, w, h), 0, 0, false);
            frameTexture.Apply(false);
            return new FrameImage { Width = w, Height = h, Pixels = frameTexture.GetPixels32() };
        }

        // ---------------------------------------------------------------- the end

        void OnQuitting()
        {
            if (!done) Finish("shutdown", false);
        }

        void Finish(string reason, bool quit = true)
        {
            done = true;
            inputs?.Unfired();
            var who = Player;
            var result = new Dictionary<string, object>(StringComparer.Ordinal)
            {
                ["format"] = "unity-probe/1",
                ["ended"] = reason,
                ["seconds"] = Elapsed,
                ["scene"] = SceneManager.GetActiveScene().path,
                ["player"] = who != null ? who.name : null,
                ["inputs_sent"] = (double)(inputs != null ? inputs.Sent : 0),
                ["inputs_missed"] = inputsMissed,
                ["screenshots"] = shotNames,
                ["track"] = track,
                ["camera"] = cameraRows,
            };
            if (roundSeed >= 0) result["seed"] = (double)roundSeed;  // the round's seed, as seeded
            if (queries.Count > 0)
            {
                var all = new Dictionary<string, object>(StringComparer.Ordinal);
                foreach (var kv in measures) all[kv.Key] = kv.Value;
                result["measures"] = all;
            }
            if (errors.Count > 0)
            {
                var said = new List<object>(errors);
                if (errorsLeftOut > 0) said.Add(errorsLeftOut + " more in probe.log");
                result["query_errors"] = said;
            }
            try { File.WriteAllText(Path.Combine(outDir, "probe.json"), Json.Write(result), new UTF8Encoding(false)); }
            catch (Exception e) { Log("probe.json couldn't be written: " + e.Message); }
            Log("the play ended: " + reason);
            try { logFile?.Dispose(); } catch { }
            logFile = null;
            if (!quit) return;
            // what a normal quit writes: the PlayerPrefs a game set without saving them (a play that runs after this
            // one reads them); a game's own OnApplicationQuit is not run
            try { PlayerPrefs.Save(); } catch { }
            // a first session (a spec's `"quit": "game"`): its saved data is what a player's quit leaves, so the game
            // quits as a player's does, its OnApplicationQuit run, on every platform
            if (Json.Str(spec, "quit") == "game")
            {
                Application.Quit(0);
                return;
            }
            // The play is over and its files are written and closed: the process ends here, with exit code 0. The
            // engine's own shutdown is no part of the play, a game may refuse it (Application.wantsToQuit) or hang
            // in it, and on a busy machine it has taken minutes (a player was killed at the checker's timeout four
            // minutes after its play had ended), which nothing in the process can cut short once the scripting
            // runtime is gone. Only ever reached at the end of a play.
#if UNITY_STANDALONE_WIN && !UNITY_EDITOR
            TerminateProcess(GetCurrentProcess(), 0);
#else
            Application.Quit(0);  // the checker builds Windows players only; never a kill of the editor's own process
#endif
        }

#if UNITY_STANDALONE_WIN && !UNITY_EDITOR
        [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();
        [DllImport("kernel32.dll")] static extern bool TerminateProcess(IntPtr process, uint exitCode);
#elif UNITY_STANDALONE_LINUX && !UNITY_EDITOR
        [DllImport("libc.so.6")] static extern int raise(int signal);
#endif
    }
}
