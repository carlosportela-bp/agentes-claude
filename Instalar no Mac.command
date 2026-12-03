#!/bin/bash
# Duplo clique no Finder para instalar. Na primeira vez o Mac pode avisar que o arquivo veio da internet:
# clique com o botão direito > Abrir > Abrir.
cd "$(dirname "$0")"
bash ./instalar.sh
echo ""
read -r -p "Pressione Enter para fechar esta janela."
