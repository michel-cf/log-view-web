param(
    [switch]$SkipGo
)

$ErrorActionPreference = "Stop"

# Resolve repository root regardless of where the script is called from
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RepoRoot

function Invoke-Step {
    param([string]$Title, [scriptblock]$Action)
    Write-Host "========================================" -ForegroundColor Cyan
    Write-Host $Title -ForegroundColor Cyan
    Write-Host "========================================" -ForegroundColor Cyan
    & $Action
    if ($LASTEXITCODE -ne 0) {
        Write-Host "`n❌ Failed at: $Title" -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

Invoke-Step "1/5 Running Python tests (pytest)..." {
    & "$RepoRoot\.venv\Scripts\pytest.exe"
}

Invoke-Step "2/5 Running Frontend unit tests..." {
    Push-Location "$RepoRoot\src\frontend"
    try { npm.cmd test } finally { Pop-Location }
}

if ($SkipGo) {
    Write-Host "========================================" -ForegroundColor Yellow
    Write-Host "3/5 Skipping Go Agent tests (-SkipGo)" -ForegroundColor Yellow
    Write-Host "========================================" -ForegroundColor Yellow
} else {
    Invoke-Step "3/5 Running Go Agent tests..." {
        Push-Location "$RepoRoot\agent"
        try { go test -v ./... } finally { Pop-Location }
    }
}

Invoke-Step "4/5 Building Frontend production assets..." {
    Push-Location "$RepoRoot\src\frontend"
    try { npm.cmd run build } finally { Pop-Location }
}

Invoke-Step "5/5 Running Playwright E2E tests..." {
    Push-Location "$RepoRoot\src\frontend"
    try {
        $env:PYTHON_BIN = "$RepoRoot\.venv\Scripts\python.exe"
        npm.cmd run test:browser
    } finally {
        Remove-Item Env:\PYTHON_BIN -ErrorAction SilentlyContinue
        Pop-Location
    }
}

Write-Host "`n✅ All test suites passed!" -ForegroundColor Green
