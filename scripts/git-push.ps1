<#
.SYNOPSIS
Commits workspace changes and pushes the current branch to origin.

.EXAMPLE
.\scripts\git-push.ps1 -Message "Add SaaS subscription billing"

.EXAMPLE
.\scripts\git-push.ps1 -Message "Update billing docs" -Paths README.md -WhatIf

.NOTES
Paths are relative to the repository root. Any changes already staged are
included in the commit, unless the index contains a protected file.
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)]
    [ValidateNotNullOrEmpty()]
    [string]$Message,

    [string[]]$Paths = @('.'),

    [ValidateNotNullOrEmpty()]
    [string]$Remote = 'origin'
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot

function Invoke-RepoGit {
    param([string[]]$Arguments)

    & git --no-pager -C $repoRoot @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Git command failed with exit code $LASTEXITCODE."
    }
}

$branch = Invoke-RepoGit -Arguments @('symbolic-ref', '--quiet', '--short', 'HEAD')
if ($Remote -notin (Invoke-RepoGit -Arguments @('remote'))) {
    throw "Git remote '$Remote' is not configured."
}
if ([string]::IsNullOrWhiteSpace($Message)) {
    throw 'Enter a commit message.'
}

# Some generated files are already tracked, so .gitignore alone is not enough.
$protectedPatterns = @(
    '**/.env', '**/.env.*', '**/*.pem', '**/*.key', '**/*.pfx', '**/*.p12',
    '**/__pycache__/**', '**/*.py[cod]', '**/.pytest_cache/**',
    '**/.venv/**', '**/venv/**', '**/venv[0-9]*/**',
    '**/node_modules/**', '**/.next/**', '**/*.tsbuildinfo',
    '**/*.db', '**/*.sqlite', '**/*.sqlite3'
)
$protectedPaths = $protectedPatterns | ForEach-Object { ":(glob)$_" }
$exclusions = $protectedPatterns | ForEach-Object { ":(exclude,glob)$_" }

function Assert-SafeIndex {
    $blocked = Invoke-RepoGit -Arguments (@('diff', '--cached', '--name-only', '--diff-filter=ACMRT', '--') + $protectedPaths)
    if ($blocked) {
        throw "Protected files are staged. Unstage them and retry:`n$($blocked -join "`n")"
    }
}

Assert-SafeIndex
if (-not $PSCmdlet.ShouldProcess("$Remote/$branch", 'Stage changes, commit, and push')) {
    return
}

Invoke-RepoGit -Arguments (@('add', '--all', '--') + $Paths + $exclusions)
Assert-SafeIndex

$staged = Invoke-RepoGit -Arguments @('diff', '--cached', '--name-only')
if ($staged) {
    Invoke-RepoGit -Arguments @('diff', '--cached', '--stat')
    Invoke-RepoGit -Arguments @('commit', '-m', $Message)
} else {
    Write-Host 'No changes to commit. Pushing existing commits.'
}

Invoke-RepoGit -Arguments @('push', '--set-upstream', '--', $Remote, $branch)
