#!/usr/bin/env bash
# Gera os anexos da release em dist/: .whl, instalador Windows (.zip) e SHA256SUMS.
# Mesmo conteúdo do instalador\gerar_instalador.ps1 (que continua servindo para gerar no Windows).
# Confere o .whl instalando num ambiente limpo. ONU_ROOT: checkout a empacotar (padrão: pasta do projeto).
set -euo pipefail
ROOT="${ONU_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
cd "$ROOT"
VERSION=$(python scripts/release_notes.py --check)
NOME="onu-dns-bot-$VERSION-instalador"

rm -rf dist build onu_dns_bot.egg-info
mkdir -p "dist/$NOME/pacote"
python -m pip wheel -q --no-deps -w "dist/$NOME/pacote" .
rm -rf build onu_dns_bot.egg-info
WHL=$(ls "dist/$NOME/pacote/"*.whl)

for f in instalador/instalar.bat instalador/instalar.ps1 instalador/desinstalar.bat \
         instalador/desinstalar.ps1 instalador/LEIA-ME_INSTALACAO.txt \
         MANUAL_DE_OPERACAO.txt README.md LICENSE .env.example hosts.example.txt; do
  cp "$f" "dist/$NOME/"
done

# .whl instalado num ambiente limpo: o comando sobe e informa a versão certa
VENV=$(mktemp -d)
python -m venv "$VENV"
"$VENV/bin/pip" install -q "$WHL"
SAIDA=$("$VENV/bin/onu-dns-bot" --version)
[ "$SAIDA" = "onu-dns-bot $VERSION" ] || { echo "ERRO: --version respondeu '$SAIDA'"; exit 1; }
rm -rf "$VENV"

cp "$WHL" dist/
(cd "dist/$NOME" && python -c "
import os, sys, zipfile
with zipfile.ZipFile(sys.argv[1], 'w', zipfile.ZIP_DEFLATED) as z:
    for raiz, _, arquivos in os.walk('.'):
        for a in sorted(arquivos):
            caminho = os.path.join(raiz, a)
            z.write(caminho, os.path.relpath(caminho, '.'))
" "../$NOME.zip")
rm -rf "dist/$NOME"
(cd dist && sha256sum -- *.zip *.whl > SHA256SUMS)
ls -l dist
