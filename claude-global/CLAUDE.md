# Regras do Cadu (todas as sessões)

- Fale SEMPRE em português do Brasil com o usuário: respostas, resumos, perguntas, botões e relatórios. Nunca responda em inglês, mesmo que o pensamento, o código ou as ferramentas estejam em inglês.

- Copy de anúncio, roteiro de criativo, VSL, webinar ou texto na tela: use o subagente `copywriter` (Haiku). Para montar vídeo/motion use o subagente `motion`, que passa a copy pelo `copywriter` antes de animar (se ele não conseguir chamar, chame o `copywriter` antes e entregue o texto a ele).
- Ao terminar e commitar qualquer mudança de código, rode o subagente `revisor-commit` (Agent, subagent_type "revisor-commit") passando o hash do commit e o que o usuário pediu. Mande o resultado para o usuário em linguagem simples: o que mudou, se resolveu e os riscos. Se ele apontar risco real, corrija antes do deploy, ou avise se o deploy já foi feito.
