# Copia os dois agentes do produto (copywriter e motion) e as referências de motion deste repositório para o .claude.
# Antes de sobrescrever, salva o que existe em .claude\agents-backup\<data>. Se o backup falhar, para sem copiar nada.
$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$claude = Join-Path $env:USERPROFILE ".claude"
$stamp = Get-Date -Format "yyyy-MM-dd-HHmmss"
$backup = Join-Path $claude "agents-backup\$stamp"
$agentes = @("copywriter.md", "motion.md")
$dest = Join-Path $claude "agents"
$ref = Join-Path $claude "motion-referencias"

New-Item -ItemType Directory -Force $backup | Out-Null
foreach ($a in $agentes) {
    if (Test-Path (Join-Path $dest $a)) { Copy-Item (Join-Path $dest $a) $backup }
}
if (Test-Path $ref) { Copy-Item $ref (Join-Path $backup "motion-referencias") -Recurse }

New-Item -ItemType Directory -Force $dest, $ref | Out-Null
foreach ($a in $agentes) { Copy-Item (Join-Path $repo "agents\$a") (Join-Path $dest $a) -Force }
Copy-Item (Join-Path $repo "motion-referencias\*") $ref -Recurse -Force
Write-Host "Instalado. O que existia antes ficou em $backup"
