# Copia os dois agentes do produto (copywriter e motion) e as referências de motion do .claude para este repositório.
$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$claude = Join-Path $env:USERPROFILE ".claude"
$agentes = @("copywriter.md", "motion.md")

foreach ($a in $agentes) { Copy-Item (Join-Path $claude "agents\$a") (Join-Path $repo "agents\$a") -Force }
$ref = Join-Path $claude "motion-referencias"
if (Test-Path $ref) {
    Copy-Item (Join-Path $ref "*") (Join-Path $repo "motion-referencias") -Recurse -Force
}
git -C $repo status --short
Write-Host "Pronto. Confira as alteracoes acima e faca o commit."
