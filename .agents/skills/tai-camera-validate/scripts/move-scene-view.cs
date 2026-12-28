// Method body for Unity MCP execute_code; do not import into Assets.
const string requestKey = "TAI.Validation.CameraMove.Request";
const string stateKey = "TAI.Validation.CameraMove.State";
const string callbackKey = "TAI.Validation.CameraMove.Callback";
var request = Newtonsoft.Json.Linq.JObject.Parse(UnityEditor.SessionState.GetString(requestKey, "{}"));
var action = (string)request["action"] ?? "status";
var domain = System.AppDomain.CurrentDomain;
var existing = domain.GetData(callbackKey) as UnityEditor.EditorApplication.CallbackFunction;
var state = Newtonsoft.Json.Linq.JObject.Parse(UnityEditor.SessionState.GetString(stateKey, "{\"state\":\"idle\"}"));
if ((string)state["state"] == "running" && existing == null)
{
    state["state"] = "interrupted";
    state["error"] = "Movement callback lost, possibly due to domain reload.";
    UnityEditor.SessionState.SetString(stateKey, state.ToString(Newtonsoft.Json.Formatting.None));
}
if (action == "status") return state;
if (action == "stop")
{
    if (existing != null) UnityEditor.EditorApplication.update -= existing;
    domain.SetData(callbackKey, null);
    state["state"] = "stopped";
    UnityEditor.SessionState.SetString(stateKey, state.ToString(Newtonsoft.Json.Formatting.None));
    return state;
}
if (action != "start") return new { success = false, error = "action must be start, status or stop" };
if (existing != null) return new { success = false, error = "Movement already running; stop or wait first." };
var view = UnityEditor.SceneView.lastActiveSceneView;
if (view == null || view.camera == null || UnityEditor.EditorApplication.isPlayingOrWillChangePlaymode)
    return new { success = false, error = "An active Scene View in Edit Mode is required." };
var target = request["target"] as Newtonsoft.Json.Linq.JObject;
var positionToken = target?["CameraData"]?["position"];
var rotationToken = target?["CameraData"]?["rotation"];
if (positionToken == null || rotationToken == null)
    return new { success = false, error = "target.CameraData.position and rotation are required." };
System.Func<Newtonsoft.Json.Linq.JToken, string, float> number = (value, key) =>
{
    var token = value[key];
    if (token == null) throw new System.ArgumentException("Missing camera component: " + key);
    var result = (float)token;
    if (float.IsNaN(result) || float.IsInfinity(result)) throw new System.ArgumentException("Non-finite camera component.");
    return result;
};
var targetPosition = new UnityEngine.Vector3(number(positionToken, "x"), number(positionToken, "y"), number(positionToken, "z"));
var targetRotation = new UnityEngine.Quaternion(number(rotationToken, "x"), number(rotationToken, "y"), number(rotationToken, "z"), number(rotationToken, "w"));
if (UnityEngine.Quaternion.Dot(targetRotation, targetRotation) < 0.000001f)
    return new { success = false, error = "Zero quaternion is invalid." };
targetRotation = UnityEngine.Quaternion.Normalize(targetRotation);
var duration = (double?)request["duration"] ?? 2.0;
if (double.IsNaN(duration) || double.IsInfinity(duration) || duration < 0 || duration > 120)
    return new { success = false, error = "duration must be 0..120 seconds." };
var originPosition = view.camera.transform.position;
var originRotation = view.camera.transform.rotation;
var sceneHandle = UnityEngine.SceneManagement.SceneManager.GetActiveScene().handle;
var taiWindow = JNGameEditor.SectorEditor.TAIWindow.Instance;
var targetSettings = target["CameraSettings"] as Newtonsoft.Json.Linq.JObject;
if (targetSettings != null)
{
    var settings = view.cameraSettings;
    UnityEngine.JsonUtility.FromJsonOverwrite(targetSettings.ToString(), settings);
    view.cameraSettings = settings;
}
view.in2DMode = (bool?)target["In2DMode"] ?? false;
view.orthographic = (bool?)target["IsOrthographic"] ?? view.orthographic;
view.isRotationLocked = (bool?)target["IsRotationLocked"] ?? view.isRotationLocked;
var started = UnityEditor.EditorApplication.timeSinceStartup;
state = new Newtonsoft.Json.Linq.JObject
{
    ["state"] = "running", ["name"] = (string)target["Name"] ?? "camera",
    ["progress"] = 0, ["duration"] = duration
};
System.Action publish = () => UnityEditor.SessionState.SetString(stateKey, state.ToString(Newtonsoft.Json.Formatting.None));
UnityEditor.EditorApplication.CallbackFunction tick = null;
System.Action<string, string> finish = (result, error) =>
{
    UnityEditor.EditorApplication.update -= tick;
    domain.SetData(callbackKey, null);
    state["state"] = result;
    if (error != null) state["error"] = error;
    publish();
};
tick = () =>
{
    try
    {
        if (view == null || view.camera == null || UnityEditor.EditorApplication.isPlayingOrWillChangePlaymode ||
            UnityEngine.SceneManagement.SceneManager.GetActiveScene().handle != sceneHandle ||
            JNGameEditor.SectorEditor.TAIWindow.Instance != taiWindow)
        {
            finish("interrupted", "Scene, TAI session, window or editor mode changed.");
            return;
        }
        var t = duration == 0 ? 1f : UnityEngine.Mathf.Clamp01((float)((UnityEditor.EditorApplication.timeSinceStartup - started) / duration));
        var eased = t * t * (3f - 2f * t);
        var rotation = UnityEngine.Quaternion.Slerp(originRotation, targetRotation, eased);
        var position = UnityEngine.Vector3.Lerp(originPosition, targetPosition, eased);
        // SceneView renders its camera behind pivot by cameraDistance.
        view.LookAtDirect(position + rotation * UnityEngine.Vector3.forward * view.cameraDistance, rotation, view.size);
        view.Repaint();
        state["progress"] = t;
        if (t >= 1) finish("completed", null);
        else publish();
    }
    catch (System.Exception exception) { finish("failed", exception.Message); }
};
domain.SetData(callbackKey, tick);
UnityEditor.EditorApplication.update += tick;
publish();
return state;
