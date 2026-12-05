# Sync per-PC settings from this repo into the current user's profile.
#   1) ~/.claude/CLAUDE.md : block between markers <- pc-settings/claude-global.md
#   2) ~/.codex/config.toml: top-level model (gpt-6.2-sol) + model_reasoning_effort = "max"
#   3) ~/.codex/AGENTS.md  : block between markers <- pc-settings/codex-global.md
#  3b) ~/.gemini/config/GEMINI.md: block between markers <- pc-settings/gemini-global.md
#   5) Personal skills for Claude, Codex and agy from ../agent-skills, per skills.json
#  5b) T3 Code workflows into ~/.t3/workflows (or T3CODE_WORKFLOWS) from ../agent-skills, per workflows.json
#   6) ../worksheet-design-library: git pull --ff-only
#   7) Windows scheduled task: run this script at logon + hourly (Codex-only PCs)
# Runs at Claude Code session start (.claude/settings.json), from 9_*.bat and from the scheduled task.
# Uses origin/main for rules and updates itself from there (see section 0).
# Writes only when something differs. Keeps a one-time .bak before the first change.
# This file is ASCII only (Windows PowerShell 5.1 reads BOM-less files as ANSI).

param(
    [switch]$Local,
    [string]$RepoRoot,
    # Internal: the downloaded script uses the same revisions and skips the bootstrap.
    [ValidatePattern('^[0-9a-f]{40}([0-9a-f]{24})?$')]
    [string]$OriginMainRevision,
    [ValidatePattern('^[0-9a-f]{40}([0-9a-f]{24})?$')]
    [string]$SkillsMainRevision,
    [ValidateSet('Local', 'Missing')]
    [string]$SkillsFallback,
    # Ignored. Older scripts (before 2026-12-05) pass it when they hand over to this one.
    [string]$BridgeMainRevision
)

$ErrorActionPreference = 'Stop'
$utf8 = New-Object System.Text.UTF8Encoding($false)

# The two startup hooks can overlap. Keep the lock only while a sync is running,
# so an explicit second run can pick up new commits or switch back from -Local.
$syncLock = $null
if (-not $OriginMainRevision) {
    $userSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $created = $false
    $syncLock = [Threading.Mutex]::new($false, "Local\cb-messenger-pc-settings-sync-$userSid", [ref]$created)
    if (-not $created) { $syncLock.Dispose(); exit 0 }
}
$changes = New-Object System.Collections.Generic.List[string]
$warnings = New-Object System.Collections.Generic.List[string]

function Normalize([string]$s) { return ($s -replace "`r`n", "`n").Trim() }

# ---------- 0) Select the sources and run a newer script from origin/main ----------
if ($repoRoot) { $repoRoot = (Resolve-Path -LiteralPath $repoRoot).ProviderPath }
else { $repoRoot = Split-Path -Parent $PSScriptRoot }
$repoSettingsDir = Join-Path $repoRoot 'pc-settings'
$repoParent = Split-Path -Parent $repoRoot
$skillsRoot = Join-Path $repoParent 'agent-skills'
$skillsGitMarker = Join-Path $skillsRoot '.git'
$skillsUsesGit = Test-Path -LiteralPath $skillsGitMarker

function Start-Git([string]$gitRoot, [string[]]$gitArgs, [string]$outputPath) {
    $p = [Diagnostics.Process]::new()
    $p.StartInfo.FileName = 'git'
    $p.StartInfo.WorkingDirectory = $gitRoot
    # Only fixed options, tree paths and verified Git object IDs are passed here.
    $p.StartInfo.Arguments = $gitArgs -join ' '
    $p.StartInfo.UseShellExecute = $false
    $p.StartInfo.CreateNoWindow = $true
    $p.StartInfo.RedirectStandardOutput = $true
    $p.StartInfo.RedirectStandardError = $true
    $output = [IO.Stream]::Null
    try {
        if ($outputPath) { $output = [IO.File]::Create($outputPath) }
        $timer = [Diagnostics.Stopwatch]::StartNew()
        $null = $p.Start()
        $stdout = $p.StandardOutput.BaseStream.CopyToAsync($output)
        $null = $p.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        return @{ Process = $p; Timer = $timer; Output = $output; Stdout = $stdout }
    } catch {
        $output.Dispose()
        $p.Dispose()
    }
}

function Wait-Git([hashtable]$run, [int]$timeoutMs) {
    # Returns the exit code, or -1 on timeout / git missing.
    if (-not $run) { return -1 }
    $p = $run.Process
    try {
        $remainingMs = [Math]::Max(0, $timeoutMs - $run.Timer.ElapsedMilliseconds)
        if (-not $p.WaitForExit([int]$remainingMs)) {
            try { $p.Kill() } catch {}
            return -1
        }
        # A child process may keep a pipe open. Bound the drain by the same deadline.
        $remainingMs = [Math]::Max(0, $timeoutMs - $run.Timer.ElapsedMilliseconds)
        if (-not $run.Stdout.Wait([int]$remainingMs)) { return -1 }
        return $p.ExitCode
    } catch { return -1 }
    finally {
        $p.Dispose()
        $run.Output.Dispose()
    }
}

