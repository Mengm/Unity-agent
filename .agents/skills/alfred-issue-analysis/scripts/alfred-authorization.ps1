function Get-AlfredAuthorization {
    $ErrorActionPreference = 'Stop'
    try {
        Add-Type -AssemblyName System.Security
        $store = Join-Path $env:USERPROFILE '.agents/credentials/unity-workflow.json'
        $config = [IO.File]::ReadAllText($store) | ConvertFrom-Json -ErrorAction Stop
        if ($config.version -ne 1) { throw 'Unknown credential format' }
        $blob = [Convert]::FromBase64String($config.protected.alfred)
        $authorization = [Text.Encoding]::UTF8.GetString([Security.Cryptography.ProtectedData]::Unprotect(
            $blob, $null, [Security.Cryptography.DataProtectionScope]::CurrentUser))
    } catch {
        throw 'Run jnpm credentials set alfred or import the encrypted workflow bundle.'
    }
    if ($authorization -cnotmatch '\A[A-Za-z0-9+/]+={0,2}\z') { throw 'Invalid Alfred credential.' }
    $authorization
}
