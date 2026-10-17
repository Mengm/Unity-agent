using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using UnityEditor;
using UnityEditorInternal;
using UnityEngine;
using UnityEngine.Profiling;

// External validation harness only. Run without -quit; this state machine exits
// after SaveProfile has completed. It never starts or stops the target Player.
public static class CapturePlayerProfile
{
    [Serializable]
    sealed class Result
    {
        public string state, error, startedUtc, captureStartedUtc, savedUtc;
        public string targetIdentifier, destination, startSignal, profileSha256;
        public int targetGuid, requestedFrames, discardInitialFrames;
        public int firstCapturedFrame = -1, lastCapturedFrame = -1;
        public int firstMeasuredFrame = -1, lastMeasuredFrame = -1;
        public string frameConvention = "Profiler history frame_index, inclusive. SaveProfile includes initial discarded frames and in-flight tail; analyze only measured bounds.";
    }

    static Result result;
    static string resultPath, targetMatch;
    static double started, connectedAt, captureStarted, lastArrival, stoppedAt;
    static double armTimeout, captureTimeout;
    static int selectedGuid = -1, expectedGuid, initialFrame = -1, observedLast = -1;
    static int requestedFrames, discardFrames;
    static string phase;
    static MethodInfo localCheck, projectName;
    static bool finishing;

    // Compile/API smoke check only: does not discover or connect to a Player.
    public static void Validate()
    {
        try
        {
            foreach (string name in new[] { "IsIdentifierOnLocalhost", "SetMaxFrameHistoryLength" })
                if (typeof(ProfilerDriver).GetMethod(name, BindingFlags.Static | BindingFlags.NonPublic) == null)
                    throw new NotSupportedException("Required ProfilerDriver API missing: " + name);
            Debug.Log("PLAYER_CAPTURE_VALIDATION_OK Unity=" + Application.unityVersion);
            EditorApplication.Exit(0);
        }
        catch (Exception error) { Debug.LogException(error); EditorApplication.Exit(1); }
    }

    public static void Run()
    {
        try
        {
            var args = ParseArguments();
            string destination = Required(args, "-playerCaptureDestination");
            string signal = Required(args, "-playerCaptureSignal");
            resultPath = Required(args, "-playerCaptureResult");
            targetMatch = Value(args, "-playerCaptureTarget", "");
            // Bind to the GUID printed in this local process's Player.log.
            // The discovery API's localhost test can also admit LAN players.
            expectedGuid = unchecked((int)uint.Parse(Required(args, "-playerCaptureExpectedGuid")));
            requestedFrames = int.Parse(Value(args, "-playerCaptureFrames", "120"));
            discardFrames = int.Parse(Value(args, "-playerCaptureDiscard", "2"));
            armTimeout = double.Parse(Value(args, "-playerCaptureArmTimeout", "1800"), System.Globalization.CultureInfo.InvariantCulture);
            captureTimeout = double.Parse(Value(args, "-playerCaptureTimeout", "120"), System.Globalization.CultureInfo.InvariantCulture);
            if (requestedFrames < 1 || requestedFrames > 1000 || discardFrames < 0 || discardFrames > 60)
                throw new ArgumentException("Frames must be 1..1000; discard must be 0..60.");
            if (!Path.IsPathRooted(destination) || !Path.IsPathRooted(signal) || !Path.IsPathRooted(resultPath))
                throw new ArgumentException("Capture paths must be absolute.");
            if (File.Exists(destination) || File.Exists(resultPath))
                throw new IOException("Refusing to overwrite capture or result.");
            Directory.CreateDirectory(Path.GetDirectoryName(destination));
            localCheck = typeof(ProfilerDriver).GetMethod("IsIdentifierOnLocalhost", BindingFlags.Static | BindingFlags.NonPublic);
            projectName = typeof(ProfilerDriver).GetMethod("GetProjectName", BindingFlags.Static | BindingFlags.NonPublic);
            var setHistory = typeof(ProfilerDriver).GetMethod("SetMaxFrameHistoryLength", BindingFlags.Static | BindingFlags.NonPublic);
            if (localCheck == null || setHistory == null)
                throw new NotSupportedException("Required local Unity 2022.3 ProfilerDriver APIs are unavailable.");
            setHistory.Invoke(null, new object[] { 4096 });
            ConfigureCapture();
            ProfilerDriver.ClearAllFrames();
            result = new Result {
                state = "discovering", startedUtc = DateTime.UtcNow.ToString("o"),
                destination = destination, startSignal = signal,
                requestedFrames = requestedFrames, discardInitialFrames = discardFrames
            };
            started = EditorApplication.timeSinceStartup;
            phase = "discovering";
            WriteResult();
            EditorApplication.update += Update;
            Debug.Log("PLAYER_CAPTURE_DISCOVERING target=" + targetMatch + " signal=" + signal);
        }
        catch (Exception e) { Fail(e); }
    }