function Invoke-Git([string]$gitRoot, [string[]]$gitArgs, [string]$outputPath) {
    return (Wait-Git (Start-Git $gitRoot $gitArgs $outputPath) 5000)
}

function Get-OriginMainRevision([string]$gitRoot) {
    $tmp = [IO.Path]::GetTempFileName()
    try {
        if ((Invoke-Git $gitRoot @('show-ref', '--verify', '--hash', 'refs/remotes/origin/main') $tmp) -eq 0) {
            return [IO.File]::ReadAllText($tmp, $utf8).Trim()
        }
    } finally { Remove-Item -LiteralPath $tmp -ErrorAction SilentlyContinue }
}

$remoteRevision = $null
$skillsRevision = $null
if (-not $Local) {
    $env:GIT_TERMINAL_PROMPT = '0'
    # agent-skills is private: never pop up a Git Credential Manager window at session start.
    $env:GCM_INTERACTIVE = 'never'
    $remoteRevision = $OriginMainRevision
    $skillsRevision = $SkillsMainRevision
    # Start both repositories' Git commands before waiting.
    $fetchArgs = @('fetch', '-q', '--no-tags', '--refmap=', 'origin', '+refs/heads/main:refs/remotes/origin/main')
    $repoFetch = if (-not $remoteRevision) { Start-Git $repoRoot $fetchArgs }
    $selectSkillsSource = -not $skillsRevision -and -not $SkillsFallback
    # No automatic clone: it can outlast the session-start hook's time limit. A missing checkout only warns.
    $skillsRun = if ($selectSkillsSource -and $skillsUsesGit) { Start-Git $skillsRoot $fetchArgs }
    if (-not $remoteRevision) { $null = Wait-Git $repoFetch 15000 }
    if ($selectSkillsSource) {
        if ($skillsUsesGit) {
            $null = Wait-Git $skillsRun 15000
            # Offline, the cached origin/main is still newer than (or equal to) the working tree.
            $skillsRevision = Get-OriginMainRevision $skillsRoot
        }
        if (-not $skillsUsesGit) { $SkillsFallback = 'Missing' }
        elseif (-not $skillsRevision) { $SkillsFallback = 'Local' }
    }

    if (-not $OriginMainRevision) {
        # The main repo can use its cached ref offline.
        $remoteRevision = Get-OriginMainRevision $repoRoot

        if ($remoteRevision) {
            $remoteScript = Join-Path ([IO.Path]::GetTempPath()) "cb-messenger-sync-$([Guid]::NewGuid()).ps1"
            try {
                if ((Invoke-Git $repoRoot @('cat-file', 'blob', "${remoteRevision}:pc-settings/sync.ps1") $remoteScript) -eq 0) {
                    # The checkout normally has CRLF while the Git blob has LF.
                    $running = [IO.File]::ReadAllText($PSCommandPath, $utf8).Replace("`r`n", "`n")
                    $downloaded = [IO.File]::ReadAllText($remoteScript, $utf8).Replace("`r`n", "`n")
                    if (-not $running.Equals($downloaded, [StringComparison]::Ordinal)) {
                        $scriptArgs = @('-RepoRoot', $repoRoot, '-OriginMainRevision', $remoteRevision)
                        if ($skillsRevision) { $scriptArgs += @('-SkillsMainRevision', $skillsRevision) }
                        else { $scriptArgs += @('-SkillsFallback', $SkillsFallback) }
                        try {
                            & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $remoteScript @scriptArgs
                            exit $LASTEXITCODE
                        } finally { if ($syncLock) { $syncLock.Dispose() } }
                    }
                }
            } finally { Remove-Item -LiteralPath $remoteScript -ErrorAction SilentlyContinue }
        }
    }
}

function Get-SourceText([string]$srcName) {
    if (-not $remoteRevision) { return [IO.File]::ReadAllText((Join-Path $repoSettingsDir $srcName), $utf8) }

    $tmp = [IO.Path]::GetTempFileName()
    try {
        if ((Invoke-Git $repoRoot @('cat-file', 'blob', "${remoteRevision}:pc-settings/$srcName") $tmp) -ne 0) {
            throw "Could not read pc-settings/$srcName from origin/main."
        }
        return [IO.File]::ReadAllText($tmp, $utf8)
    } finally { Remove-Item -LiteralPath $tmp -ErrorAction SilentlyContinue }
}

function Backup-Once([string]$path) {
    $bak = "$path.bak"
    if ((Test-Path -LiteralPath $path) -and -not (Test-Path -LiteralPath $bak)) {
        Copy-Item -LiteralPath $path -Destination $bak
    }
}

