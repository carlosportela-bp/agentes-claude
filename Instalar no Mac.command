#!/bin/bash
# Duplo clique no Finder para instalar. Na primeira vez o Mac pode bloquear porque o arquivo veio da internet:
# clique com o botão direito > Abrir > Abrir. No macOS 15 Sequoia ou mais novo: dê duplo clique, feche o aviso e vá em
# Ajustes do Sistema > Privacidade e Segurança; role até o aviso deste arquivo e clique em "Abrir Mesmo Assim".
cd "$(dirname "$0")"
bash ./instalar.sh
echo ""
read -r -p "Pressione Enter para fechar esta janela." || true
