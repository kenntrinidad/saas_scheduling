<#
.SYNOPSIS
Creates a standalone Platform Admin in the scheduler's deployed PostgreSQL database.

.EXAMPLE
.\scripts\new-platform-admin.ps1 -Email owner@example.com

.EXAMPLE
.\scripts\new-platform-admin.ps1 -Email owner@example.com -GrantExisting
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidateNotNullOrEmpty()]
    [string]$Email,

    [switch]$GrantExisting
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$secretUrl = Read-Host -Prompt "Paste the scheduler database's Render External Database URL" -AsSecureString
$dbUrl = [System.Net.NetworkCredential]::new('', $secretUrl).Password.Trim()
$connectionUri = $null

if (-not [uri]::TryCreate($dbUrl, [UriKind]::Absolute, [ref]$connectionUri) -or
    $connectionUri.Scheme -notin @('postgres', 'postgresql') -or
    $connectionUri.HostNameType -ne [UriHostNameType]::Dns -or
    -not $connectionUri.Host.EndsWith('.render.com', [StringComparison]::OrdinalIgnoreCase) -or
    $connectionUri.AbsolutePath.Length -lt 2 -or -not $connectionUri.UserInfo) {
    throw 'Paste the full External Database URL from Render. The URL must include the database and its credentials.'
}

$originalUrl = [Environment]::GetEnvironmentVariable('DATABASE_URL', 'Process')
$originalSslMode = [Environment]::GetEnvironmentVariable('PGSSLMODE', 'Process')
$appArguments = @('-B', '-m', 'app.platform_admin', '--email', $Email, '--existing-schema')
if (-not $GrantExisting) {
    $appArguments += '--create-account'
}

Push-Location -LiteralPath $repoRoot
try {
    $env:DATABASE_URL = $dbUrl
    $env:PGSSLMODE = 'require'
    Write-Host "Target database: $($connectionUri.Host)$($connectionUri.AbsolutePath)"
    & python @appArguments
    if ($LASTEXITCODE -ne 0) {
        throw 'Platform Admin setup did not complete. See the message above.'
    }
} finally {
    [Environment]::SetEnvironmentVariable('DATABASE_URL', $originalUrl, 'Process')
    [Environment]::SetEnvironmentVariable('PGSSLMODE', $originalSslMode, 'Process')
    Pop-Location
}
