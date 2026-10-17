---
name: unity-csharp-debugmcp-setup
description: Set up and verify coding-agent Unity C# debugging through VS Code Unity Extension plus DebugMCP. Use when users ask to install, configure, or repair agent-driven Unity C# breakpoints, step debugging, variable inspection, evaluate expression, VS Code attach to Unity Editor, DebugMCP, or Codex MCP debugging setup.
---

# Unity C# DebugMCP Setup

Use this skill to make a coding agent control real Unity C# debugging through:

`Codex -> DebugMCP -> VS Code Debug API -> VS Code Unity debugger (vstuc) -> Unity Editor`

This is for setup and verification. Do not modify game logic. Do not terminate user VS Code or Unity processes unless the user explicitly approves.

## Prerequisites

- Run from repository root.
- Unity Editor is open for `client/` and scripts are compiled.
- VS Code `code` command is available.
- Codex CLI is available.
- Keep DebugMCP bound to loopback only: `127.0.0.1` and `::1`.

## Setup Workflow

1. Confirm Unity Editor and VS Code state.

```powershell
python tools/client_tools/unity-cli/unity_cli.py --json whoami
code --version
code --list-extensions --show-versions | Select-String -Pattern 'vstuc|debugmcp|csdevkit|csharp'
Get-Content client/Packages/manifest.json -TotalCount 220
```

Verify `com.unity.ide.visualstudio` exists in `client/Packages/manifest.json`. Do not edit the package manifest unless the user explicitly asks.

2. Install required VS Code extensions idempotently.

```powershell
code --install-extension VisualStudioToolsForUnity.vstuc
code --install-extension ozzafar.debugmcpextension
```

3. Ensure `client/.vscode/launch.json`.

```json
{
  "version": "0.2.0",
  "configurations": [
    {
      "name": "Attach to Unity Editor",
      "type": "vstuc",
      "request": "attach",
      "projectPath": "${workspaceFolder}"
    }
  ]
}
```

4. Ensure `client/.vscode/settings.json`.

```json
{
  "debugmcp.serverPort": 3001,
  "debugmcp.timeoutInSeconds": 180,
  "debugmcp.bindHost": [
    "127.0.0.1",
    "::1"
  ]
}
```

Create or edit these files with UTF-8 without BOM and LF line endings.

5. Open the Unity project folder in VS Code.

```powershell
code client
```

Wait for the extension host to activate. Then check DebugMCP:

```powershell
Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
  Where-Object { $_.LocalPort -eq 3001 } |
  Select-Object LocalAddress,LocalPort,OwningProcess
```

If port `3001` is not listening, inspect logs:

```powershell
$logRoot = Join-Path $env:APPDATA 'Code\logs'
Get-ChildItem -Path $logRoot -Recurse -File -ErrorAction SilentlyContinue |
  Where-Object { $_.LastWriteTime -gt (Get-Date).AddHours(-2) } |
  Select-String -Pattern 'DebugMCP|debugmcp|ozzafar|vstuc|Unity|Code is currently being updated' |
  Select-Object -First 160 Path,LineNumber,Line
```

If the log says `Code is currently being updated`, ask the user to close/restart VS Code, then run `code client` again. Do not kill VS Code yourself without approval.

6. Register DebugMCP in Codex.

```powershell
codex mcp add debugmcp --url http://localhost:3001/mcp
codex mcp list
```

The current Codex session may not hot-load newly registered MCP tools. If `tool_search` cannot find DebugMCP tools, continue setup verification with direct HTTP MCP calls or start a fresh Codex session.

7. Verify the MCP endpoint.

```powershell
$headers = @{
  'Content-Type' = 'application/json'
  'Accept' = 'application/json, text/event-stream'
}

$body = '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"codex-probe","version":"1.0"}}}'
Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:3001/mcp' -Method POST -Headers $headers -Body $body -TimeoutSec 10

$body = '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}'
Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:3001/mcp' -Method POST -Headers $headers -Body $body -TimeoutSec 10
```

