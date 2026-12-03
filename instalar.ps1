# Copia os agentes, as regras globais e as referências de motion deste repositório para o .claude.
# Antes de sobrescrever, salva o que existe em .claude\agents-backup\<data>. Se o backup falhar, para sem copiar nada.
$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$claude = Join-Path $env:USERPROFILE ".claude"
$stamp = Get-Date -Format "yyyy-MM-dd-HHmm"
$backup = Join-Path $claude "agents-backup\$stamp"

New-Item -ItemType Directory -Force $backup | Out-Null
$agents = Join-Path $claude "agents"
if (Test-Path (Join-Path $agents "*.md")) { Copy-Item (Join-Path $agents "*.md") $backup }
if (Test-Path (Join-Path $claude "CLAUDE.md")) { Copy-Item (Join-Path $claude "CLAUDE.md") $backup }
$ref = Join-Path $claude "motion-referencias"
if (Test-Path $ref) { Copy-Item $ref (Join-Path $backup "motion-referencias") -Recurse }

New-Item -ItemType Directory -Force $agents, $ref | Out-Null
Copy-Item (Join-Path $repo "agents\*.md") $agents -Force
Copy-Item (Join-Path $repo "claude-global\CLAUDE.md") (Join-Path $claude "CLAUDE.md") -Force
Copy-Item (Join-Path $repo "motion-referencias\*") $ref -Recurse -Force
Write-Host "Instalado. O que existia antes ficou em $backup"
