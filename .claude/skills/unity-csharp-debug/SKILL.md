---
name: unity-csharp-debug
description: Debug Unity C# code through VS Code Unity debugger and DebugMCP. Use when users ask the coding agent to set breakpoints, attach to Unity Editor, hit breakpoints, inspect local/global variables, evaluate expressions, inspect call stacks, step over/into/out, continue execution, or investigate runtime Unity C# behavior.
---

# Unity C# Debug

Use this skill for live Unity C# debugging after the VS Code Unity Extension + DebugMCP setup exists.

Primary chain:

`Codex -> DebugMCP -> VS Code Debug API -> VS Code Unity debugger (vstuc) -> Unity Editor`

If setup is missing or broken, first use `$unity-csharp-debugmcp-setup`.

## Rules

- Do not modify game code just to debug unless the user approves temporary instrumentation.
- Prefer real breakpoints over adding `Debug.Log`.
- Never kill Unity or VS Code without user approval.
- Treat UnityCLI timeouts after triggering a breakpoint as a possible success: Unity's main thread may be paused.
- Keep expressions read-only unless the user explicitly asks to mutate runtime state.
- Remove only breakpoints created during this debug session unless the user asks to clear all.
- Always continue or stop the debug session before finishing if Unity is paused.

## Preflight

1. Confirm Unity Editor is reachable.

```powershell
python tools/client_tools/unity-cli/unity_cli.py --json whoami
```

2. Confirm DebugMCP is listening.

```powershell
Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
  Where-Object { $_.LocalPort -eq 3001 } |
  Select-Object LocalAddress,LocalPort,OwningProcess
```

3. Prefer native DebugMCP tools if Codex exposes them. Search first:

```text
tool_search: debugmcp start_debugging add_breakpoint get_variables_values evaluate_expression step_over
```

If tools are not exposed in the current Codex session, use the HTTP helper below.

## HTTP Fallback Helper

Use this only when DebugMCP tools are not directly callable.

```powershell
function Invoke-DebugMCPTool {
    param(
        [Parameter(Mandatory=$true)][string]$Name,
        [hashtable]$Arguments = @{},
        [int]$Id = 100,
        [int]$TimeoutSec = 30
    )

    $headers = @{
        'Content-Type' = 'application/json'
        'Accept' = 'application/json, text/event-stream'
    }
    $payload = @{
        jsonrpc = '2.0'
        id = $Id
        method = 'tools/call'
        params = @{
            name = $Name
            arguments = $Arguments
        }
    } | ConvertTo-Json -Depth 12

    Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:3001/mcp' -Method POST -Headers $headers -Body $payload -TimeoutSec $TimeoutSec
}
```

Useful endpoint checks:

```powershell
$headers = @{ 'Content-Type'='application/json'; 'Accept'='application/json, text/event-stream' }
$body = '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:3001/mcp' -Method POST -Headers $headers -Body $body -TimeoutSec 10
```

Expected tools: `start_debugging`, `add_breakpoint`, `remove_breakpoint`, `list_breakpoints`, `get_variables_values`, `evaluate_expression`, `step_over`, `step_into`, `step_out`, `continue_execution`, `stop_debugging`.

## Debug Workflow

### 1. Pin Down The Target

Before attaching, identify:

- Source file absolute path.
- Breakpoint line content. DebugMCP's `add_breakpoint` uses `lineContent`, so choose a unique exact line.
- Repro trigger: Unity menu, Play Mode action, test, GM/client operation, or user manual interaction.
- Variables or expressions to inspect.
- Whether stepping is allowed. Avoid stepping over side-effectful lines unless that is the user's intent.

Read the surrounding source before placing breakpoints.

### 2. Set Breakpoints

Native tool form:

```text
add_breakpoint(fileFullPath="<abs path>", lineContent="<exact source line>")
```

HTTP fallback:

```powershell
$repo = (Get-Location).Path
$file = Join-Path $repo 'client\Assets\Scripts\GameEditor\Tools\MiscTools.cs'
Invoke-DebugMCPTool -Name 'add_breakpoint' -Arguments @{
    fileFullPath = $file
    lineContent = 'EditorPrefs.SetBool(PrefKey, !enabled);'
} -TimeoutSec 30
```

Then verify:

