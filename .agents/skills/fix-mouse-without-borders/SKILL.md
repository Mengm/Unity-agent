---
name: fix-mouse-without-borders
description: Diagnose and fix PowerToys Mouse Without Borders (无界鼠标) failing to control a remote machine, especially when the remote machine is locked / on the lock screen, or when the connection drops intermittently. Use when the user reports 无界鼠标失效, 锁屏后控制不了, MWB disconnects, or asks to enable MWB service mode.
---

Fix PowerToys Mouse Without Borders when it cannot control a remote machine — most notably when that machine is locked.

## Root cause

Windows isolates the lock screen / login screen / UAC prompt onto the **Winlogon secure desktop**. A normal user-session process has no right to inject input there. By default MWB runs as a plain user process, so:

- Controlling a **locked** machine fails **100% of the time** — not intermittently.
- Every desktop switch (lock, unlock, UAC) tears down the TCP connection, and without service mode it cannot re-establish itself.

The fix is to run MWB via `PowerToys.MouseWithoutBordersService.exe` as **LocalSystem**, which can cross desktops.

**This must be done on BOTH machines.** Fixing only the controlling side does nothing — the locked machine is the one that needs a SYSTEM process to receive the input.

## Prerequisite — upgrade PowerToys to ≥ 0.101 on both machines FIRST

Do this **before** enabling service mode. On PowerToys 0.100.x, turning on service mode triggers a reconnect loop that leaves the peer unusable even in the normal (unlocked) case — a worse state than the bug being fixed. See "Failure mode: reconnect loop" below.

```powershell
winget upgrade --id Microsoft.PowerToys --exact --source winget --accept-package-agreements --accept-source-agreements
```

**Both machines must run the same version.** MWB is sensitive to version mismatch during handshake — an upgraded machine talking to a 0.100.x peer will see the peer close every connection. Upgrading only one side can therefore *create* an outage. If you cannot upgrade both, upgrade neither and leave service mode off.

Per-user installs (`%LOCALAPPDATA%\PowerToys`, `PowerToysUserSetup-*.exe`) upgrade in place and preserve `UseService`, `SecurityKey`, `MachinePool` and the service registration — no re-pairing needed. Back the settings file up anyway before upgrading, since a broken `settings.json` is one of the failure modes here:

```powershell
Copy-Item "$env:LOCALAPPDATA\Microsoft\PowerToys\MouseWithoutBorders\settings.json" "$env:USERPROFILE\Desktop\mwb-settings-backup.json"
```

## Procedure

Run each step, verify, then move on. Steps 1–2 are the actual fix; 3–4 remove the things that cause the "sometimes it just stops working" symptom.

### Step 0 — Diagnose current state

```powershell
$s = "$env:LOCALAPPDATA\Microsoft\PowerToys\MouseWithoutBorders\settings.json"
(Get-Item "$env:LOCALAPPDATA\PowerToys\PowerToys.exe").VersionInfo.FileVersion
(Get-Content $s -Raw | ConvertFrom-Json).properties.UseService.value
Get-CimInstance Win32_Service | Where-Object { $_.PathName -like "*MouseWithoutBorders*" } |
  Select-Object Name, State, StartMode, StartName | Format-List
```

Also check the log for the real symptom. Note this path only holds while service mode is **off** — once it is on, the live logs move to the SYSTEM profile (see "Reading the logs"):

```powershell
$d = "$env:LOCALAPPDATA\Microsoft\PowerToys\MouseWithoutBorders\Logs"
$f = Get-ChildItem $d -Recurse -Filter "*.log" | Sort-Object LastWriteTime -Desc | Select-Object -First 1
Select-String -Path $f.FullName -Pattern "logon = |SaveSettings|New connection from client" |
  Select-Object -Last 20
```

Interpretation:
- Version < `0.101` → upgrade both machines first; do not enable service mode yet.
- `UseService: false` **and** no service registered → this is the lock-screen bug. Proceed.
- `logon = False` on every line → MWB has never reached the Winlogon desktop.
- Repeated `SaveSettings ... being used by another process` → settings.json write conflict (see Step 4).
- `New connection from client` every 1–2 seconds → already in the reconnect loop; see "Failure mode: reconnect loop", not the steps below.

