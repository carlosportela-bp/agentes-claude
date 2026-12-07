# Agentes de copy e motion

Os dois agentes do produto (copywriting e motion design), as referências de estilo aprovadas e o motor que grava os
vídeos. A cópia que o Claude usa de verdade fica na pasta `.claude` de quem instalou; este repositório guarda o
histórico e leva tudo para outro computador.

## Agentes (`agents/`)

| Agente | Para quê |
|---|---|
| `copywriter` | Ganchos, roteiro de Reels e criativos, VSL, webinar e texto na tela, no tom da marca. |
| `motion` | Vídeos de motion (9:16 e 16:9) com prints reais, legenda palavra por palavra, voz, trilha e efeitos. Passa a copy pelo `copywriter` antes de animar. É o orquestrador: divide o trabalho entre vários `motion-worker` ao mesmo tempo. |
| `motion-worker` | Worker do `motion` (mesmo modelo): uma cena, a trilha, o material ou uma checagem. Não fala com a pessoa. |

Na primeira conversa, o agente `motion` faz as perguntas da marca (nome, cores, logo, idioma, voz, rosto, energia,
onde posta, chamada padrão, site) e salva em `.claude/marca/perfil.md`. Antes de cada vídeo ele faz um briefing curto
e pede três OKs: roteiro, quadros de estilo e o vídeo assistido com som. As perguntas saíram das correções feitas em
vídeos reais (Reel do Gregory, tutorial de instalação, Foca Educa, Athenas 1 → 2).

## Referências (`motion-referencias/`)

Vídeos aprovados que o agente `motion` usa como padrão de identidade e dinâmica:
`gregory-reel` e `tutorial-instalacao` (Python + PIL) e `athenas-1-para-2` (página HTML do Motion Studio, 16:9).

## Motor rápido em Rust (`motion-studio/`)

O `motion-studio` faz o mesmo que o motor Python (stills, tiras, vídeo com voz, palavras e desfoque de movimento, checagem
de pulos, master H.264 High 4.0 yuv420p bt709 AAC 48 kHz +faststart, cópia 720p, mix -16 LUFS), mais rápido:
- **workers:** a linha do tempo é dividida em pedaços; cada worker tem o próprio Chrome headless e o próprio ffmpeg, e
  os pedaços são juntados sem recodificar. Antes de cada pedaço o worker roda o relógio da página até ali (sem
  capturar), então o estado da página é o mesmo do render sequencial;
- **vídeo dentro da página sem busca:** os quadros de cada `<video>` são extraídos uma vez (em cache) e mostrados como
  imagem. Buscar um tempo no `<video>` custava 100 a 200 ms por quadro e era o maior gargalo;
- **11 trilhas geradas por código** (livres de direitos), escolhidas pela emoção do roteiro, com a batida alinhada aos
  cortes. Lista e licenças em `motor-motion-studio/musicas/LICENCAS.md`.

Medido no criativo real `ref-filme` (17,5 s, 1080x1920, desfoque 3 = 1575 subquadros, voz, trilha e 21 efeitos), num
notebook i5-10210U (4 núcleos, 8 GB):

Duas rodadas na mesma máquina, com outros renders de vídeo de outras sessões rodando ao mesmo tempo (8 a 19 processos
de vídeo); a rodada A foi a menos carregada, a B mais (até 44% de CPU antes de começar).

| motor | rodada A | rodada B | PSNR médio / SSIM médio contra o Python |
|---|---|---|---|
| Python (sequencial) | 304 s | 314 s | referência |
| Rust, 1 worker | 216 s | 192 s | 51,2 dB / 0,9966 |
| Rust, 2 workers | 120 s (**2,5× mais rápido**) | 136 s* | 51,4 dB / 0,9966 |
| Rust, 4 workers (padrão nesta máquina) | 110 s (**2,8×**) | 136 s | 50,7 dB / 0,9963 |
| Rust, 8 workers | 117 s | 145 s | 49,8 dB / 0,9960 |

