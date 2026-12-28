function Get-AlfredAuthorization {
    $ErrorActionPreference = 'Stop'
    $credentialPath = Join-Path (Split-Path -Parent $PSScriptRoot) 'alfred.credential.json'
    try {
        $credential = [IO.File]::ReadAllText($credentialPath) | ConvertFrom-Json -ErrorAction Stop
        $username = $credential.username
        $token = $credential.token
    } catch {
        throw 'Run jnpm credentials set alfred or write alfred.credential.json in the skill directory.'
    }
    if ($username -isnot [string] -or $token -isnot [string] -or
        [string]::IsNullOrWhiteSpace($username) -or [string]::IsNullOrWhiteSpace($token) -or
        $username -match '[\r\n:]' -or $token -match '[\r\n]') {
        throw 'Invalid Alfred credential.'
    }
    [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("${username}:${token}"))
}
