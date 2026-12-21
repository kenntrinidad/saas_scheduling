<#
.SYNOPSIS
Creates a standalone Platform Admin in the scheduler's deployed PostgreSQL database.

.EXAMPLE
.\scripts\new-platform-admin.ps1 -Email owner@example.com

.EXAMPLE
.\scripts\new-platform-admin.ps1 -Email owner@example.com -GrantExisting

.EXAMPLE
.\scripts\new-platform-admin.ps1 -Email owner@example.com -ConnectionParts

.EXAMPLE
.\scripts\new-platform-admin.ps1 -CheckConnection -ConnectionParts

.EXAMPLE
.\scripts\new-platform-admin.ps1 -CheckAccount -ConnectionParts -Email owner@example.com
#>
[CmdletBinding()]
param(
    [string]$Email,

    [switch]$GrantExisting,

    [switch]$ConnectionParts,

    [switch]$CheckConnection,

    [switch]$CheckAccount
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not $CheckConnection -and [string]::IsNullOrWhiteSpace($Email)) {
    throw 'Supply -Email to create or grant access to an admin account.'
}
if (($CheckConnection -and ($GrantExisting -or $CheckAccount)) -or ($CheckAccount -and $GrantExisting)) {
    throw 'Choose one of -CheckConnection, -CheckAccount, or -GrantExisting.'
}

function Test-RenderHost([string]$HostName) {
    return [uri]::CheckHostName($HostName) -eq [UriHostNameType]::Dns -and
        $HostName.EndsWith('.render.com', [StringComparison]::OrdinalIgnoreCase)
}

if ($ConnectionParts) {
    $dbHost = (Read-Host -Prompt 'External hostname from Render (hostname only)').Trim()
    if (-not (Test-RenderHost $dbHost)) {
        Write-Host 'Enter the external hostname ending in .render.com, without a URL, port, or database name.' -ForegroundColor Red
        exit 1
    }

    $dbName = (Read-Host -Prompt 'Database name').Trim()
    $dbUser = (Read-Host -Prompt 'Database username').Trim()
    $secretPassword = Read-Host -Prompt 'Database password' -AsSecureString
    $dbPassword = [System.Net.NetworkCredential]::new('', $secretPassword).Password
    if (-not $dbName -or -not $dbUser -or -not $dbPassword) {
        Write-Host 'Enter the database name, username, and password from Render.' -ForegroundColor Red
        exit 1
    }
    $dbUrl = 'postgresql://{0}:{1}@{2}:5432/{3}' -f
        [uri]::EscapeDataString($dbUser), [uri]::EscapeDataString($dbPassword), $dbHost, [uri]::EscapeDataString($dbName)
    Remove-Variable -Name dbPassword, secretPassword
} else {
    $secretUrl = Read-Host -Prompt "Paste the scheduler database's Render External Database URL" -AsSecureString
    $dbUrl = [System.Net.NetworkCredential]::new('', $secretUrl).Password.Trim().Trim('"', "'")
    Remove-Variable -Name secretUrl
}

$connectionUri = $null
if (-not [uri]::TryCreate($dbUrl, [UriKind]::Absolute, [ref]$connectionUri) -or
    $connectionUri.Scheme -notin @('postgres', 'postgresql')) {
    Write-Host 'Enter the URL starting with postgresql://, or rerun with -ConnectionParts.' -ForegroundColor Red
    exit 1
}
if (-not (Test-RenderHost $connectionUri.Host)) {
    Write-Host 'Use the External Database URL from Render. Its hostname ends in .render.com. You can also rerun with -ConnectionParts.' -ForegroundColor Red
    exit 1
}
if ($connectionUri.AbsolutePath.Length -lt 2 -or $connectionUri.UserInfo -notmatch '^[^:]+:.+$') {
    Write-Host 'The URL is missing its database name or credentials. Copy the full External Database URL or rerun with -ConnectionParts.' -ForegroundColor Red
    exit 1
}

$originalUrl = [Environment]::GetEnvironmentVariable('DATABASE_URL', 'Process')
$originalSslMode = [Environment]::GetEnvironmentVariable('PGSSLMODE', 'Process')
$originalConnectTimeout = [Environment]::GetEnvironmentVariable('PGCONNECT_TIMEOUT', 'Process')
$appArguments = @('-B', '-m', 'app.platform_admin', '--existing-schema')
if ($CheckConnection) {
    $appArguments += '--check-connection'
} else {
    $appArguments += @('--email', $Email)
    if ($CheckAccount) {
        $appArguments += '--check-account'
    } elseif (-not $GrantExisting) {
        $appArguments += '--create-account'
    }
}

Push-Location -LiteralPath $repoRoot
try {
    $env:DATABASE_URL = $dbUrl
    $env:PGSSLMODE = 'require'
    $env:PGCONNECT_TIMEOUT = '10'
    Write-Host "Target database: $($connectionUri.Host)$($connectionUri.AbsolutePath)"
    & python @appArguments
    $result = $LASTEXITCODE
} finally {
    [Environment]::SetEnvironmentVariable('DATABASE_URL', $originalUrl, 'Process')
    [Environment]::SetEnvironmentVariable('PGSSLMODE', $originalSslMode, 'Process')
    [Environment]::SetEnvironmentVariable('PGCONNECT_TIMEOUT', $originalConnectTimeout, 'Process')
    Pop-Location
}
if ($result -ne 0) {
    exit $result
}
