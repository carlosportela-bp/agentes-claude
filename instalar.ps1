# Instala os dois agentes do produto (copywriter e motion), as referências de motion e o motor do Motion Studio
# no .claude de quem roda. Antes de sobrescrever, salva o que existe em .claude\agents-backup\<data>.
# Se o backup falhar, para sem copiar nada.
$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$claude = Join-Path $env:USERPROFILE ".claude"
$stamp = Get-Date -Format "yyyy-MM-dd-HHmmss"
$backup = Join-Path $claude "agents-backup\$stamp"
$agentes = @("copywriter.md", "motion.md", "motion-worker.md")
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

# motor em Rust (motion-studio): compila se o Rust estiver instalado; sem ele, o motor Python continua funcionando
# caminho completo do cargo.exe: no PATH ou na pasta padrao do rustup (instalado mas fora do PATH)
$cargo = $null
$c = Get-Command cargo -ErrorAction SilentlyContinue
if ($c) { $cargo = $c.Source }
elseif (Test-Path "$env:USERPROFILE\.cargo\bin\cargo.exe") { $cargo = "$env:USERPROFILE\.cargo\bin\cargo.exe" }
if ($cargo) {
    Write-Host "Compilando o motor rapido (motion-studio), leva alguns minutos na primeira vez..."
    & $cargo build --release --manifest-path (Join-Path $repo "motion-studio\Cargo.toml")
    if ($LASTEXITCODE -ne 0) { throw "Falha ao compilar o motion-studio" }
    New-Item -ItemType Directory -Force (Join-Path $motor "bin") | Out-Null
    Copy-Item (Join-Path $repo "motion-studio\target\release\motion-studio.exe") (Join-Path $motor "bin\motion-studio.exe") -Force
    Write-Host "Motor rapido instalado em $motor\bin\motion-studio.exe"
} else {
    Write-Host "Rust nao encontrado: o motor rapido (motion-studio) nao foi compilado. Para ter ele, instale o Rust"
    Write-Host "(winget install Rustlang.Rustup) e as Ferramentas de Build do Visual Studio (C++), e rode este instalador de novo."
}
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { Write-Host "Falta o ffmpeg no PATH: winget install Gyan.FFmpeg" }
Write-Host "O motor Python (reserva) precisa de Python 3.10+ com pillow, numpy e playwright. Veja o README."