### Step 1 — Enable service mode (GUI, requires UAC)

This step **must** go through the PowerToys UI. Editing `UseService` in settings.json by hand does not register the service.

1. PowerToys 设置 → 无界鼠标 (Mouse Without Borders)
2. Turn on **以服务方式运行 / Use Service**
3. Accept the UAC prompt
4. PowerToys restarts and registers service `PowerToys.MWB.Service` as LocalSystem

Verify — the two main MWB processes must become unreadable to a normal user (that is what proves they are SYSTEM):

```powershell
Get-CimInstance Win32_Process -Filter "Name like '%MouseWithoutBorders%'" | ForEach-Object {
  $o = Invoke-CimMethod -InputObject $_ -MethodName GetOwner -ErrorAction SilentlyContinue
  $owner = if ($o.User) { "$($o.Domain)\$($o.User)" } else { "<denied = SYSTEM>" }
  [PSCustomObject]@{ PID=$_.ProcessId; Name=$_.Name; Owner=$owner }
} | Format-Table -AutoSize
```

Expected: `PowerToys.MouseWithoutBorders.exe` ×2 → `<denied = SYSTEM>`; `...Helper.exe` → your normal user account. Helper staying as the user is correct, not a failure.

**Do not** judge elevation with `try { $_.Path } catch {}` — for these processes `.Path` returns empty without throwing, so that test reports "user" for a SYSTEM process. Use `GetOwner` and check `ReturnValue=2`.

### Step 2 — Set the service to auto-start

The service registers as `DEMAND_START` (manual), so it does not come up after a reboot and lock-screen control silently regresses. Requires admin:

```powershell
sc.exe config PowerToys.MWB.Service start= auto
```

Note the space after `start=` — `sc.exe` requires it.

Verify: `(Get-CimInstance Win32_Service -Filter "Name='PowerToys.MWB.Service'").StartMode` → `Auto`.

`State: Stopped` here is **normal and not a problem**. The service's job is to spawn the SYSTEM-level MWB processes; once they are running it exits.

### Step 3 — Disable NIC power saving

Windows powering down the NIC while idle causes the intermittent drops. On Intel I219 and similar, `Set-NetAdapterPowerManagement` fails with `A device attached to the system is not functioning` — a driver quirk. Write the registry directly instead (admin):

```powershell
$base = "HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e972-e325-11ce-bfc1-08002be10318}"
Get-ChildItem $base | ForEach-Object {
  $p = Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue
  if ($p.DriverDesc -like "*Ethernet*" -or $p.DriverDesc -like "*Wi-Fi*" -or $p.DriverDesc -like "*Wireless*") {
    Set-ItemProperty $_.PSPath -Name PnPCapabilities -Value 24 -Type DWord
    "set: $($_.PSChildName) $($p.DriverDesc)"
  }
}
```

`24` = do not let the computer turn off this device, and do not let it wake the computer. Match `DriverDesc` against the machine's actual adapter — enumerate first if unsure; the subkey is usually `0000` but do not assume.

Apply it by restarting the adapter (**drops the network for a few seconds**; get the adapter name from `Get-NetAdapter -Physical`):

```powershell
Restart-NetAdapter -Name "<AdapterName>" -Confirm:$false
```

Then poll until it is back — do not assume it returns instantly:

```powershell
foreach ($i in 1..30) {
  if ((Get-NetAdapter -Name "<AdapterName>").Status -eq "Up") { "up after $i s"; break }
  Start-Sleep 1
}
```

Verify `PnPCapabilities` now reads `24`. Reading back the whole class key as a non-admin throws `Requested registry access is not allowed` on the `Properties` subkey — that error is noise; the value line above it is the real result.

### Step 4 — settings.json write conflict

If Step 0 showed repeated `SaveSettings ... being used by another process`, multiple MWB instances are fighting over the same file. It corrupts `MachinePool`, so the machines "forget" each other and handshakes keep failing.

