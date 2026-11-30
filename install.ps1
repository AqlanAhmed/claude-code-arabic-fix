# Claude Arabic Fix for VS Code (Claude Code extension)
# Usage:   .\install.ps1            -> install / re-install the fix
#          .\install.ps1 -Remove    -> remove the fix (restore original behavior)
# Re-run this script after every Claude Code extension update.

param([switch]$Remove)

$ErrorActionPreference = "Stop"
$here = $PSScriptRoot

# Patch every installed Claude Code version folder (auto-updates can leave
# a new, not-yet-active folder next to the running one)
$exts = Get-ChildItem "$env:USERPROFILE\.vscode\extensions" -Directory -Filter "anthropic.claude-code-*"

if (-not $exts) {
    Write-Host "Claude Code extension not found in ~/.vscode/extensions" -ForegroundColor Red
    exit 1
}

$blockRe = '(?s)\r?\n?/\*CLAUDE-ARABIC-FIX-BEGIN\*/.*?/\*CLAUDE-ARABIC-FIX-END\*/\r?\n?'

# Read and write UTF-8 explicitly, without a BOM. Windows PowerShell 5.1
# reads BOM-less files in the ANSI code page by default, which turns every
# non-ASCII character of the Claude Code bundle (dashes, the task-list check
# mark) into mojibake once the file is written back.
$utf8 = New-Object System.Text.UTF8Encoding($false)

foreach ($ext in $exts) {
    Write-Host "Target extension: $($ext.Name)" -ForegroundColor Cyan

    $targets = @(
        @{ file = Join-Path $ext.FullName "webview\index.js";  patch = Join-Path $here "arabic-fix.js"  },
        @{ file = Join-Path $ext.FullName "webview\index.css"; patch = Join-Path $here "arabic-fix.css" }
    )

    foreach ($t in $targets) {
        if (-not (Test-Path $t.file)) {
            Write-Host "  Skipping (not found): $($t.file)" -ForegroundColor Yellow
            continue
        }

        # One-time backup of the pristine file
        $bak = "$($t.file).bak"
        if (-not (Test-Path $bak)) { Copy-Item $t.file $bak }

        $content = [System.IO.File]::ReadAllText($t.file, $utf8)
        # Strip any previously installed fix block (idempotent re-install)
        $content = [regex]::Replace($content, $blockRe, "")
        # A bundle damaged by an older version of this script (byte-order
        # mark, mojibake) no longer matches its pristine backup: start from
        # the backup instead.
        $pristine = [System.IO.File]::ReadAllText($bak, $utf8)
        if (-not [string]::Equals($content, $pristine, [System.StringComparison]::Ordinal)) { $content = $pristine }

        if ($Remove) {
            [System.IO.File]::WriteAllText($t.file, $content, $utf8)
            Write-Host "  Removed fix from: $(Split-Path $t.file -Leaf)" -ForegroundColor Yellow
        }
        else {
            $patch = [System.IO.File]::ReadAllText($t.patch, $utf8)
            [System.IO.File]::WriteAllText($t.file, ($content + "`n" + $patch), $utf8)
            Write-Host "  Patched: $(Split-Path $t.file -Leaf)" -ForegroundColor Green
        }
    }
}

if ($Remove) { Write-Host "`nDone. Arabic fix removed." -ForegroundColor Yellow }
else        { Write-Host "`nDone. Reload VS Code (Ctrl+Shift+P -> 'Developer: Reload Window') to apply." -ForegroundColor Green }
