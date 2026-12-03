# Instala os dois agentes do produto (copywriter e motion), as referências de motion e o motor do Motion Studio
# no .claude de quem roda. Antes de sobrescrever, salva o que existe em .claude\agents-backup\<data>.
# Se o backup falhar, para sem copiar nada.
$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$claude = Join-Path $env:USERPROFILE ".claude"
$stamp = Get-Date -Format "yyyy-MM-dd-HHmmss"
$backup = Join-Path $claude "agents-backup\$stamp"
$agentes = @("copywriter.md", "motion.md")
$dest = Join-Path $claude "agents"
$ref = Join-Path $claude "motion-referencias"
$motor = Join-Path $claude "motor-motion-studio"

New-Item -ItemType Directory -Force $backup | Out-Null
foreach ($a in $agentes) {
    if (Test-Path (Join-Path $dest $a)) { Copy-Item (Join-Path $dest $a) $backup }
}
if (Test-Path $ref) { Copy-Item $ref (Join-Path $backup "motion-referencias") -Recurse }
if (Test-Path $motor) { Copy-Item $motor (Join-Path $backup "motor-motion-studio") -Recurse }

New-Item -ItemType Directory -Force $dest, $ref, $motor | Out-Null
foreach ($a in $agentes) { Copy-Item (Join-Path $repo "agents\$a") (Join-Path $dest $a) -Force }
Copy-Item (Join-Path $repo "motion-referencias\*") $ref -Recurse -Force
robocopy (Join-Path $repo "motor-motion-studio") $motor /E /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Falha ao copiar o motor (robocopy $LASTEXITCODE)" }
Write-Host "Instalado. O que existia antes ficou em $backup"
Write-Host "O motor precisa de Python 3.10+ com pillow, numpy e playwright, e do ffmpeg. Veja o README."
