function Get-WorkflowToken {
    param([Parameter(Mandatory)][ValidateSet('alfred','adp')][string]$Name)
    $ErrorActionPreference = 'Stop'
    Add-Type -AssemblyName System.Security
    $folder = Join-Path $env:USERPROFILE '.agents/credentials'
    $bundle = Join-Path $PSScriptRoot '../unity-workflow.enc'
    $key = Join-Path $PSScriptRoot '../.local/unity-workflow.key'
    if ((Test-Path -LiteralPath $bundle -PathType Leaf) -and (Test-Path -LiteralPath $key -PathType Leaf)) {
        # Only a current-user DPAPI blob crosses the subprocess pipe.
        $encoded = & python -B -X utf8 (Join-Path $PSScriptRoot 'workflow_tokens.py') powershell $Name
        if ($LASTEXITCODE -ne 0 -or -not $encoded) { throw 'Cannot read encrypted workflow bundle.' }
    } else {
        $store = Join-Path $folder 'unity-workflow.json'
        $config = [IO.File]::ReadAllText($store) | ConvertFrom-Json -ErrorAction Stop
        if ($config.version -ne 1) { throw 'Unknown credential format' }
        $encoded = $config.protected.$Name
    }
    $blob = [Convert]::FromBase64String($encoded)
    [Text.Encoding]::UTF8.GetString([Security.Cryptography.ProtectedData]::Unprotect(
        $blob, $null, [Security.Cryptography.DataProtectionScope]::CurrentUser))
}
