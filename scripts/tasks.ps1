[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet("up", "down", "lint", "test", "eval-smoke")]
    [string]$Task
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)]
        [scriptblock]$Command
    )
    & $Command
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}

Push-Location $RepoRoot
try {
    switch ($Task) {
        "up" {
            Invoke-Checked { docker compose up -d --build }
        }
        "down" {
            Invoke-Checked { docker compose down }
        }
        "lint" {
            Invoke-Checked { uv run ruff check . }
            Invoke-Checked { uv run mypy agent pipelines evals }
            Push-Location (Join-Path $RepoRoot "gateway")
            try {
                Invoke-Checked { npm run lint }
                Invoke-Checked { npm run typecheck }
            }
            finally {
                Pop-Location
            }
        }
        "test" {
            Invoke-Checked { uv run pytest }
            Push-Location (Join-Path $RepoRoot "gateway")
            try {
                Invoke-Checked { npm test }
            }
            finally {
                Pop-Location
            }
        }
        "eval-smoke" {
            Write-Output "Phase 0 placeholder: eval-smoke will run 20 synthetic personas in Phase 3."
        }
    }
}
finally {
    Pop-Location
}
