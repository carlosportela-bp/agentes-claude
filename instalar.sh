#!/bin/bash
# Instala os agentes de copy e motion, as referências e o motor do Motion Studio no ~/.claude (Mac e Linux).
# Antes de sobrescrever, salva o que existe em ~/.claude/agents-backup/<data>. Se algo falhar, para.
set -euo pipefail

REPO="$(cd "$(dirname "$0")" && pwd)"
CLAUDE="$HOME/.claude"
STAMP="$(date +%Y-%m-%d-%H%M%S)"
BACKUP="$CLAUDE/agents-backup/$STAMP"

echo ""
echo "== Instalando os agentes de copy e motion =="
mkdir -p "$BACKUP" "$CLAUDE/agents" "$CLAUDE/motion-referencias" "$CLAUDE/motor-motion-studio"

for a in copywriter.md motion.md motion-worker.md; do
  if [ -f "$CLAUDE/agents/$a" ]; then cp "$CLAUDE/agents/$a" "$BACKUP/"; fi
done
if [ -d "$CLAUDE/motion-referencias" ]; then cp -R "$CLAUDE/motion-referencias" "$BACKUP/"; fi
if [ -d "$CLAUDE/motor-motion-studio" ]; then cp -R "$CLAUDE/motor-motion-studio" "$BACKUP/"; fi

cp "$REPO/agents/copywriter.md" "$REPO/agents/motion.md" "$REPO/agents/motion-worker.md" "$CLAUDE/agents/"
cp -R "$REPO/motion-referencias/." "$CLAUDE/motion-referencias/"
cp -R "$REPO/motor-motion-studio/." "$CLAUDE/motor-motion-studio/"
echo "Agentes instalados. O que existia antes ficou em: $BACKUP"

# ---- motor em Rust (motion-studio): compila se o Rust estiver instalado ----
CARGO="$(command -v cargo || true)"
if [ -z "$CARGO" ] && [ -x "$HOME/.cargo/bin/cargo" ]; then CARGO="$HOME/.cargo/bin/cargo"; fi
if [ -n "$CARGO" ]; then
  echo "Compilando o motor rapido (motion-studio), leva alguns minutos na primeira vez..."
  "$CARGO" build --release --manifest-path "$REPO/motion-studio/Cargo.toml"
  mkdir -p "$CLAUDE/motor-motion-studio/bin"
  cp "$REPO/motion-studio/target/release/motion-studio" "$CLAUDE/motor-motion-studio/bin/motion-studio"
  echo "Motor rapido instalado em $CLAUDE/motor-motion-studio/bin/motion-studio"
else
  echo "Rust nao encontrado: o motor rapido (motion-studio) nao foi compilado; o motor Python continua funcionando."
  echo "Para ter o motor rapido: instale o Rust em https://rustup.rs (e o Xcode Command Line Tools: xcode-select --install) e rode de novo."
fi
if ! command -v ffmpeg >/dev/null 2>&1; then echo "O motor rapido precisa do ffmpeg no PATH: brew install ffmpeg"; fi

# ---- o que o motor precisa no computador ----
echo ""
echo "== Conferindo o que o motor de video precisa =="
PY=""
PIP_FALHOU=0
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    PY="$(command -v "$c")"; break
  fi
done

if [ -z "$PY" ]; then
  echo "Falta o Python 3.10 ou mais novo."
  echo "Baixe o instalador oficial em https://www.python.org/downloads/macos/ , instale e rode este arquivo de novo."
  if command -v open >/dev/null 2>&1; then open "https://www.python.org/downloads/macos/"; fi
  exit 0
fi
echo "Python ok: $PY"

FALTA="$("$PY" - <<'EOF'
import importlib.util
mods = {"PIL": "pillow", "numpy": "numpy", "playwright": "playwright", "imageio_ffmpeg": "imageio-ffmpeg", "faster_whisper": "faster-whisper"}
print(" ".join(p for m, p in mods.items() if importlib.util.find_spec(m) is None))
EOF
)"
if [ -n "$FALTA" ]; then
  echo "Faltam estes pacotes do Python: $FALTA"
  R="n"
  read -r -p "Posso instalar agora? (s/n) " R || R="n"
  if [ "$R" = "s" ] || [ "$R" = "S" ]; then
    if ! "$PY" -m pip install --user $FALTA; then
      PIP_FALHOU=1
      echo ""
      echo "O pip nao conseguiu instalar (o motivo esta na mensagem acima)."
      echo "Se aparecer \"externally-managed-environment\", o Python e o do Homebrew: instale o Python oficial em"
      echo "https://www.python.org/downloads/macos/ e rode este arquivo de novo. Se for falta de internet, so rode de novo."
    fi
  else
    PIP_FALHOU=1
    echo "Tudo bem. Para instalar depois: $PY -m pip install --user $FALTA"
  fi
else
  echo "Pacotes do Python ok."
fi

if [ -d "/Applications/Google Chrome.app" ] || [ -d "/Applications/Microsoft Edge.app" ]    || [ -d "$HOME/Applications/Google Chrome.app" ] || [ -d "$HOME/Applications/Microsoft Edge.app" ]; then
  echo "Navegador ok (Chrome ou Edge)."
else
  echo "Instale o Google Chrome (https://www.google.com/chrome/): o motor grava os videos com ele."
fi

echo ""
if [ "$PIP_FALHOU" = "1" ]; then
  echo "Os agentes foram instalados, mas ainda faltam pacotes do Python ($FALTA). Sem eles o motor nao grava video."
  echo "Resolva o aviso acima e rode este arquivo de novo."
  exit 0
fi
echo "Pronto. Abra o Claude Code e peca: \"Faz um video de motion sobre ...\". Na primeira vez o agente faz algumas perguntas sobre a sua marca."
