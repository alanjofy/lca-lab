# Auto-sync: runs every time Claude Code finishes a task.
# 1. If nothing changed -> do nothing.
# 2. Runs the build. If it fails -> nothing is pushed, and Claude is told to fix it.
# 3. If the build passes -> commit + push to GitHub -> Vercel deploys automatically.

$ErrorActionPreference = "Continue"

# Read the info Claude Code sends to the hook (used to avoid endless fix loops)
$hookInput = $null
try { $hookInput = [Console]::In.ReadToEnd() | ConvertFrom-Json } catch {}

# Go to the project folder
if ($env:CLAUDE_PROJECT_DIR) { Set-Location $env:CLAUDE_PROJECT_DIR }

# Anything changed?
$changes = git status --porcelain
if (-not $changes) { exit 0 }

# Check the build before anything goes live
if (Test-Path "package.json") {
    $pkg = Get-Content "package.json" -Raw | ConvertFrom-Json
    if ($pkg.scripts.build) {
        $buildLog = npm run build 2>&1 | Out-String
        if ($LASTEXITCODE -ne 0) {
            if ($hookInput -and $hookInput.stop_hook_active) {
                # Claude already tried to fix it once; stop here and leave it to you
                Write-Output "Build still failing - changes NOT pushed. Check the error above."
                exit 0
            }
            # Exit code 2 = Claude Code sees this message and fixes the error
            [Console]::Error.WriteLine("Build failed, so nothing was pushed. Fix this error:`n" + ($buildLog.Substring([Math]::Max(0, $buildLog.Length - 3000))))
            exit 2
        }
    }
}

# Commit and push
$branch = git rev-parse --abbrev-ref HEAD
$files  = (git status --porcelain | Measure-Object).Count
$stamp  = Get-Date -Format "yyyy-MM-dd HH:mm"

git add -A
git commit -m "Auto-sync: $files file(s) changed ($stamp)" | Out-Null
git push origin $branch 2>&1 | Out-Null

if ($LASTEXITCODE -eq 0) {
    Write-Output "Pushed to GitHub ($branch). Vercel is deploying - live in about 1-2 minutes."
} else {
    Write-Output "Commit saved locally but push failed. Run 'git push' to see why."
}
exit 0