# ---------- shared: copy a repo file into a marked block of a profile file ----------
function Sync-Block([string]$srcName, [string]$dir, [string]$fileName, [string]$label) {
    try {
        $block = Normalize (Get-SourceText $srcName)
        $begin = "<!-- cb-messenger-ai pc-settings BEGIN: auto-synced from the repo file pc-settings/$srcName. Edit that file, not this block. -->"
        $end = '<!-- cb-messenger-ai pc-settings END -->'
        $managed = "$begin`n$block`n$end"

        if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
        $target = Join-Path $dir $fileName

        $old = ''
        if (Test-Path -LiteralPath $target) { $old = Normalize ([IO.File]::ReadAllText($target, $utf8)) }

        $bi = $old.IndexOf($begin); $ei = $old.IndexOf($end)
        if ($bi -ge 0 -and $ei -gt $bi) {
            # Replace only the managed block; keep anything the user wrote around it.
            $new = $old.Substring(0, $bi) + $managed + $old.Substring($ei + $end.Length)
        } elseif ($old -eq '' -or $old -eq $block) {
            $new = $managed
        } else {
            # Unmarked file with different content: keep it below, after a backup.
            $new = $managed + "`n`n" + $old
            $warnings.Add("$label had other content; kept it below the synced block (backup: $fileName.bak).")
        }
        $new = (Normalize $new) + "`n"

        if ((Normalize $new) -cne $old) {
            Backup-Once $target
            [IO.File]::WriteAllText($target, ($new -replace "`n", "`r`n"), $utf8)
            $changes.Add("$label updated from pc-settings/$srcName")
        }
    } catch {
        $warnings.Add("$label sync failed: $($_.Exception.Message)")
    }
}

# ---------- 1) Claude global CLAUDE.md ----------
Sync-Block 'claude-global.md' (Join-Path $env:USERPROFILE '.claude') 'CLAUDE.md' '~/.claude/CLAUDE.md'

# ---------- 2) Codex config.toml ----------
try {
    $codexDir = Join-Path $env:USERPROFILE '.codex'
    if (-not (Test-Path -LiteralPath $codexDir)) {
        $warnings.Add('Codex has not been run on this PC yet (~/.codex missing). Run Codex once, then run 9_PC settings bat again.')
    } else {
        $cfg = Join-Path $codexDir 'config.toml'
        $text = ''
        if (Test-Path -LiteralPath $cfg) { $text = [IO.File]::ReadAllText($cfg, $utf8) }
        $nl = "`n"; if ($text.Contains("`r`n")) { $nl = "`r`n" }
        $lines = New-Object System.Collections.Generic.List[string]
        if ($text -ne '') { foreach ($l in ($text -split "`r?`n")) { $lines.Add($l) } }

        # Top-level keys live before the first [table] header.
        $top = $lines.Count
        for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i] -match '^\s*\[') { $top = $i; break } }

        $modelIdx = -1; $effortIdx = -1; $curModel = $null
        for ($i = 0; $i -lt $top; $i++) {
            if ($lines[$i] -match '^\s*model\s*=\s*"([^"]*)"') { $modelIdx = $i; $curModel = $Matches[1] }
            elseif ($lines[$i] -match '^\s*model_reasoning_effort\s*=') { $effortIdx = $i }
        }

        # Model: gpt-6.2-sol + max on every PC (2026-11-18 user decision).
        # Hard problems use gpt-6.2-astra + xhigh, chosen per call with --model/--effort (not here).
        # Fallback to gpt-5.6-terra only when Codex's model list has no gpt-6.2-sol at all.
        $wantModel = 'gpt-6.2-sol'
        $cache = Join-Path $codexDir 'models_cache.json'
        if (Test-Path -LiteralPath $cache) {
            $c = [IO.File]::ReadAllText($cache, $utf8)
            if (-not $c.Contains('"gpt-6.2-sol"') -and $c.Contains('"gpt-5.6-terra"')) { $wantModel = 'gpt-5.6-terra' }
        }

        # gpt-6.2 needs a recent Codex CLI (0.167+ worked) (0.154 is rejected by the server). Warn only; never auto-update.
        try {
            $verOut = (& codex --version 2>$null | Out-String)
            if ($verOut -match '(\d+)\.(\d+)\.(\d+)') {
                if ([int]$Matches[1] -eq 0 -and [int]$Matches[2] -lt 167) {
                    $warnings.Add("Codex CLI is too old for gpt-6.2 ($($verOut.Trim())). Run 'codex update' in PowerShell.")
                }
            }
        } catch {}

        $modelLine = "model = `"$wantModel`""
        $effortLine = 'model_reasoning_effort = "max"'
        $before = ($lines -join "`n")

        if ($effortIdx -ge 0) { $lines[$effortIdx] = $effortLine } else { $lines.Insert(0, $effortLine); if ($modelIdx -ge 0) { $modelIdx++ } }
        if ($modelIdx -ge 0) { $lines[$modelIdx] = $modelLine } else { $lines.Insert(0, $modelLine) }

        if (($lines -join "`n") -ne $before) {
            Backup-Once $cfg
            $out = ($lines -join $nl)
            if (-not $out.EndsWith($nl)) { $out += $nl }
            [IO.File]::WriteAllText($cfg, $out, $utf8)
            $changes.Add("~/.codex/config.toml set to $wantModel + max")
        }
    }
} catch {
    $warnings.Add("Codex config sync failed: $($_.Exception.Message)")
}

