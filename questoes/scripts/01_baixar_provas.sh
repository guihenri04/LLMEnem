#!/usr/bin/env bash
# Baixa do INEP os cadernos de prova e gabaritos listados em provas.tsv.
#
# Uso:  ./01_baixar_provas.sh [pasta_destino]
#
# Cada arquivo é salvo como AAAA_D<dia>_<cor>_<tipo>.pdf. O que já existe e
# abre como PDF é pulado.
set -uo pipefail

AQUI="$(cd "$(dirname "$0")" && pwd)"
DEST="${1:-$AQUI/../../data/provas_enem}"
BASE="https://download.inep.gov.br"
HOST="download.inep.gov.br"
mkdir -p "$DEST"

# O servidor do INEP não envia o certificado intermediário. Em vez de desligar
# a verificação (-k), busca o intermediário no endereço que o próprio
# certificado indica (AIA) e confere contra as raízes do sistema.
CURL_CA=()
if ! curl -sS -o /dev/null -I -m 30 "$BASE/" 2>/dev/null; then
  SIS="$(curl-config --ca 2>/dev/null || true)"
  [ -f "$SIS" ] || SIS=/etc/ssl/certs/ca-certificates.crt
  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT
  for _ in 1 2 3; do
    echo | timeout 30 openssl s_client -connect "$HOST:443" -servername "$HOST" 2>/dev/null > "$TMP/s.txt"
    openssl x509 -in "$TMP/s.txt" -out "$TMP/folha.pem" 2>/dev/null && break
  done
  AIA="$(openssl x509 -in "$TMP/folha.pem" -noout -ext authorityInfoAccess \
    | sed -n 's/.*CA Issuers - URI://p' | head -1)"
  curl -sS -m 30 -o "$TMP/inter.crt" "$AIA"
  openssl x509 -inform DER -in "$TMP/inter.crt" -out "$TMP/inter.pem" 2>/dev/null \
    || cp "$TMP/inter.crt" "$TMP/inter.pem"
  if ! openssl verify -CAfile "$SIS" "$TMP/inter.pem" >/dev/null 2>&1; then
    echo "ERRO: o certificado intermediário não é confiável. Abortando." >&2
    exit 1
  fi
  cat "$SIS" "$TMP/inter.pem" > "$TMP/bundle.pem"
  CURL_CA=(--cacert "$TMP/bundle.pem")
fi

falhas=0
while IFS=$'\t' read -r ano dia cor tipo caminho; do
  [ "$ano" = "ano" ] && continue
  arq="$DEST/${ano}_D${dia}_${cor}_${tipo}.pdf"
  if [ -s "$arq" ] && head -c 5 "$arq" | grep -q '%PDF-'; then
    continue
  fi
  ok=0
  for _ in 1 2 3 4; do
    if curl -sS -f -m 600 "${CURL_CA[@]}" -o "$arq.parte" "$BASE/$caminho" \
       && head -c 5 "$arq.parte" | grep -q '%PDF-'; then
      mv "$arq.parte" "$arq"; ok=1; break
    fi
  done
  if [ "$ok" = 1 ]; then echo "ok     $(basename "$arq")"; else echo "FALHOU $caminho"; rm -f "$arq.parte"; falhas=$((falhas + 1)); fi
done < "$AQUI/provas.tsv"

echo "$(ls "$DEST"/*.pdf 2>/dev/null | wc -l) PDFs em $DEST; $falhas falhas."
[ "$falhas" = 0 ]
