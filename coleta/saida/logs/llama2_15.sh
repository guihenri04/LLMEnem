#!/usr/bin/env bash
# Llama 2 13B: seeds 3-14 no modo principal e com alternativas embaralhadas (confirmação de H3)
log() { echo "$(date -u +%H:%M:%S) $*"; }
export HF_HOME=/opt/dlami/nvme/hf HF_TOKEN=$(cat ~/.cache/huggingface/token)
( source ~/venv-llmenem/bin/activate; cd ~/LLMEnem && python - <<"PY"
import tomllib
from huggingface_hub import snapshot_download
c = tomllib.load(open("coleta/modelos.toml", "rb"))["llama2-13b"]
snapshot_download(c["repo"], revision=c["revisao"], allow_patterns=["*.json", "*.safetensors", "*.model", "*.txt"])
PY
) > ~/llama2_download.log 2>&1 && log "baixado"
log "raciocinio 3-14";  ~/rodar.sh --modelo llama2-13b --seeds 3 4 5 6 7 8 9 10 11 12 13 14 > ~/r3_llama2_rac.log 2>&1; log "  saída $?"
log "embaralhado 3-14"; ~/rodar.sh --modelo llama2-13b --seeds 3 4 5 6 7 8 9 10 11 12 13 14 --embaralhar > ~/r3_llama2_emb.log 2>&1; log "  saída $?"
log FIM