```powershell
Invoke-DebugMCPTool -Name 'list_breakpoints'
```

### 3. Attach To Unity Editor

Use the workspace config from `client/.vscode/launch.json`:

```text
start_debugging(
  fileFullPath="<abs path>",
  workingDirectory="<repo>/client",
  configurationName="Attach to Unity Editor"
)
```

HTTP fallback:

```powershell
$clientDir = Join-Path $repo 'client'
Invoke-DebugMCPTool -Name 'start_debugging' -Arguments @{
    fileFullPath = $file
    workingDirectory = $clientDir
    configurationName = 'Attach to Unity Editor'
} -TimeoutSec 180
```

Acceptable result before repro: the response says the debug session is active but did not stop within timeout.

### 4. Trigger The Repro

Use the least invasive trigger available:

- Unity menu:

```powershell
python tools/client_tools/unity-cli/unity_cli.py runmenu "<Menu/Path>"
```

- UnityCLI health check:

```powershell
python tools/client_tools/unity-cli/unity_cli.py --json whoami
```

- User interaction: ask the user to perform the exact click/key/action while attach is active.

If the trigger command times out, inspect variables immediately; the breakpoint may have paused the Editor.

### 5. Inspect Variables

Native tool form:

```text
get_variables_values(scope="local")
get_variables_values(scope="all")
evaluate_expression(expression="<read-only expression>")
```

HTTP fallback:

```powershell
Invoke-DebugMCPTool -Name 'get_variables_values' -Arguments @{ scope = 'local' } -TimeoutSec 30
Invoke-DebugMCPTool -Name 'evaluate_expression' -Arguments @{ expression = 'enabled' } -TimeoutSec 30
```

Good expressions:

- Local variable names.
- Pure property reads.
- Simple boolean/math checks.
- Object identity or count checks.

Avoid expressions that call methods with side effects unless explicitly requested.

### 6. Inspect Call Stack

DebugMCP `2.0.1` does not expose a standalone `get_stack_trace` tool. Use these sources, in order:

1. `stackTrace` returned by `start_debugging` when it stops at a breakpoint.
2. `stackTrace` returned by `step_over`, `step_into`, `step_out`, or `continue_execution` after the next stop.
3. If no stack is available and stepping would change behavior, say so explicitly. Do not invent a stack.

Optional approximation, label it as approximate if used:

```powershell
Invoke-DebugMCPTool -Name 'evaluate_expression' -Arguments @{ expression = 'System.Environment.StackTrace' } -TimeoutSec 30
```

This is a runtime expression result, not the VS Code debugger's formal call stack.

### 7. Step And Continue

Only step when useful for the question being investigated.

```text
step_over()
step_into()
step_out()
continue_execution()
```

HTTP fallback:

```powershell
Invoke-DebugMCPTool -Name 'step_over' -TimeoutSec 30
Invoke-DebugMCPTool -Name 'step_into' -TimeoutSec 30
Invoke-DebugMCPTool -Name 'step_out' -TimeoutSec 30
Invoke-DebugMCPTool -Name 'continue_execution' -TimeoutSec 30
```

After each stop, capture:

- Current file and line.
- Current line content.
- Top meaningful stack frames if present.
- Variables or expressions relevant to the hypothesis.

### 8. Cleanup

Remove session breakpoints, resume or stop, and verify Unity responds.

```powershell
Invoke-DebugMCPTool -Name 'list_breakpoints'
Invoke-DebugMCPTool -Name 'clear_all_breakpoints'
Invoke-DebugMCPTool -Name 'continue_execution' -TimeoutSec 30
python tools/client_tools/unity-cli/unity_cli.py --json whoami
```

If there were pre-existing breakpoints, remove only the breakpoints you added:

```powershell
Invoke-DebugMCPTool -Name 'remove_breakpoint' -Arguments @{
    fileFullPath = '<abs path>'
    line = 123
}
```

## Report Format

Report findings with evidence:

- Breakpoint hit: file and line.
- Variables observed: exact names and values.
- Stack: top relevant frames, or state that DebugMCP did not expose a stack without stepping.
- Steps performed: step over/into/out/continue.
- Conclusion: what the runtime evidence proves or disproves.
- Cleanup: breakpoints removed and Unity responsiveness checked.

