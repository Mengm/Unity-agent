---
name: push-android
description: Push locally built Android libunity.so to a phone via adb for hot-reload testing. Trigger when the user says "push android", "推送 so", "adb push", "热更引擎", "push so to phone", or wants to deploy a locally compiled Unity Android engine to a device. Also trigger when the user provides just a package name after a build-android completes, implying they want to push the result.
---

# Push Android Engine to Device

Push the locally built `libunity.so` to a connected Android device via adb.

## Usage

```
/push-android <package_name>
```

If no package name is provided, use the last remembered one from memory (`MEMORY.md` field `android-push-package`). If no remembered package exists, ask the user.

## Git Bash / MSYS Pitfall

On Windows Git Bash, MSYS auto-converts `/sdcard/...` paths to local Windows paths, breaking adb commands. Two fixes:
- For `adb shell`: wrap the remote command in **single quotes** — `adb shell 'mkdir -p /sdcard/...'`
- For `adb push`: prefix with `MSYS_NO_PATHCONV=1` — `MSYS_NO_PATHCONV=1 adb push src dest`

## Steps

1. **Resolve package name**
   - If the user provided a package name as an argument, use it
   - Otherwise, check `MEMORY.md` for `android-push-package`
   - If neither exists, ask the user with AskUserQuestion

2. **Locate the so file**
   - Path: `<project_root>/build/AndroidPlayer/Variations/il2cpp/Development/Libs/arm64-v8a/libunity.so`
   - If the file doesn't exist, tell the user and suggest running `/build-android` first

3. **Create target directory on device**
   ```bash
   adb shell mkdir -p /sdcard/Android/data/<package>/files/patch_so/
   ```

4. **Push the file**
   ```bash
   adb push "<project_root>/build/AndroidPlayer/Variations/il2cpp/Development/Libs/arm64-v8a/libunity.so" "/sdcard/Android/data/<package>/files/patch_so/libunity.so"
   ```

5. **Verify**
   ```bash
   adb shell ls -la /sdcard/Android/data/<package>/files/patch_so/libunity.so
   ```
   Confirm the file exists and has a reasonable size (> 1MB).

6. **Remember package name**
   - Save the package name to MEMORY.md under `android-push-package` for next time
   - Only update if the package name is new or different from the stored one

7. **Report result**
   - Print the file size and confirm success
   - Remind the user to restart the app on the device to pick up the new engine