    static void Update()
    {
        if (finishing) return;
        try
        {
            double now = EditorApplication.timeSinceStartup;
            if (phase == "discovering")
            {
                if (now - started > Math.Min(armTimeout, 120))
                    throw new TimeoutException("No unique local matching Player discovered within 120 seconds.");
                var matches = new List<int>();
                foreach (int guid in ProfilerDriver.GetAvailableProfilers())
                {
                    if (guid != expectedGuid) continue;
                    string name = ProfilerDriver.GetConnectionIdentifier(guid);
                    if (name.IndexOf("Editor", StringComparison.OrdinalIgnoreCase) >= 0) continue;
                    string project = projectName != null ? (string)projectName.Invoke(null, new object[] { guid }) : "";
                    if (name.IndexOf(targetMatch, StringComparison.OrdinalIgnoreCase) < 0 &&
                        (project ?? "").IndexOf(targetMatch, StringComparison.OrdinalIgnoreCase) < 0) continue;
                    if (!ProfilerDriver.IsIdentifierConnectable(guid)) continue;
                    if (!(bool)localCheck.Invoke(null, new object[] { guid })) continue;
                    matches.Add(guid);
                }
                if (matches.Count > 1)
                {
                    var identifiers = new List<string>();
                    foreach (int match in matches)
                        identifiers.Add(match + ": " + ProfilerDriver.GetConnectionIdentifier(match));
                    throw new InvalidOperationException("Multiple local Players match; use a more specific -playerCaptureTarget: " + string.Join("; ", identifiers.ToArray()));
                }
                if (matches.Count == 0) return;
                selectedGuid = matches[0];
                result.targetGuid = selectedGuid;
                result.targetIdentifier = ProfilerDriver.GetConnectionIdentifier(selectedGuid);
                ProfilerDriver.connectedProfiler = selectedGuid;
                phase = "connecting";
                connectedAt = now;
                return;
            }
            if (phase == "connecting")
            {
                if (now - connectedAt > 30) throw new TimeoutException("Profiler connection handshake timed out.");
                if (ProfilerDriver.connectedProfiler != selectedGuid) return;
                ConfigureCapture();
                phase = result.state = "armed";
                WriteResult();
                Debug.Log("PLAYER_CAPTURE_ARMED target=" + result.targetIdentifier);
            }
            if (ProfilerDriver.connectedProfiler != selectedGuid)
                throw new InvalidOperationException("Target profiler disconnected or changed during capture.");
            if (phase == "armed")
            {
                if (now - started > armTimeout) throw new TimeoutException("Capture start signal timed out.");
                if (!File.Exists(result.startSignal)) return;
                ProfilerDriver.ClearAllFrames();
                initialFrame = observedLast = -1;
                captureStarted = lastArrival = now;
                result.captureStartedUtc = DateTime.UtcNow.ToString("o");
                phase = result.state = "recording";
                ProfilerDriver.enabled = true;
                WriteResult();
                return;
            }
            int first = ProfilerDriver.firstFrameIndex;
            int last = ProfilerDriver.lastFrameIndex;
            if (last >= 0 && last != observedLast)
            {
                observedLast = last;
                lastArrival = now;
                if (initialFrame < 0) initialFrame = first;
            }
            if (initialFrame >= 0 && first != initialFrame)
                throw new InvalidOperationException("Profiler history evicted initial frames; capture is not a fixed complete window.");
            if (phase == "recording")
            {
                if (now - captureStarted > captureTimeout) throw new TimeoutException("Requested frame window was not received in time.");
                if (initialFrame < 0 || last - initialFrame + 1 < requestedFrames + discardFrames) return;
                result.firstMeasuredFrame = initialFrame + discardFrames;
                result.lastMeasuredFrame = result.firstMeasuredFrame + requestedFrames - 1;
                ProfilerDriver.enabled = false;
                stoppedAt = now;
                phase = result.state = "draining";
                WriteResult();
                return;
            }
            if (phase == "draining")
            {
                if (now - stoppedAt < 2 || now - lastArrival < 0.5)
                {
                    if (now - stoppedAt > 15) throw new TimeoutException("Profiler stream did not settle after stop.");
                    return;
                }
                for (int frame = result.firstMeasuredFrame; frame <= result.lastMeasuredFrame; ++frame)
                    using (var view = ProfilerDriver.GetRawFrameDataView(frame, 0))
                        if (!view.valid) throw new InvalidOperationException("Missing received frame " + frame);
                ProfilerDriver.SaveProfile(result.destination);
                if (!File.Exists(result.destination) || new FileInfo(result.destination).Length == 0)
                    throw new IOException("SaveProfile did not produce a nonempty file.");
                result.firstCapturedFrame = first;
                result.lastCapturedFrame = last;
                result.savedUtc = DateTime.UtcNow.ToString("o");
                using (var stream = File.OpenRead(result.destination))
                using (var hash = SHA256.Create())
                    result.profileSha256 = BitConverter.ToString(hash.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
                result.state = "complete";
                WriteResult();
                Debug.Log("PLAYER_CAPTURE_COMPLETE measured=" + result.firstMeasuredFrame + ".." + result.lastMeasuredFrame + " saved=" + result.destination);
                finishing = true;
                EditorApplication.update -= Update;
                EditorApplication.Exit(0);
            }
        }
        catch (Exception e) { Fail(e); }
    }

    static void ConfigureCapture()
    {
        ProfilerDriver.enabled = false;
        ProfilerDriver.profileEditor = false;
        ProfilerDriver.deepProfiling = false;
        ProfilerDriver.memoryRecordMode = ProfilerMemoryRecordMode.None;
        // D3D12 submission markers use the Render category, mapped to the
        // Rendering area by LegacyProfilerModes.cpp. CPU alone omits them.
        foreach (ProfilerArea area in Enum.GetValues(typeof(ProfilerArea)))
            ProfilerDriver.SetAreaEnabled(area, area == ProfilerArea.CPU || area == ProfilerArea.Rendering);
    }

    static Dictionary<string, string> ParseArguments()
    {
        var parsed = new Dictionary<string, string>();
        var args = Environment.GetCommandLineArgs();
        for (int i = 0; i + 1 < args.Length; i++)
            if (args[i].StartsWith("-playerCapture", StringComparison.Ordinal)) parsed[args[i]] = args[++i];
        return parsed;
    }
    static string Value(Dictionary<string, string> args, string key, string fallback)
    { string value; return args.TryGetValue(key, out value) ? value : fallback; }
    static string Required(Dictionary<string, string> args, string key)
    { var value = Value(args, key, null); if (string.IsNullOrEmpty(value)) throw new ArgumentException(key + " is required."); return value; }
    static void WriteResult() { File.WriteAllText(resultPath, JsonUtility.ToJson(result, true)); }
    static void Fail(Exception error)
    {
        finishing = true;
        EditorApplication.update -= Update;
        try { ProfilerDriver.enabled = false; } catch { }
        if (result != null) { result.state = "failed"; result.error = error.ToString(); try { WriteResult(); } catch { } }
        Debug.LogException(error);
        EditorApplication.Exit(1);
    }
}

