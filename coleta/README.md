# coleta: respostas dos modelos de linguagem

Aplica as questões de `questoes/` a modelos abertos com o vLLM e grava cada
resposta, bruta e já corrigida. Cada **respondente** é um par modelo × seed. Aqui
também estão os dois testes de contaminação que não usam as respostas do modo
principal: o de memorização (H3c) e a busca no corpus de treino do OLMo (H3d).

| Arquivo | O que faz |
|---|---|
| `modelos.toml` | modelos, com o commit do Hugging Face (`revisao`), a data de corte de treino e a fonte dessa data |
| `coletar.py` | aplica as questões a um modelo, uma seed ou várias de uma vez, em qualquer modo (abaixo) |
| `combinar_imagem.py` | completa o modo com imagem com as respostas do modo texto nas questões sem figura |
| `memorizacao.py` | H3c: o modelo base completa a segunda metade do enunciado a partir da primeira |
| `olmo_infinigram.py` | H3d: conta, pela API do infini-gram, quantas vezes trechos de cada questão aparecem nos dados de treino do OLMo 2 |
| `requirements.txt` | dependências da máquina com GPU |
| `saida/` | tudo o que a coleta produziu (respostas, logs, ambiente) |

## Modelos

| Chave | Modelo (Hugging Face) | Corte de treino | Seeds no modo principal |
|---|---|---|---:|
| `llama2-13b` | `meta-llama/Llama-2-13b-chat-hf` | set/2022 | 15 |
| `llama3-8b` | `meta-llama/Meta-Llama-3-8B-Instruct` | mar/2023 | 15 |
| `olmo2-32b` | `allenai/OLMo-2-0325-32B-Instruct` | dez/2023 | 3 |
| `gemma3-27b` | `google/gemma-3-27b-it` | ago/2024 | 15 |
| `gemma4-31b` | `google/gemma-4-31B-it` | jan/2025 | 15 |

Os modelos base correspondentes (`*-base` em `modelos.toml`) só entram no teste
de memorização. A revisão de cada repositório está fixada, para que a coleta
possa ser refeita com exatamente os mesmos pesos.

## Modos

| Pasta em `saida/<modelo>/` | Opções de `coletar.py` | O que o modelo recebe | Seeds |
|---|---|---|---|
| `raciocinio` | (padrão) | questão em texto, figuras descritas entre colchetes; raciocina brevemente e termina com "Resposta: X" | 15 (OLMo: 3) |
| `raciocinio_embaralhado` | `--embaralhar` | igual, com as alternativas em outra ordem; a correta sempre muda de letra (H3b) | 3 (Llama 2: 15) |
| `direto` | `--modo direto` | só "Resposta: X", sem explicação | 3 |
| `raciocinio_imagem` | `--imagem` | questões com figura como imagem recortada do caderno azul, sem as descrições (só Gemma 3 e 4) | 15 |

Em todos os modos a temperatura é 0,7 e o top-p 0,95. A semente de cada questão
é derivada de modelo, seed, ano e item (`semente()`), então a mesma resposta sai
de novo em qualquer ordem de execução. As instruções exatas estão em `INSTRUCAO`
e `INSTRUCAO_IMAGEM`, no início de `coletar.py` (`VERSAO_PROMPT = "v1"`).

A letra é lida da resposta por regras em ordem de prioridade (`extrair_letra()`):
o formato pedido, uma frase do tipo "a resposta é C)", a última linha começando
por uma alternativa ou só a letra. A regra usada fica em `TX_REGRA_LETRA`, e
resposta sem letra válida conta como erro na pontuação.

## Saída

As respostas ficam em `saida/<modelo>/<modo>/seed_<s>/parte_<n>.parquet`, em
lotes pequenos: se a execução cair, a seguinte pula o que já foi respondido. Cada
pasta de modo tem um `execucao.json` com a configuração usada. São 199.800
respostas no total, uma linha por modelo × modo × seed × questão:

| Coluna | O que é |
|---|---|
| `MODELO`, `REVISAO`, `MODO`, `SEED` | respondente e condição |
| `NU_ANO`, `CO_ITEM`, `SG_AREA`, `TP_LINGUA` | questão (liga com `questoes/` e `enem_dados/itens`) |
| `TX_RESPOSTA_BRUTA` | texto gerado pelo modelo |
| `TX_ORDEM`, `TX_LETRA_MOSTRADA` | ordem das alternativas mostrada e letra escolhida, no modo embaralhado |
| `TX_LETRA`, `TX_REGRA_LETRA` | letra na ordem original e regra que a encontrou |
| `TX_GABARITO`, `IN_ACERTO` | gabarito do INEP e acerto |
| `QT_TOKENS_ENTRADA`, `QT_TOKENS_SAIDA`, `TX_FIM` | tamanho do prompt e da resposta, motivo do fim da geração |
| `TEMPERATURA`, `TOP_P`, `VERSAO_PROMPT`, `VERSAO_VLLM` | configuração |

Outros arquivos em `saida/`:

- `memorizacao/<modelo>-base.parquet`: continuação gerada, texto verdadeiro,
  palavras iguais em sequência e ROUGE-L, por questão.
- `olmo_infinigram.parquet` e `olmo_infinigram_controles.parquet`: contagens por
  trecho e por questão; `olmo_infinigram_cache.jsonl` guarda as respostas da API,
  para a tabela poder ser remontada sem consultar de novo (`--so-cache`).
- `ambiente.txt`: `pip freeze` da máquina da coleta.
- `logs/`: saída de cada execução, com horários. Os registros de quando e por que
  cada rodada foi feita estão em `analise/DECISOES.md`.

## Como refazer

Numa máquina com GPU (a coleta usou uma só, com 96 GB), com Python 3.11 ou mais
novo e acesso aos modelos restritos (Llama e Gemma) no Hugging Face:

```bash
pip install -r coleta/requirements.txt
export HF_TOKEN=...                      # token com a licença dos modelos aceita

# modo principal, 15 seeds
python coleta/coletar.py --modelo llama3-8b --seeds 0 1 2 3 4 5 6 7 8 9 10 11 12 13 14
# alternativas embaralhadas e só a letra, 3 seeds
python coleta/coletar.py --modelo llama3-8b --seeds 0 1 2 --embaralhar
python coleta/coletar.py --modelo llama3-8b --seeds 0 1 2 --modo direto
# figuras em imagem (Gemma 3 e 4; precisa de questoes/imagens, gerado por questoes/scripts/02_extrair.py)
python coleta/coletar.py --modelo gemma3-27b --imagem --seeds 0 1 2 3 4 5 6 7 8 9 10 11 12 13 14
python coleta/combinar_imagem.py

# contaminação
python coleta/memorizacao.py --modelo llama3-8b-base
python coleta/olmo_infinigram.py         # sem GPU; consulta a API pública
```

Para testar a instalação antes de uma rodada longa, `--limite 4` responde só as
quatro primeiras questões. Os scripts em `saida/logs/` chamam `~/rodar.sh`, um
atalho da máquina da coleta que não foi versionado; as opções passadas a ele são
as de `coletar.py`.
