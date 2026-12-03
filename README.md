# Agentes de copy e motion

Os dois agentes do produto: o de copywriting e o de motion design, mais as referências de estilo que o agente de
motion usa como padrão. A cópia que o Claude usa de verdade fica em `C:\Users\user\.claude\`; este repositório guarda
o histórico e permite levar os agentes para outro computador.

## Agentes (`agents/`)

| Agente | Para quê |
|---|---|
| `copywriter` | Copy de anúncio, roteiro de criativo, VSL, webinar, ganchos e texto na tela (modelo Haiku). |
| `motion` | Criativos e VSL em vídeo (9:16 e 16:9): motion em PIL + ffmpeg, legenda palavra por palavra, voz, trilha e efeitos. Passa a copy pelo `copywriter` antes de animar. |

## Referências (`motion-referencias/`)

O código dos dois vídeos aprovados que o agente `motion` usa como padrão de identidade e dinâmica
(`gregory-reel` e `tutorial-instalacao`). Vai em `C:\Users\user\.claude\motion-referencias\`.

## Scripts

```powershell
.\sincronizar.ps1   # copia os dois agentes e as referências do seu .claude para cá (depois: git add, commit, push)
.\instalar.ps1      # copia daqui para o .claude (computador novo ou depois de um git pull)
```

`instalar.ps1` salva o que já existia em `C:\Users\user\.claude\agents-backup\` antes de sobrescrever e para se o
backup falhar.

Não coloque aqui `.env`, chaves, tokens ou `settings.local.json`.
