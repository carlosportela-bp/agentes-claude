# Copia os agentes, as regras globais e as referências de motion deste repositório para o .claude.
# Antes de sobrescrever, salva o que existe em .claude\agents-backup\<data>.
$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$claude = Join-Path $env:USERPROFILE ".claude"
$stamp = Get-Date -Format "yyyy-MM-dd-HHmm"
$backup = Join-Path $claude "agents-backup\$stamp"

New-Item -ItemType Directory -Force $backup | Out-Null
if (Test-Path (Join-Path $claude "agents")) { Copy-Item (Join-Path $claude "agents\*.md") $backup -ErrorAction SilentlyContinue }
if (Test-Path (Join-Path $claude "CLAUDE.md")) { Copy-Item (Join-Path $claude "CLAUDE.md") $backup }

New-Item -ItemType Directory -Force (Join-Path $claude "agents"), (Join-Path $claude "motion-referencias") | Out-Null
Copy-Item (Join-Path $repo "agents\*.md") (Join-Path $claude "agents") -Force
Copy-Item (Join-Path $repo "claude-global\CLAUDE.md") (Join-Path $claude "CLAUDE.md") -Force
Copy-Item (Join-Path $repo "motion-referencias\*") (Join-Path $claude "motion-referencias") -Recurse -Force
Write-Host "Instalado. O que existia antes ficou em $backup"
