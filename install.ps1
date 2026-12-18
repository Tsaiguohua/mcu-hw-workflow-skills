param(
    [ValidateSet("codex", "claude", "agents")]
    [string]$Target = "codex",

    [string]$CustomDir = "",

    [switch]$WithEasyEdaCli
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$SourceSkillsDir = Join-Path $RepoRoot "skills"

if (-not (Test-Path -LiteralPath $SourceSkillsDir)) {
    Write-Error "Skills source directory not found: $SourceSkillsDir"
    exit 1
}

if (-not [string]::IsNullOrWhiteSpace($CustomDir)) {
    $DestRoot = $CustomDir
} else {
    switch ($Target) {
        "codex"  { $DestRoot = Join-Path $env:USERPROFILE ".codex\skills" }
        "claude" { $DestRoot = Join-Path $env:USERPROFILE ".claude\skills" }
        "agents" { $DestRoot = Join-Path $env:USERPROFILE ".agents\skills" }
    }
}

if (-not (Test-Path -LiteralPath $DestRoot)) {
    New-Item -ItemType Directory -Force -Path $DestRoot | Out-Null
}

$SkillNames = @(
    "hw-mcu-workflow",
    "hw-sourcing-and-schematic",
    "hw-4layer-pcb-rules",
    "pcb-revision-release"
)

foreach ($name in $SkillNames) {
    $src = Join-Path $SourceSkillsDir $name
    $dst = Join-Path $DestRoot $name
    if (Test-Path -LiteralPath $dst) {
        Remove-Item -LiteralPath $dst -Recurse -Force
    }
    Copy-Item -LiteralPath $src -Destination $dst -Recurse -Force
    Write-Host "[OK] Installed $name -> $dst"
}

if ($WithEasyEdaCli) {
    $edaSkillDst = Join-Path $DestRoot "easyeda-cli"
    if (Test-Path -LiteralPath $edaSkillDst) {
        Write-Host "[SKIP] easyeda-cli already exists at $edaSkillDst"
    } else {
        $gitCmd = Get-Command git -ErrorAction SilentlyContinue
        if (-not $gitCmd) {
            Write-Warning "git not found. Please install https://github.com/easyeda/easyeda-cli-skill manually into $edaSkillDst"
        } else {
            Write-Host "[INFO] Cloning official easyeda/easyeda-cli-skill..."
            git clone --depth 1 https://github.com/easyeda/easyeda-cli-skill.git $edaSkillDst
            if ($LASTEXITCODE -eq 0) {
                Write-Host "[OK] Installed easyeda-cli -> $edaSkillDst"
            } else {
                Write-Warning "Failed to clone easyeda-cli-skill. You can install it manually from https://github.com/easyeda/easyeda-cli-skill"
            }
        }
    }
}

Write-Host ""
Write-Host "Installation complete. Target directory: $DestRoot"
Write-Host "Tip: For Antigravity, mount ~/.codex/skills in ~/.gemini/config/skills.json to share skills across Codex and Antigravity."