Expected tools include `start_debugging`, `add_breakpoint`, `clear_all_breakpoints`, `continue_execution`, `get_variables_values`, and `evaluate_expression`.

## Optional End-to-End Smoke Test

Use a harmless existing Editor menu method. In this repository, a known low-impact candidate is:

- File: `client/Assets/Scripts/GameEditor/Tools/MiscTools.cs`
- Menu: `Window/General/DeveloperMode`
- Breakpoint line content: `EditorPrefs.SetBool(PrefKey, !enabled);`

This toggles an EditorPrefs boolean. Restore it afterward by running the same menu once more if the value changed.

1. Add breakpoint through DebugMCP.

```powershell
$headers = @{
  'Content-Type' = 'application/json'
  'Accept' = 'application/json, text/event-stream'
}
$repo = (Get-Location).Path
$smokeFile = Join-Path $repo 'client\Assets\Scripts\GameEditor\Tools\MiscTools.cs'
$clientDir = Join-Path $repo 'client'
$payload = @{
  jsonrpc = '2.0'
  id = 3
  method = 'tools/call'
  params = @{
    name = 'add_breakpoint'
    arguments = @{
      fileFullPath = $smokeFile
      lineContent = 'EditorPrefs.SetBool(PrefKey, !enabled);'
    }
  }
} | ConvertTo-Json -Depth 8
Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:3001/mcp' -Method POST -Headers $headers -Body $payload -TimeoutSec 30
```

2. Start Unity attach.

```powershell
$payload = @{
  jsonrpc = '2.0'
  id = 4
  method = 'tools/call'
  params = @{
    name = 'start_debugging'
    arguments = @{
      fileFullPath = $smokeFile
      workingDirectory = $clientDir
      configurationName = 'Attach to Unity Editor'
    }
  }
} | ConvertTo-Json -Depth 8
Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:3001/mcp' -Method POST -Headers $headers -Body $payload -TimeoutSec 180
```

A timeout response that says the debug session is active is acceptable before the menu is triggered.

3. Trigger the menu.

```powershell
python tools/client_tools/unity-cli/unity_cli.py runmenu "Window/General/DeveloperMode"
```

If this command times out, it may mean the breakpoint was hit and Unity's main thread is paused. Immediately inspect variables.

4. Inspect state.

```powershell
$payload = @{
  jsonrpc = '2.0'
  id = 5
  method = 'tools/call'
  params = @{
    name = 'get_variables_values'
    arguments = @{ scope = 'local' }
  }
} | ConvertTo-Json -Depth 8
Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:3001/mcp' -Method POST -Headers $headers -Body $payload -TimeoutSec 30
```

Success looks like local variables being returned, for example `enabled: false (bool)`.

5. Clean up.

```powershell
foreach ($tool in @('clear_all_breakpoints','continue_execution')) {
  $payload = @{
    jsonrpc = '2.0'
    id = 10
    method = 'tools/call'
    params = @{
      name = $tool
      arguments = @{}
    }
  } | ConvertTo-Json -Depth 8
  Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:3001/mcp' -Method POST -Headers $headers -Body $payload -TimeoutSec 30
}

python tools/client_tools/unity-cli/unity_cli.py --json whoami
```

If the smoke test toggled DeveloperMode, run the menu again after continuing:

```powershell
python tools/client_tools/unity-cli/unity_cli.py runmenu "Window/General/DeveloperMode"
```

## Completion Checklist

- VS Code extensions `VisualStudioToolsForUnity.vstuc` and `ozzafar.debugmcpextension` are installed.
- `client/.vscode/launch.json` has `Attach to Unity Editor`.
- `client/.vscode/settings.json` binds DebugMCP to loopback on port `3001`.
- DebugMCP listens on `127.0.0.1:3001` or `::1:3001`.
- `codex mcp list` includes `debugmcp http://localhost:3001/mcp`.
- `tools/list` returns DebugMCP debugger tools.
- Optional smoke test proves breakpoint hit plus `get_variables_values` or `evaluate_expression`.
- Test breakpoints are cleared and Unity Editor responds to `unity_cli.py --json whoami`.
