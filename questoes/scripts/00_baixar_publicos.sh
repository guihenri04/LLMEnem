#!/usr/bin/env bash
# Baixa do Hugging Face os datasets públicos de questões, numa versão fixa, e
# confere o SHA-256 de cada arquivo.
#
# Uso:  ./00_baixar_publicos.sh [pasta_destino]     (padrão: data/questoes_hf)
set -euo pipefail

AQUI="$(cd "$(dirname "$0")" && pwd)"
DEST="${1:-$AQUI/../../data/questoes_hf}"
HF="https://huggingface.co/datasets"

# dataset  versão(commit)  arquivo_remoto  arquivo_local  sha256
while read -r repo rev remoto local sha; do
  arq="$DEST/$local"
  mkdir -p "$(dirname "$arq")"
  if [ ! -s "$arq" ] || ! echo "$sha  $arq" | sha256sum -c --quiet - 2>/dev/null; then
    curl -sSfL -m 300 -o "$arq" "$HF/$repo/resolve/$rev/$remoto"
  fi
  echo "$sha  $arq" | sha256sum -c --quiet - || { echo "ERRO: $arq não confere" >&2; exit 1; }
  echo "ok  $local"
done <<'LISTA'
maritaca-ai/enem b2a7257356b0f56b740d57f23f8a575542ff6c0c 2022.jsonl maritaca/2022.jsonl ed53b9262a8a77e422d73d9fdc84500ab9c6aa8491fbed23e78900854c882e44
maritaca-ai/enem b2a7257356b0f56b740d57f23f8a575542ff6c0c 2023.jsonl maritaca/2023.jsonl 69a585bac0c671dffc3b2052d4b1a583942dd991bb53d4fb5835aaaece8100d1
maritaca-ai/enem b2a7257356b0f56b740d57f23f8a575542ff6c0c 2024.jsonl maritaca/2024.jsonl 1c546297ebfffac0780a98b92bd9aeba01b84f3c15ad93d666fe90dc560dbfb3
eduagarcia/enem_challenge e7e3c60c4ac4e628a07793f8ee26b5919022da0e data/train-00000-of-00001.parquet enem_challenge/train.parquet 5c989eb7919a544778fc028e1445db2bc19fd6440481e2685e92edb812aace42
LISTA
