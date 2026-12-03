# Agentes do Claude (Cadu)

Os subagentes que eu uso no Claude Code, as regras globais e as referências de estilo do motion.
A cópia que o Claude usa de verdade fica em `C:\Users\user\.claude\`; este repositório guarda o histórico e permite
levar tudo para outro computador.

## Agentes (`agents/`)

| Agente | Para quê |
|---|---|
| `copywriter` | Copy de anúncio, roteiro de criativo, VSL, webinar, ganchos e texto na tela (modelo Haiku). |
| `motion` | Criativos e VSL em vídeo (9:16 e 16:9): motion em PIL + ffmpeg, legenda palavra por palavra, voz, trilha e efeitos. Passa a copy pelo `copywriter` antes de animar. |
| `revisor-commit` | Revisa um commit depois de pronto: o que mudou, se resolveu o pedido e o que pode ter quebrado. Só leitura. |
| `devops` | Deploy em VM com Docker/compose via SSH, CI no GitHub Actions, monitoramento. Produção só com confirmação. |
| `seguranca` | Auditoria de segurança web e de servidor (OWASP, headers, auth, RLS, SSH, firewall). Só leitura por padrão. |
| `frontend` | Next.js, React, Tailwind, acessibilidade, performance e landing pages de conversão. |

## Outras pastas

- `claude-global/CLAUDE.md`: as regras que valem para todas as sessões (vai em `C:\Users\user\.claude\CLAUDE.md`).
- `motion-referencias/`: o código dos dois vídeos aprovados que o agente `motion` usa como padrão de identidade e
  dinâmica (`gregory-reel` e `tutorial-instalacao`). Vai em `C:\Users\user\.claude\motion-referencias\`.

## Scripts

```powershell
.\sincronizar.ps1   # copia do seu .claude para cá (depois: git add, commit, push)
.\instalar.ps1      # copia daqui para o .claude (computador novo ou depois de um git pull)
```

`instalar.ps1` salva o que já existia em `C:\Users\user\.claude\agents-backup\` antes de sobrescrever.

Não coloque aqui `.env`, chaves, tokens ou `settings.local.json`.
