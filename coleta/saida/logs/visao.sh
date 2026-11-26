#!/usr/bin/env bash
# Gemma 3 e Gemma 4 com imagem (questões com figura), 15 seeds, depois do Llama 2
log() { echo "$(date -u +%H:%M:%S) $*"; }
export HF_HOME=/opt/dlami/nvme/hf HF_TOKEN=$(cat ~/.cache/huggingface/token)
( source ~/venv-llmenem/bin/activate; cd ~/LLMEnem && for m in gemma3-27b gemma4-31b; do python - "$m" <<"PY"
import sys, tomllib
from huggingface_hub import snapshot_download
c = tomllib.load(open("coleta/modelos.toml", "rb"))[sys.argv[1]]
snapshot_download(c["repo"], revision=c["revisao"], allow_patterns=["*.json", "*.safetensors", "*.model", "*.txt", "*.jinja", "*.tiktoken"])
PY
done ) > ~/visao_download.log 2>&1 && log "baixados"
until grep -q " FIM" ~/llama2_15.log; do sleep 30; done
log "teste gemma3 (4 questões)"; ~/rodar.sh --modelo gemma3-27b --imagem --seeds 0 --limite 4 --saida /opt/dlami/nvme/teste_img > ~/visao_teste.log 2>&1; log "  saída $?"
for m in gemma3-27b gemma4-31b; do
  log "$m imagem seeds 0-14"; ~/rodar.sh --modelo $m --imagem --seeds 0 1 2 3 4 5 6 7 8 9 10 11 12 13 14 > ~/r4_${m}_img.log 2>&1; log "  saída $?"
done
log FIM_VISAO
