# Agentes de copy e motion

Os dois agentes do produto (copywriting e motion design), as referências de estilo aprovadas e o motor que grava os
vídeos. A cópia que o Claude usa de verdade fica na pasta `.claude` de quem instalou; este repositório guarda o
histórico e leva tudo para outro computador.

## Agentes (`agents/`)

| Agente | Para quê |
|---|---|
| `copywriter` | Ganchos, roteiro de Reels e criativos, VSL, webinar e texto na tela, no tom da marca. |
| `motion` | Vídeos de motion (9:16 e 16:9) com prints reais, legenda palavra por palavra, voz, trilha e efeitos. Passa a copy pelo `copywriter` antes de animar. |

Na primeira conversa, o agente `motion` faz as perguntas da marca (nome, cores, logo, idioma, voz, rosto, energia,
onde posta, chamada padrão, site) e salva em `.claude/marca/perfil.md`. Antes de cada vídeo ele faz um briefing curto
e pede três OKs: roteiro, quadros de estilo e o vídeo assistido com som. As perguntas saíram das correções feitas em
vídeos reais (Reel do Gregory, tutorial de instalação, Foca Educa, Athenas 1 → 2).

## Referências (`motion-referencias/`)

Vídeos aprovados que o agente `motion` usa como padrão de identidade e dinâmica:
`gregory-reel` e `tutorial-instalacao` (Python + PIL) e `athenas-1-para-2` (página HTML do Motion Studio, 16:9).

`receitas/`: pedidos curtos que viram um plano completo (showreel de marca de 15 ou 40 s, explicador de produto de
30 s). O agente lê `receitas/LEIA-PRIMEIRO.md` quando o pedido vem em uma frase.

## Motor (`motor-motion-studio/`)

O motor que grava a página HTML quadro a quadro (Motion Studio) e o modo rápido. Licenças das fontes, ícones e sons em
`motor-motion-studio/licenses/` e `THIRD_PARTY_NOTICES.md`.

Precisa, no computador:
- Python 3.10 ou mais novo com `pillow`, `numpy`, `playwright`, `imageio-ffmpeg` e `faster-whisper`
  (`kokoro-onnx` só para o narrador por IA);
- Chrome ou Edge instalado (o Playwright usa o navegador do computador);
- ffmpeg (vem com o `imageio-ffmpeg`).

## Scripts (Windows)

```powershell
.\sincronizar.ps1   # copia os agentes, as referências e o motor para cá (depois: git add, commit, push)
.\instalar.ps1      # instala no .claude de quem roda (computador novo ou depois de um git pull)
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