\* na rodada B o navegador de um worker caiu no fim (máquina sobrecarregada); desde então o motor abre outro navegador
e refaz só aquela fatia, também se ele travar (testado derrubando um navegador de propósito: vídeo completo, mesma qualidade).

Qualidade: fora o quadro 0 (o Python escurece o primeiro quadro no desfoque; o Rust não), nenhum quadro fica abaixo de
40 dB contra o Python. Nas emendas entre fatias nenhum quadro pula ou repete, o áudio tem 0 ms de atraso, os 525 quadros
batem e o master sai igual ao do Python: H.264 High 4.0, yuv420p, bt709, AAC 48 kHz, -16 LUFS, faststart. Com 4 núcleos o
ganho para em ~4 workers; em máquina com mais núcleos cresce com `--workers`.

```powershell
cargo build --release --manifest-path motion-studio\Cargo.toml     # ou: .\instalar.ps1 (compila e instala)
motion-studio video pagina.html --nome reel --voz voz.wav --palavras palavras.json   # --workers N, --musica <id>
motion-studio stills pagina.html --tempos 1,2.5,4
motion-studio tiras pagina.html --cortes 2.4,5.8
motion-studio musicas --emocao "suspense, erro comum"
motion-studio musica tensao --dur 20 --saida tensao.mp3
cargo test --manifest-path motion-studio\Cargo.toml                # testes (sem navegador)
```

Precisa do ffmpeg no PATH e de um Chrome: usa o Chromium do Playwright se existir, senão Chrome ou Edge
(`MOTION_STUDIO_CHROME` escolhe outro). Para compilar: Rust (`winget install Rustlang.Rustup`) e, no Windows, as
Ferramentas de Build do Visual Studio (C++); no Mac, `xcode-select --install`.

## Motor Python (`motor-motion-studio/`)

O motor que grava a página HTML quadro a quadro (Motion Studio) e o modo rápido. Continua funcionando como reserva
enquanto o motor Rust não é aprovado; a página é a mesma para os dois. Licenças das fontes, ícones e sons em
`motor-motion-studio/licenses/` e `THIRD_PARTY_NOTICES.md`.

Precisa, no computador:
- Python 3.10 ou mais novo com `pillow`, `numpy`, `playwright`, `imageio-ffmpeg` e `faster-whisper`
  (`kokoro-onnx` só para o narrador por IA);
- Chrome ou Edge instalado (o Playwright usa o navegador do computador);
- ffmpeg (vem com o `imageio-ffmpeg`).

## Scripts (Windows)

```powershell
.\sincronizar.ps1   # copia os agentes, as referências e o motor para cá (depois: git add, commit, push)
.\instalar.ps1      # instala no .claude de quem roda e compila o motion-studio se o Rust existir
```

`instalar.ps1` salva o que já existia em `.claude\agents-backup\` antes de sobrescrever e para se o backup falhar.

## Mac

Duplo clique em **Instalar no Mac.command**. Ele instala os agentes, as referências e o motor no `~/.claude`, confere o
Python 3.10+, os pacotes e o Chrome, e pergunta antes de instalar qualquer pacote. No terminal, o mesmo: `bash instalar.sh`.

Na primeira vez o Mac pode bloquear o arquivo porque ele veio da internet (costuma acontecer quando o repositório é
baixado pelo navegador):
- botão direito no arquivo > **Abrir** > **Abrir**;
- no macOS 15 Sequoia ou mais novo: dê duplo clique, feche o aviso e vá em **Ajustes do Sistema > Privacidade e
  Segurança**; role até o aviso do arquivo e clique em **Abrir Mesmo Assim**.

Use o Python oficial do python.org. O Python do Homebrew recusa `pip install --user` ("externally-managed-environment");
o instalador avisa e abre o site se isso acontecer.

Não coloque aqui `.env`, chaves, tokens ou `settings.local.json`.
