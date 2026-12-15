function Get-AlfredAuthorization {
    $ErrorActionPreference = 'Stop'
    try {
        . (Join-Path $PSScriptRoot '../../jnpm-cli/scripts/workflow-token.ps1')
        $authorization = Get-WorkflowToken -Name alfred
    } catch {
        throw 'Check workflow key and jnpm credentials status, or run jnpm credentials set alfred for local mode.'
    }
    if ($authorization -cnotmatch '\A[A-Za-z0-9+/]+={0,2}\z') { throw 'Invalid Alfred credential.' }
    $authorization
}