On 0.100.x, **service mode makes this worse, not better** — you go from two writers (main + Helper) to three (SYSTEM main ×2 + user-session Helper), all writing the same `C:\Users\<you>\AppData\Local\Microsoft\PowerToys\MouseWithoutBorders\settings.json`. Upgrading to ≥ 0.101 is what actually stops it.

Do not expect enabling service mode to clear this on its own, and do not judge it from the first minute of logs after a restart — the counters start at zero and take a few minutes to reveal the real rate.

## Failure mode: reconnect loop

The symptom that looks like "the peer went away": you cannot control the other machine **at all**, locked or not, even though the network is fine.

Confirm it is this and not a network problem:

```powershell
Test-NetConnection -ComputerName <peer-ip> -Port 15100 | Select-Object TcpTestSucceeded
Get-NetTCPConnection -RemoteAddress <peer-ip> | Select-Object LocalPort,RemotePort,State
```

If `TcpTestSucceeded = True` but the MWB connection is absent or its `LocalPort` changes on every check, the transport is healthy and MWB is failing at the application layer. Then count events in the logs (see below). The signature is `New connection from client: [PEER]` firing every 1–2 seconds, each immediately followed by `远程主机强迫关闭了一个现有的连接` / "remote host forcibly closed", plus `*** Active Desktop <> My Desktop` and repeated `hooks installed/reinstalled`.

**Restarting MWB does not fix this.** It resets the counters and the loop resumes within a minute. Verified: killing all MWB processes and restarting the service reproduced the identical rate immediately. The fix is the version upgrade.

Note **which side is closing the connection**. If every disconnect message says the *remote* host closed it, your local side is not the culprit — look at the peer's version, `UseService`, and `SecurityKey` before touching anything else locally.

## Reading the logs

Under service mode the logs move. The user-profile log stops updating and the live logs are under the SYSTEM profile, one GUID-prefixed file per instance — reading them needs admin:

```
C:\Windows\System32\config\systemprofile\AppData\Local\Microsoft\PowerToys\MouseWithoutBorders\Logs\<version>\
```

Several files there are one-line `*** Second instance, exiting...` stubs; ignore them and work with the ones that keep growing. The two real instances are distinguishable by `logon = True` (Winlogon desktop) vs `logon = False` (Default desktop).

Quantify rather than eyeball — the file is full of benign `(This is expected when the remote machine closes the connection during desktop switch or reconnection.)` noise:

```powershell
$c = Get-Content <logfile>
'NewConn='   + ($c | Select-String 'New connection from client').Count +
'  Hooks='   + ($c | Select-String 'hooks installed/reinstalled').Count +
'  Desktop=' + ($c | Select-String 'Active Desktop').Count +
'  SaveErr='  + ($c | Select-String 'SaveSettings').Count +
'  logonTrue=' + ($c | Select-String 'logon = True').Count +
'  logonFalse=' + ($c | Select-String 'logon = False').Count
```

**Sample at least twice, 60+ seconds apart, and compare deltas.** A single snapshot cannot distinguish "healthy, counts frozen" from "looping, counts climbing". Healthy after an upgrade looks like `NewConn` and `SaveErr` going completely flat across samples, while `Hooks` / `Active Desktop` may still tick roughly once a minute — that residual desktop-switch churn is tolerable and does not block control.

Log text is GBK-encoded Chinese on zh-CN systems and renders as mojibake when read as UTF-8. Match on the English fragments (`New connection from client`, `Active Desktop`, `SaveSettings`) instead of the Chinese error text.

## Running elevated steps non-interactively

Steps 2 and 3 need admin. When the session is not elevated, relay through a base64-encoded elevated child and read results back from a log file — the child's stdout is not captured:

```powershell
$script = @'
$log = "$env:TEMP\mwb-fix.log"
sc.exe config PowerToys.MWB.Service start= auto 2>&1 | Out-File $log -Encoding utf8
# ...NIC registry writes here, appending to $log...
'@
$b64 = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($script))
Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile","-NonInteractive","-EncodedCommand",$b64 -Wait
Get-Content "$env:TEMP\mwb-fix.log"
```

Wrap each action in `try/catch` writing to the log, so one failure does not silently abort the rest.

