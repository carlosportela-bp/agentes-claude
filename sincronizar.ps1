# Copia os agentes, as regras globais e as referências de motion do .claude para este repositório.
$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$claude = Join-Path $env:USERPROFILE ".claude"

Copy-Item (Join-Path $claude "agents\*.md") (Join-Path $repo "agents") -Force
Copy-Item (Join-Path $claude "CLAUDE.md") (Join-Path $repo "claude-global\CLAUDE.md") -Force
$ref = Join-Path $claude "motion-referencias"
if (Test-Path $ref) {
    Copy-Item (Join-Path $ref "*") (Join-Path $repo "motion-referencias") -Recurse -Force
}
git -C $repo status --short
Write-Host "Pronto. Confira as alteracoes acima e faca o commit."
