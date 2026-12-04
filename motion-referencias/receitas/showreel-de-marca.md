# Receita: showreel de marca ("vá com tudo")

## Quando usar
A pessoa quer um vídeo curto que impressione pelo próprio motion: "como um showreel", "mostre do que você é capaz",
"vá com tudo". O objetivo é a marca parecer cara e moderna em poucos segundos, não explicar cada função.

## Pesquisa (antes de qualquer cena)
1. Abra o site que a pessoa indicar (ou o site anotado no perfil da marca) com o Playwright do motor, só páginas públicas, sem login. Leia o texto da primeira dobra, os
   títulos e o rodapé; capture a primeira dobra e 3 a 5 seções em 1080 de largura, sem barra do navegador.
2. Tire 3 verdades do material, uma linha cada: o que o produto faz, para quem, e qual é a imagem que só ele tem
   (a tela principal, um gesto, um número, uma forma do logo).
3. Tire as cores, a fonte do título e a forma mais marcante do logo. Isso vira o conceito.
4. Anote o botão principal do site. Ele só vira a chamada final se a pessoa não pediu outra e o perfil não tiver chamada padrão (ordem no `LEIA-PRIMEIRO.md`).
5. Nada que não esteja no material entra na tela (nenhum número inventado, nenhum cliente inventado).

## Estrutura
**15 s (30 batidas de 0,5 s, 6 a 8 cenas):**
| Tempo | Função |
|---|---|
| 0–1,5 s | Gancho visual: a forma do logo nasce e já se transforma em outra coisa (com vídeo de rosto, ele abre o vídeo e a forma do logo entra logo depois) |
| 1,5–5 s | A frase principal da marca em tipografia cinética, palavra por palavra na batida |
| 5–10 s | 2 ou 3 telas reais do produto passando dentro da mesma forma (morph de uma tela para a outra) |
| 10–13 s | O momento "uau": a técnica mais forte do vídeo, num único elemento grande |
| 13–15 s | Logo grande e a chamada, a forma voltando ao logo do início |

**40 s (3 atos, 80 batidas):**
| Tempo | Ato |
|---|---|
| 0–3 s | Gancho: a forma do logo e uma frase de 3 a 5 palavras |
| 3–14 s | Ato 1, o problema ou o mundo antes, com tipografia e formas |
| 14–30 s | Ato 2, o produto: 4 a 6 telas reais, cada uma com uma técnica diferente, sempre ligadas pelo mesmo conceito |
| 30–37 s | Ato 3, o resultado ou a promessa da marca (só o que está no material), o momento "uau" |
| 37–40 s | Logo, frase final e a chamada |

## Técnicas (mostre variedade, mas sempre a serviço da marca)
Use pelo menos 5 destas, uma por cena, nunca duas brigando no mesmo quadro:
- forma que vira tela e tela que vira forma (`MV.morph`);
- tipografia cinética: palavra que estica, quebra, ou é revelada por máscara na batida;
- tela real do produto com cursor clicando (`MV.cursor`) e zoom no detalhe que importa;
- profundidade com camadas (parallax lento no fundo, rápido na frente);
- entrada rápida com desfoque (`MV.whip`) para os cortes de impacto;
- meio-tom ou grão (`MV.halftone`) para uma cena de textura;
- contagem de número só se o número estiver no material;
- desfoque de movimento real em toda gravação (`window.MOTION_BLUR = 3`).

O momento "uau" é UMA ideia executada com perfeição (por exemplo: a interface se dobra e vira o logo), não uma pilha
de efeitos.

## Som
Sem voz por padrão: a trilha manda. Batida a 120 BPM gerada pelo motor, com impacto nos cortes, chicote nas entradas
rápidas e um "tique" nos textos. Se a pessoa quiser voz, siga a seção de voz do `motion.md`.

## Conferência
- A folha de 6 imagens precisa parecer de 6 técnicas diferentes e, ao mesmo tempo, da mesma marca.
- Nenhuma cena parada mais de 1,5 s; nenhum texto sobreposto; nada surge do nada.
- Sem efeitos da lista de proibidos do `motion.md` (neon, partículas, crossfade, quique de desenho animado).
- Pergunte a si mesmo: "um motion designer sênior assinaria isso?" Se não, refaça a cena mais fraca antes de mostrar.