# ---------- 3) Codex global AGENTS.md ----------
# Codex reads ~/.codex/AGENTS.md for every session (Desktop, CLI, and calls from Claude Code).
if (Test-Path -LiteralPath (Join-Path $env:USERPROFILE '.codex')) {
    Sync-Block 'codex-global.md' (Join-Path $env:USERPROFILE '.codex') 'AGENTS.md' '~/.codex/AGENTS.md'
}

# ---------- 3b) Gemini (agy / Antigravity) global GEMINI.md (2026-12-05) ----------
# agy reads ~/.gemini/config/GEMINI.md for every session. Only on PCs where that folder exists.
if (Test-Path -LiteralPath (Join-Path $env:USERPROFILE '.gemini\config')) {
    Sync-Block 'gemini-global.md' (Join-Path $env:USERPROFILE '.gemini\config') 'GEMINI.md' '~/.gemini/config/GEMINI.md'
}

# ---------- 4) Global Claude hook: run this script at every Claude Code start (2026-11-20) ----------
# The project hook only fires in cb-messenger sessions. Register this script (at its current path)
# as a SessionStart hook in ~/.claude/settings.json so sessions in ANY folder get the newest rules.
try {
    $claudeDir = Join-Path $env:USERPROFILE '.claude'
    $settingsPath = Join-Path $claudeDir 'settings.json'
    $myPath = Join-Path $repoSettingsDir 'sync.ps1'
    $cmd = "powershell -NoProfile -ExecutionPolicy Bypass -File `"$myPath`""

    $raw = ''
    if (Test-Path -LiteralPath $settingsPath) { $raw = [IO.File]::ReadAllText($settingsPath, $utf8) }
    if ($raw.Trim() -eq '') { $s = New-Object psobject } else { $s = $raw | ConvertFrom-Json }

    # Collect SessionStart entries, dropping any older registration of this script (e.g. repo moved).
    $entries = New-Object System.Collections.Generic.List[object]
    $already = $false
    if ($s.PSObject.Properties['hooks'] -and $s.hooks.PSObject.Properties['SessionStart']) {
        foreach ($en in @($s.hooks.SessionStart)) {
            if ($null -eq $en) { continue }
            $mine = $false
            foreach ($h in @($en.hooks)) {
                if ($h -and $h.command -and ($h.command -like '*pc-settings*sync.ps1*')) {
                    $mine = $true
                    if ($h.command -eq $cmd) { $already = $true }
                }
            }
            if (-not $mine) { $entries.Add($en) }
        }
    }

    if (-not $already) {
        $hook = [pscustomobject]@{ type = 'command'; command = $cmd; timeout = 30 }
        $entries.Add([pscustomobject]@{ matcher = 'startup'; hooks = @($hook) })
        if (-not $s.PSObject.Properties['hooks']) { $s | Add-Member -NotePropertyName hooks -NotePropertyValue (New-Object psobject) }
        if ($s.hooks.PSObject.Properties['SessionStart']) { $s.hooks.SessionStart = $entries.ToArray() }
        else { $s.hooks | Add-Member -NotePropertyName SessionStart -NotePropertyValue $entries.ToArray() }

        $json = $s | ConvertTo-Json -Depth 32
        $null = $json | ConvertFrom-Json   # must still parse before we write
        if (-not (Test-Path -LiteralPath $claudeDir)) { New-Item -ItemType Directory -Path $claudeDir | Out-Null }
        Backup-Once $settingsPath
        [IO.File]::WriteAllText($settingsPath, $json, $utf8)
        $changes.Add('~/.claude/settings.json: rules sync now runs at every Claude Code start (any folder)')
    }
} catch {
    $warnings.Add("Global hook setup skipped (settings.json left as is): $($_.Exception.Message)")
}

# ---------- 5) Personal skills from agent-skills ----------
$invalidSkillPathChars = [IO.Path]::GetInvalidFileNameChars()

function Test-InvalidSkillPathPart([string]$part) {
    return ($part -eq '' -or $part.Length -gt 255 -or $part.IndexOfAny($invalidSkillPathChars) -ge 0 -or
        $part.EndsWith('.') -or $part.EndsWith(' ') -or
        $part -match '^(CON(IN\$|OUT\$)?|PRN|AUX|NUL|(COM|LPT)[1-9\u00b9\u00b2\u00b3]) *(\.|\z)')
}

function Copy-SkillFile([string]$source, [string]$target, [string]$label) {
    $exists = [IO.File]::Exists($target)
    if ([IO.Path]::GetExtension($target) -in @('.md', '.txt', '.py', '.ps1', '.js', '.ts', '.mts', '.mjs', '.json', '.yml', '.yaml', '.toml')) {
        $new = [IO.File]::ReadAllText($source, $utf8).Replace("`r`n", "`n")
        if ($exists) {
            $old = [IO.File]::ReadAllText($target, $utf8).Replace("`r`n", "`n")
            if ($new.Equals($old, [StringComparison]::Ordinal)) { return $false }
        }
        $bytes = $utf8.GetBytes($new.Replace("`n", "`r`n"))
    } else {
        $bytes = [IO.File]::ReadAllBytes($source)
        if ($exists -and [Collections.StructuralComparisons]::StructuralEqualityComparer.Equals(
            $bytes, [IO.File]::ReadAllBytes($target))) { return $false }
    }

    if ($exists) {
        $backup = Get-Item -LiteralPath "$target.bak" -Force -ErrorAction SilentlyContinue
        if ($backup -and ($backup.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            $warnings.Add("$label.bak is a symlink or junction. Skipped.")
            return $false
        }
    }
    $null = [IO.Directory]::CreateDirectory((Split-Path -Parent $target))
    Backup-Once $target
    [IO.File]::WriteAllBytes($target, $bytes)
    return $true
}

