#!/usr/bin/env bash
# Baixa os microdados do ENEM (INEP) e os complementos de redação.
#
# Uso: enem_dados/scripts/00_baixar.sh [DESTINO] [ANO_INICIAL] [ANO_FINAL]
#   padrão: <raiz do repositório>/data/microdados_enem 2009 2025
#   (2009 é o primeiro ano com TRI; antes disso não há parâmetros de item.
#    Os anos antigos existem no servidor desde 1998.)
#
# Pode ser rodado de novo: pula o que já está completo e retoma o que parou.
set -u

RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
DEST="${1:-$RAIZ/data/microdados_enem}"
INI="${2:-2009}"
FIM="${3:-2025}"
PARALELO="${PARALELO:-3}"
BASE="https://download.inep.gov.br/microdados"
HOST="download.inep.gov.br"

mkdir -p "$DEST"
DEST="$(cd "$DEST" && pwd)"
: > "$DEST/falhas.txt"

# O servidor do INEP não envia o certificado intermediário. Em vez de desligar
# a verificação (-k), busca o intermediário no endereço que o próprio
# certificado indica (AIA), confere contra as raízes do sistema e monta um
# bundle só para esta execução.
CURL_CA=()
if ! curl -sS -o /dev/null -I -m 30 "$BASE/microdados_enem_$FIM.zip" 2>/dev/null; then
  SIS="$(curl-config --ca 2>/dev/null || true)"
  [ -f "$SIS" ] || SIS=/etc/ssl/certs/ca-certificates.crt
  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT
  echo | openssl s_client -connect "$HOST:443" -servername "$HOST" 2>/dev/null \
    | openssl x509 -out "$TMP/folha.pem"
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

baixar() {
  local f="$1" remoto local_
  remoto="$(curl -s -I -m 60 "${CURL_CA[@]}" -w '%{http_code}' -o "$DEST/.$f.cab" "$BASE/$f")"
  if [ "$remoto" != 200 ]; then
    rm -f "$DEST/.$f.cab"
    echo "-- $f não existe no servidor (HTTP $remoto)"
    return 0
  fi
  remoto="$(grep -i '^content-length' "$DEST/.$f.cab" | tr -dc 0-9)"
  rm -f "$DEST/.$f.cab"
  local_="$(stat -c %s "$DEST/$f" 2>/dev/null || echo 0)"
  if [ "$local_" = "$remoto" ]; then
    echo "ok $f (já completo)"
    return 0
  fi
  [ "$local_" -gt "$remoto" ] && rm -f "$DEST/$f"
  if curl -fsSL -C - --retry 8 --retry-delay 10 --retry-all-errors \
       "${CURL_CA[@]}" -o "$DEST/$f" "$BASE/$f" \
     && [ "$(stat -c %s "$DEST/$f")" = "$remoto" ]; then
    echo "ok $f ($remoto bytes)"
  else
    echo "FALHOU $f"
    echo "$f" >> "$DEST/falhas.txt"
  fi
}

{
  for ano in $(seq "$INI" "$FIM"); do echo "microdados_enem_$ano.zip"; done
  for ano in $(seq "$INI" "$FIM"); do
    [ "$ano" -ge 2019 ] && echo "competencias_redacao_enem_$ano.zip"
  done
} > "$DEST/.lista"

# Sem GNU parallel: controla as tarefas em segundo plano com wait -n.
while read -r f; do
  while [ "$(jobs -rp | wc -l)" -ge "$PARALELO" ]; do wait -n; done
  baixar "$f" &
done < "$DEST/.lista"
wait
rm -f "$DEST/.lista"

if [ -s "$DEST/falhas.txt" ]; then
  echo "Terminou com falhas (rode de novo para retomar):"
  cat "$DEST/falhas.txt"
  exit 1
fi
rm -f "$DEST/falhas.txt"
echo "Pronto: tudo em $DEST"
