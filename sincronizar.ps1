# Copia os dois agentes do produto (copywriter e motion), as referências de motion e o motor do Motion Studio
# para este repositório.
$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$claude = Join-Path $env:USERPROFILE ".claude"
$agentes = @("copywriter.md", "motion.md", "motion-worker.md")

foreach ($a in $agentes) { Copy-Item (Join-Path $claude "agents\$a") (Join-Path $repo "agents\$a") -Force }
$ref = Join-Path $claude "motion-referencias"
if (Test-Path $ref) {
    Copy-Item (Join-Path $ref "*") (Join-Path $repo "motion-referencias") -Recurse -Force
}
# o motor: a versão de desenvolvimento (C:\GitHub\unscrollable) ou a instalada no .claude
$motor = "C:\GitHub\unscrollable\plugin\motion-viral\engine"
if (-not (Test-Path $motor)) { $motor = Join-Path $claude "motor-motion-studio" }
if (Test-Path $motor) {
    robocopy $motor (Join-Path $repo "motor-motion-studio") /E /XD __pycache__ /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "Falha ao copiar o motor (robocopy $LASTEXITCODE)" }
}
git -C $repo status --short
Write-Host "Pronto. Confira as alteracoes acima e faca o commit."