**Prefer a script file over `-EncodedCommand` for anything non-trivial.** Building the payload inline is fragile: a here-string containing `$env:TEMP\...` or `Remove-Item` can trip the agent's own path-safety guard before it ever reaches PowerShell, failing with confusing errors like `Remove-Item on system path '\$' is blocked`. Write the script with the Write tool, then:

```powershell
Start-Process powershell.exe -Verb RunAs -ArgumentList `
  "-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File","$env:TEMP\mwb-step.ps1" -Wait
Get-Content -LiteralPath "$env:TEMP\mwb-step.log" -Encoding UTF8
```

Inside the script use `Join-Path $env:TEMP 'name.log'` and `Remove-Item -LiteralPath`. Read results back with `-Encoding UTF8` or Chinese log text comes back as mojibake.

## Final verification

```powershell
$s = "$env:LOCALAPPDATA\Microsoft\PowerToys\MouseWithoutBorders\settings.json"
$j = Get-Content $s -Raw | ConvertFrom-Json
"UseService  : $($j.properties.UseService.value)"
"SecurityKey : $($j.properties.SecurityKey.value)"
"MachinePool : $($j.properties.MachinePool.value)"
(Get-CimInstance Win32_Service -Filter "Name='PowerToys.MWB.Service'") |
  Select-Object Name, State, StartMode, StartName | Format-List
Get-NetTCPConnection -LocalPort 15100 -State Listen | Select-Object LocalAddress, LocalPort
```

All of these must hold:

| Check | Expected |
|---|---|
| PowerToys version | ≥ `0.101`, **same on both machines** |
| `UseService` | `True` |
| Service `StartName` | `LocalSystem` |
| Service `StartMode` | `Auto` |
| MWB main processes | owner query denied (= SYSTEM) |
| `PnPCapabilities` | `24` |
| Port 15100 | Listening |
| `SecurityKey` / `MachinePool` | unchanged from before the fix |
| `NewConn` / `SaveErr` deltas | flat across two samples ≥ 60 s apart |

If `SecurityKey` survived, pairing is intact and there is no need to re-pair.

## Real-world confirmation

Do not try to conclude success from the logs. Under service mode the Winlogon-side instance reports `logon = True` continuously, whether or not anyone has locked the screen, so that line confirms the instance exists — not that lock-screen control works. Equally, its absence proves nothing.

The only true test:

1. Apply all steps on **both** machines.
2. Move the mouse across while the peer is unlocked — confirm basic control works first.
3. Lock the remote machine.
4. Move the mouse across to it and type.

If it still fails, check the peer before re-touching the local machine: same PowerToys version, `UseService = True`, and an identical `SecurityKey`. Fixing only one side is the most common mistake.

Read-only check to run on the peer:

```powershell
$j = Get-Content "$env:LOCALAPPDATA\Microsoft\PowerToys\MouseWithoutBorders\settings.json" -Raw | ConvertFrom-Json
[PSCustomObject]@{
  PowerToysVer = (Get-Item "$env:LOCALAPPDATA\PowerToys\PowerToys.exe").VersionInfo.FileVersion
  UseService   = $j.properties.UseService.value
  SecurityKey  = $j.properties.SecurityKey.value
  MachinePool  = $j.properties.MachinePool.value
  Service      = (Get-CimInstance Win32_Service -Filter "Name='PowerToys.MWB.Service'").State
}
```

## Notes

- Reference case: PowerToys 0.100.2 → 0.101.2362.0, Windows 11 26200, Intel I219-LM, two machines on the same /23.
- On that case the upgrade is what stopped the reconnect loop and the `SaveSettings` conflict; service mode alone (on 0.100.2) made both worse. Residual `Active Desktop <> My Desktop` churn roughly once a minute remained afterward and did not prevent control.
- The fix is machine-level, unrelated to any repository — do not create a git branch or commit for it.
- Do not change `SecurityKey`, `MachinePool`, or `MachineMatrixString`. Re-pairing is unnecessary and loses the existing configuration.
- Give any change a few minutes before judging it. Several conclusions in the reference case were drawn too early from the first minute of post-restart logs and had to be retracted.