function Add-LocalSkillFiles([string]$dir, [string]$label, [string]$prefix, [hashtable]$files) {
    foreach ($item in (Get-ChildItem -LiteralPath $dir -Force)) {
        $relative = $prefix + $item.Name
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            $warnings.Add("$label/$relative is a symlink or junction. Skipped.")
            continue
        }
        if ($item.PSIsContainer) { Add-LocalSkillFiles $item.FullName $label "$relative/" $files }
        else { $files[$relative] = $item.FullName }
    }
}

function Get-RemoteSkills([string]$outputPath) {
    $skills = @{}
    if ((Invoke-Git $skillsRoot @('ls-tree', '-r', '-z', $skillsRevision, '--', 'skills/') $outputPath) -ne 0) {
        throw 'Could not list skills from agent-skills origin/main.'
    }

    # NUL separators preserve spaces and Unicode. Only regular Git blobs are copied.
    $entryPattern = '(?s)\A100[0-7]{3} blob ([0-9a-f]+)\tskills/([a-z0-9][a-z0-9-]*)/(.+)\z'
    foreach ($entry in [IO.File]::ReadAllText($outputPath, $utf8).Split([char]0)) {
        if ($entry -cnotmatch $entryPattern) { continue }
        $objectId = $Matches[1]
        $name = $Matches[2]
        $relative = $Matches[3]
        if (-not $skills.ContainsKey($name)) { $skills[$name] = @{} }
        $skills[$name][$relative] = $objectId
    }
    return $skills
}

function Sync-Skill([string]$name, [string]$agentPath, [hashtable]$files, [string]$gitOutput) {
    $label = "~/$agentPath/$name"
    $targetDir = $env:USERPROFILE
    $updated = $false
    try {
        foreach ($part in ($agentPath.Split('/') + $name)) {
            $targetDir = Join-Path $targetDir $part
            $item = Get-Item -LiteralPath $targetDir -Force -ErrorAction SilentlyContinue
            if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                $warnings.Add("$label uses a symlink or junction. Skipped: $targetDir")
                return
            }
        }

        :skillFiles foreach ($relative in ($files.Keys | Sort-Object)) {
            # A nested link can also redirect a write outside the skill.
            $target = $targetDir
            foreach ($part in $relative.Split('/')) {
                if (Test-InvalidSkillPathPart $part) {
                    $warnings.Add("$label/$relative has an invalid Windows path. Skipped.")
                    continue skillFiles
                }
                $target = Join-Path $target $part
                $item = Get-Item -LiteralPath $target -Force -ErrorAction SilentlyContinue
                if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                    $warnings.Add("$label/$relative uses a symlink or junction. Skipped.")
                    continue skillFiles
                }
            }

            $source = $files[$relative]
            if ($gitOutput) {
                if ((Invoke-Git $skillsRoot @('cat-file', 'blob', $source) $gitOutput) -ne 0) {
                    $warnings.Add("Could not read $label/$relative from agent-skills origin/main.")
                    continue
                }
                $source = $gitOutput
            }
            if (-not [IO.File]::Exists($source)) { continue }
            try {
                if (Copy-SkillFile $source $target "$label/$relative") { $updated = $true }
            } catch {
                $warnings.Add("$label/$relative sync failed: $($_.Exception.Message)")
            }
        }
    } catch {
        $warnings.Add("$label sync failed: $($_.Exception.Message)")
    } finally {
        if ($updated) { $changes.Add("$label updated from agent-skills") }
    }
}

