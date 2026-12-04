# Receita: explicador de produto (30 s)

## Quando usar
A pessoa quer que quem assiste entenda o que o produto faz e queira testar: "um vídeo explicando o produto", "como um
explicador", geralmente com o endereço do site junto.

## Pesquisa (antes de qualquer cena)
1. Abra o site indicado com o Playwright do motor, só páginas públicas, sem login. Leia a primeira dobra, a seção "como funciona" (ou parecida), os
   preços só para entender o plano (não ponha preço na tela sem a pessoa pedir) e a chamada principal do site.
2. Escreva em uma linha cada:
   - a dor que o produto resolve, com as palavras do próprio site;
   - o que ele faz, numa frase de até 8 palavras;
   - as 3 funções que mais aparecem no site, na ordem em que o cliente usaria;
   - o resultado que o site promete (só o que está escrito lá);
   - a chamada (o botão principal do site, ex.: "Teste grátis").
3. Capture a tela real de cada função. Se o site só tiver ilustração, use com o selo "Ilustração".
4. Nada que não esteja no material entra na tela.

## Estrutura (30 s, 60 batidas de 0,5 s)
| Tempo | Função | Tela |
|---|---|---|
| 0–3 s | Gancho: a dor em uma frase curta, ou a pergunta que a pessoa se faz | tipografia grande; algo do dia a dia que quebra |
| 3–6 s | A virada: "Com o [produto]..." e o que ele faz | o logo nasce da forma do gancho e vira a primeira tela |
| 6–21 s | As 3 funções, 5 s cada: o nome da função em 2 a 4 palavras e a tela real com o cursor fazendo a ação | a mesma moldura atravessa as 3 telas; zoom no detalhe que prova a função |
| 21–26 s | O resultado, com as palavras do site | um número ou uma tela final, só se estiver no material |
| 26–30 s | A chamada (ordem do `LEIA-PRIMEIRO.md`) e o logo | botão pulsando no tempo da batida |

## Técnicas
- Um conceito só: a moldura do produto (celular, janela ou cartão) nunca sai da tela; ela muda de tamanho e de
  conteúdo a cada função.
- Cursor real clicando (`MV.cursor`), com zoom suave no ponto do clique.
- O nome de cada função entra por máscara na batida e sai antes da próxima.
- Transição entre funções: a tela atual encolhe ou desliza e a próxima é revelada (nunca crossfade).
- Legenda palavra por palavra se houver voz; sem voz, texto curto na tela, uma ideia por vez.

## Voz
Pergunte uma vez: a pessoa grava a narração (melhor), só texto na tela, ou narrador por IA (regras do `motion.md`).
Com voz, a duração de cada bloco vem do áudio real, não da tabela acima.

## Conferência
- Quem nunca viu o produto entende o que ele faz assistindo sem som? Se não, simplifique o texto da tela.
- Cada função mostra a tela de verdade fazendo a ação, não só um título.
- A chamada segue a ordem do `LEIA-PRIMEIRO.md`: a que a pessoa pediu, a do perfil, ou o botão do site.