$skillGitOutput = $null
try {
    if (-not $skillsUsesGit -or (-not $Local -and $SkillsFallback -eq 'Missing')) {
        throw 'agent-skills is not cloned next to cb-messenger (../agent-skills); skills were not updated. Run in that parent folder: gh repo clone dallalan2277-lab/agent-skills'
    }

    $manifestPath = Join-Path $skillsRoot 'skills.json'
    if ($skillsRevision) {
        $skillGitOutput = [IO.Path]::GetTempFileName()
        if ((Invoke-Git $skillsRoot @('cat-file', 'blob', "${skillsRevision}:skills.json") $skillGitOutput) -ne 0) {
            throw 'Could not read skills.json from agent-skills origin/main.'
        }
        $manifestPath = $skillGitOutput
    } else {
        if (-not $Local) { $warnings.Add('Could not get origin/main for agent-skills. Using the files on this PC.') }
        $item = Get-Item -LiteralPath $manifestPath -Force -ErrorAction SilentlyContinue
        if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'agent-skills/skills.json is a symlink or junction. Skipped.'
        }
    }

    $manifestText = [IO.File]::ReadAllText($manifestPath, $utf8)
    try { $manifest = ConvertFrom-Json -InputObject $manifestText }
    catch { throw 'Invalid agent-skills/skills.json. Could not parse JSON.' }
    if (-not $manifestText.TrimStart().StartsWith('{') -or $manifest -isnot [pscustomobject] -or
        ($manifest.version -isnot [int] -and $manifest.version -isnot [long]) -or $manifest.version -ne 1 -or
        $manifest.agents -isnot [pscustomobject] -or $manifest.skills -isnot [pscustomobject]) {
        throw 'Invalid agent-skills/skills.json. Expected version 1 and agents and skills objects.'
    }

    # The top-level agents object documents the directories. Install paths are fixed here.
    $agentPaths = @{ claude = '.claude/skills'; codex = '.agents/skills'; agy = '.gemini/config/skills' }
    $skillAgents = @{}
    foreach ($skill in $manifest.skills.PSObject.Properties) {
        $name = $skill.Name
        if ($name -cnotmatch '\A[a-z0-9][a-z0-9-]*\z' -or (Test-InvalidSkillPathPart $name)) {
            $warnings.Add("Invalid skill name '$name'. Skipped.")
            continue
        }
        $agents = $skill.Value.agents
        if ($skill.Value -isnot [pscustomobject] -or $agents -isnot [array] -or
            @($agents | Where-Object { $_ -isnot [string] }).Count -gt 0) {
            throw "Invalid agent-skills/skills.json. Expected an agents list for '$name'."
        }
        $skillAgents[$name] = @(
            foreach ($agent in ($agents | Sort-Object -CaseSensitive -Unique)) {
                if ($agent -cin $agentPaths.Keys) { $agent }
                else { $warnings.Add("Unknown agent '$agent' for skill '$name'. Skipped.") }
            }
        )
    }

    $sourceDir = Join-Path $skillsRoot 'skills'
    if ($skillsRevision) {
        $remoteSkills = Get-RemoteSkills $skillGitOutput
    } else {
        $sourceItem = Get-Item -LiteralPath $sourceDir -Force -ErrorAction SilentlyContinue
        if ($sourceItem -and ($sourceItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'agent-skills/skills is a symlink or junction. Skipped.'
        }
    }

    foreach ($name in ($skillAgents.Keys | Sort-Object)) {
        $sourceLabel = "agent-skills/skills/$name"
        if ($skillsRevision) {
            $files = $remoteSkills[$name]
        } else {
            $files = @{}
            $localDir = Get-Item -LiteralPath (Join-Path $sourceDir $name) -Force -ErrorAction SilentlyContinue
            if ($localDir -and ($localDir.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                $warnings.Add("$sourceLabel is a symlink or junction. Skipped.")
                continue
            }
            if ($localDir -and $localDir.PSIsContainer) {
                try { Add-LocalSkillFiles $localDir.FullName $sourceLabel '' $files }
                catch {
                    $warnings.Add("Could not list files in ${sourceLabel}: $($_.Exception.Message)")
                    continue
                }
            }
        }
        if (-not $files -or $files.Count -eq 0) {
            $warnings.Add("No files found in $sourceLabel/. Skipped.")
            continue
        }
        foreach ($agent in $skillAgents[$name]) {
            Sync-Skill $name $agentPaths[$agent] $files $skillGitOutput
        }
    }
} catch {
    $warnings.Add($_.Exception.Message)
} finally {
    if ($skillGitOutput) { Remove-Item -LiteralPath $skillGitOutput -ErrorAction SilentlyContinue }
}

# ---------- 5b) T3 Code workflows from agent-skills ----------
$wfGitOutput = $null
try {
    if ($skillsUsesGit -and ($Local -or $SkillsFallback -ne 'Missing')) {
        $wfTargetDir = $null
        $wfTargetLabel = '~/.t3/workflows'
        if ($env:T3CODE_WORKFLOWS -and $env:T3CODE_WORKFLOWS.Trim() -ne '') {
            $wfTargetDir = $env:T3CODE_WORKFLOWS.Trim()
            $wfTargetLabel = $wfTargetDir
        } else {
            $t3Home = if ($env:T3CODE_HOME -and $env:T3CODE_HOME.Trim() -ne '') {
                $env:T3CODE_HOME.Trim()
            } else {
                Join-Path $env:USERPROFILE '.t3'
            }
            if (Test-Path -LiteralPath $t3Home) {
                $t3HomeItem = Get-Item -LiteralPath $t3Home -Force -ErrorAction SilentlyContinue
                if ($t3HomeItem -and ($t3HomeItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                    $warnings.Add("T3 home uses a symlink or junction. Skipped workflows sync: $t3Home")
                } else {
                    $wfTargetDir = Join-Path $t3Home 'workflows'
                }
            }
        }

        if ($wfTargetDir) {
            $wfManifestPath = Join-Path $skillsRoot 'workflows.json'
            $hasWfManifest = $false
            if ($skillsRevision) {
                $wfGitOutput = [IO.Path]::GetTempFileName()
                if ((Invoke-Git $skillsRoot @('cat-file', '-e', "${skillsRevision}:workflows.json")) -eq 0) {
                    if ((Invoke-Git $skillsRoot @('cat-file', 'blob', "${skillsRevision}:workflows.json") $wfGitOutput) -ne 0) {
                        throw 'Could not read workflows.json from agent-skills origin/main.'
                    }
                    $wfManifestPath = $wfGitOutput
                    $hasWfManifest = $true
                }
            } else {
                if (Test-Path -LiteralPath $wfManifestPath) {
                    $wfManifestItem = Get-Item -LiteralPath $wfManifestPath -Force -ErrorAction SilentlyContinue
                    if ($wfManifestItem -and ($wfManifestItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                        throw 'agent-skills/workflows.json is a symlink or junction. Skipped.'
                    }
                    $hasWfManifest = $true
                }
            }

            if ($hasWfManifest) {
                $wfTargetItem = Get-Item -LiteralPath $wfTargetDir -Force -ErrorAction SilentlyContinue
                if ($wfTargetItem -and ($wfTargetItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                    throw "$wfTargetLabel uses a symlink or junction. Skipped."
                }

                $wfText = [IO.File]::ReadAllText($wfManifestPath, $utf8)
                try { $wfManifest = ConvertFrom-Json -InputObject $wfText }
                catch { throw 'Invalid agent-skills/workflows.json. Could not parse JSON.' }
                if (-not $wfText.TrimStart().StartsWith('{') -or $wfManifest -isnot [pscustomobject] -or
                    ($wfManifest.version -isnot [int] -and $wfManifest.version -isnot [long]) -or $wfManifest.version -ne 1 -or
                    $wfManifest.workflows -isnot [pscustomobject]) {
                    throw 'Invalid agent-skills/workflows.json. Expected version 1 and workflows object.'
                }

                $wfSourceDir = Join-Path $skillsRoot 'workflows'
                if (-not $skillsRevision) {
                    $wfSourceItem = Get-Item -LiteralPath $wfSourceDir -Force -ErrorAction SilentlyContinue
                    if ($wfSourceItem -and ($wfSourceItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                        throw 'agent-skills/workflows is a symlink or junction. Skipped.'
                    }
                }

                foreach ($wfEntry in ($wfManifest.workflows.PSObject.Properties | Sort-Object Name)) {
                    $wfName = $wfEntry.Name
                    if ($wfName -cnotmatch '\A[A-Za-z0-9][A-Za-z0-9._-]*\.ts\z' -or
                        $wfName.Contains('..') -or (Test-InvalidSkillPathPart $wfName)) {
                        $warnings.Add("Invalid workflow file name '$wfName'. Skipped.")
                        continue
                    }
                    if ($wfEntry.Value -isnot [pscustomobject] -or -not ($wfEntry.Value.enabled -eq $true)) {
                        continue
                    }

                    $targetFile = Join-Path $wfTargetDir $wfName
                    $targetFileItem = Get-Item -LiteralPath $targetFile -Force -ErrorAction SilentlyContinue
                    if ($targetFileItem -and ($targetFileItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                        $warnings.Add("$wfTargetLabel/$wfName is a symlink or junction. Skipped.")
                        continue
                    }

                    $srcFile = $null
                    if ($skillsRevision) {
                        if ((Invoke-Git $skillsRoot @('cat-file', 'blob', "${skillsRevision}:workflows/$wfName") $wfGitOutput) -ne 0) {
                            $warnings.Add("Could not read agent-skills/workflows/$wfName from origin/main.")
                            continue
                        }
                        $srcFile = $wfGitOutput
                    } else {
                        $localWf = Join-Path $wfSourceDir $wfName
                        $localWfItem = Get-Item -LiteralPath $localWf -Force -ErrorAction SilentlyContinue
                        if (-not $localWfItem -or $localWfItem.PSIsContainer) {
                            $warnings.Add("Workflow file missing: agent-skills/workflows/$wfName. Skipped.")
                            continue
                        }
                        if ($localWfItem.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                            $warnings.Add("agent-skills/workflows/$wfName is a symlink or junction. Skipped.")
                            continue
                        }
                        $srcFile = $localWf
                    }

                    try {
                        if (Copy-SkillFile $srcFile $targetFile "$wfTargetLabel/$wfName") {
                            $changes.Add("$wfTargetLabel/$wfName updated from agent-skills")
                        }
                    } catch {
                        $warnings.Add("$wfTargetLabel/$wfName sync failed: $($_.Exception.Message)")
                    }
                }
            }
        }
    }
} catch {
    $warnings.Add("T3 workflows sync failed: $($_.Exception.Message)")
} finally {
    if ($wfGitOutput) { Remove-Item -LiteralPath $wfGitOutput -ErrorAction SilentlyContinue }
}

# ---------- 6) Worksheet design library: fast-forward the sibling checkout (2026-11-30) ----------
# Worksheet rules point Claude, Codex and Gemini at ../worksheet-design-library. Keep it current.
# Only a fast-forward: local edits or a diverged branch make git refuse, and nothing is lost.
try {
    $libRoot = Join-Path (Split-Path -Parent $repoRoot) 'worksheet-design-library'
    if (Test-Path -LiteralPath (Join-Path $libRoot '.git')) {
        if (-not $Local) {
            $env:GIT_TERMINAL_PROMPT = '0'
            $libTmp = [IO.Path]::GetTempFileName()
            try {
                $libExit = Wait-Git (Start-Git $libRoot @('pull', '-q', '--ff-only', '--no-rebase') $libTmp) 12000
                if ($libExit -ne 0) { $warnings.Add('worksheet-design-library could not be updated (offline, local edits, or diverged). Using the files on this PC.') }
            } finally { Remove-Item -LiteralPath $libTmp -ErrorAction SilentlyContinue }
        }
    } else {
        $warnings.Add("worksheet-design-library is not cloned next to cb-messenger ($libRoot). Worksheet rules expect it there.")
    }
} catch {
    $warnings.Add("worksheet-design-library update failed: $($_.Exception.Message)")
}

# ---------- 7) Scheduled task: run this sync at logon and every hour, without Claude (2026-11-30) ----------
# Codex reads ~/.codex/AGENTS.md but never runs this script, so a PC that only uses Codex
# would keep old rules. The task runs hidden (conhost --headless) for the current user only.
try {
    $taskName = 'cb-messenger pc-settings sync'
    $myScript = Join-Path $repoSettingsDir 'sync.ps1'
    $taskArgs = "--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$myScript`""
    $existing = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    $same = $existing -and (@($existing.Actions)[0].Arguments -eq $taskArgs) -and (@($existing.Triggers).Count -ge 2)
    if (-not $same) {
        $me = [Security.Principal.WindowsIdentity]::GetCurrent().Name
        $action = New-ScheduledTaskAction -Execute 'conhost.exe' -Argument $taskArgs -WorkingDirectory $repoRoot
        $hourly = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Hours 1)
        $logon = New-ScheduledTaskTrigger -AtLogOn -User $me
        $taskSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -MultipleInstances IgnoreNew
        $principal = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
        try {
            $null = Register-ScheduledTask -TaskName $taskName -Action $action -Trigger @($logon, $hourly) -Settings $taskSettings -Principal $principal -Force -ErrorAction Stop
        } catch {
            # Some PCs refuse a logon trigger without admin rights. The hourly trigger still covers it.
            $null = Register-ScheduledTask -TaskName $taskName -Action $action -Trigger @($hourly) -Settings $taskSettings -Principal $principal -Force -ErrorAction Stop
            $warnings.Add('Scheduled task registered hourly only (logon trigger needs admin on this PC).')
        }
        $changes.Add("Scheduled task '$taskName': rules + worksheet library sync at logon and every hour")
    }
} catch {
    $warnings.Add("Scheduled task setup skipped: $($_.Exception.Message)")
}

# ---------- report ----------
# Report the main repo fallback only when settings were applied.
if ($changes.Count -gt 0 -and -not $Local -and -not $remoteRevision) {
    $warnings.Add('No origin/main ref for cb-messenger. Used the files on this PC.')
}
foreach ($c in $changes) { Write-Output "[pc-settings] $c" }
foreach ($w in $warnings) { Write-Output "[pc-settings] WARNING: $w" }
if ($changes.Count -gt 0) { Write-Output '[pc-settings] Restart Claude Code / Codex for the new settings to take effect.' }
if ($syncLock) { $syncLock.Dispose() }
exit 0
