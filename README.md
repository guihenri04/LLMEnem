# LLMs on the ENEM Scale

**Does a language model's score measure the same construct as a student's?**

Guilherme Evangelista · Artur Xavier · Victoria Flores
Department of Computer Science, Universidade Federal de Minas Gerais (UFMG)

📄 Paper: [`paper/LLMs_on_the_ENEM_Scale.pdf`](paper/LLMs_on_the_ENEM_Scale.pdf)

---

Language models already obtain high scores on ENEM, the Brazilian national university entrance
exam. But ENEM is scored with Item Response Theory (IRT), and an IRT score only means the same
thing for two examinees when both answer *in the way the model expects*: getting roughly the same
items right and wrong. This repository scores five open LLMs **exactly as INEP scores a student**
(3PL model, official item parameters, EAP proficiency on the ENEM scale) and compares each model
with real students of the same proficiency θ, drawn from the official microdata
(about 95 million test takers, 2009–2025).

We test three hypotheses on the 1,480 multiple-choice items of the 2018–2025 editions:

| | Hypothesis | Result |
|---|---|---|
| **H1** | An LLM's response pattern is more aberrant than that of students with the same θ (person fit, l\*z). | **Supported for 4 of 5 models**, also without figure-dependent items. |
| **H2** | LLMs show differential functioning, doing relatively worse on figure-dependent items. | **Supported.** Negative figure effect in all 5 models (significant in 4); it roughly doubles when the figure is given as an image. |
| **H3** | Scores are inflated by contamination (exams in the training data). | **Only partially supported.** The only signal comes from Llama 2 13B and disappears when it is removed. |

## Main results

| Model | Training cutoff | Seeds | Accuracy | l\*z percentile (95% CI)¹ | Figure effect² |
|---|---|---:|---:|---|---:|
| Llama 2 13B | Sep 2022 | 15 | 46% | 0.19 [0.14, 0.24] | −3.2 pp |
| Llama 3 8B | Mar 2023 | 15 | 62% | 0.24 [0.17, 0.31] | −8.9 pp |
| OLMo 2 32B | Dec 2023 | 3 | 71% | 0.25 [0.18, 0.32] | −12.7 pp |
| Gemma 3 27B | Aug 2024 | 15 | 86% | 0.29 [0.23, 0.36] | −8.9 pp |
| Gemma 4 31B | Jan 2025 | 15 | 97% | 0.47 [0.37, 0.56] | −3.3 pp |

¹ Mean percentile of the model's l\*z among students with the same θ (|Δθ| < 0.15); 0.5 corresponds
to a typical student, and lower means more aberrant.
² Accuracy difference relative to students with the same θ, figure-dependent items minus text-only items.

With the figure shown as an image instead of a text description (exploratory, Gemma 3 and
Gemma 4 only), the figure effect goes from −8.9 to −18.3 pp and from −3.3 to −7.6 pp, and
Gemma 4 becomes distinguishable from students in H1. Full tables, figures and discussion are in
the paper.

## Repository structure

The code, comments and internal documentation are in Portuguese. The top-level folders form a
pipeline, from raw INEP data to the analyses:

```
LLMEnem/
├── paper/          the paper (PDF)
├── enem_dados/     ENEM microdata 2009–2025 → Parquet: items, IRT parameters, answer keys, booklets
├── questoes/       item bank: text, options and figure descriptions linked to INEP item codes
├── tri/            IRT engine: 3PL, EAP/MAP, ENEM scale, l*z with Snijders' correction
├── coleta/         LLM response collection with vLLM (GPU) and contamination probes
└── analise/        scoring of models and students, H1–H3 analyses, figures and report
```

| Folder | English | What it contains | Docs |
|---|---|---|---|
| [`enem_dados/`](enem_dados/) | ENEM data | Reproducible conversion of the INEP microdata zips to Parquet with a harmonized schema. Only the item tables are versioned; the respondent tables (≈ 8 GB) are rebuilt by the scripts. | [README](enem_dados/README.md) |
| [`questoes/`](questoes/) | items | The 1,480 items of 2018–2025 (431 depend on a figure), extracted from the INEP PDFs and checked against page images, or taken from public datasets. | [README](questoes/README.md) |
| [`tri/`](tri/) | IRT | 3PL engine that reproduces the official ENEM score (30 of 32 area–edition pairs, mean error ≤ 0.05 points), l\*z simulation and recalibration of the 2 pairs whose published parameters do not reproduce the score. | [README](tri/README.md) |
| [`coleta/`](coleta/) | collection | Prompts, model registry with pinned Hugging Face revisions, raw answers of every model × mode × seed, memorization test and OLMo training-corpus search. | [README](coleta/README.md) |
| [`analise/`](analise/) | analysis | θ and l\*z for models and students, H1–H3 scripts, result tables (`saida/*.csv`), pre-registration and decision log. | [README](analise/README.md) |

### Research process

The hypotheses of the main round were **pre-registered** before any data were collected
([`analise/PREREGISTRO.md`](analise/PREREGISTRO.md)). Every decision made during data collection and
analysis is logged with its time and motivation in [`analise/DECISOES.md`](analise/DECISOES.md), and
analyses added afterwards (the image condition, Llama 2 with 15 seeds) are reported as exploratory.
A longer write-up of the results, in Portuguese, is in [`analise/RESULTADOS.md`](analise/RESULTADOS.md).

## Where each result in the paper comes from

| Paper | Script | Output |
|---|---|---|
| §3.1 IRT engine validation | `tri/escala.py` | `tri/validacao_escala.csv` |
| §3.1 Recalibrated parameters (Natural Sciences 2018, Mathematics 2019) | `tri/recalibrar.py` | `tri/parametros_recalibrados.csv`, `tri/validacao_recalibracao.json` |
| Table 1 (scores, accuracy) | `analise/pontuar.py`, `analise/relatorio.py` | `analise/saida/llms.parquet`, `analise/saida/relatorio.html` |
| Table 2, Figure 1a (H1) | `analise/h1.py` | `analise/saida/h1_resumo.csv`, `h1_casos.csv` |
| Table 3, Figure 1b (H2) | `analise/h2.py` | `analise/saida/h2_resumo.csv`, `h2_grupos.csv`, `h2_questoes.csv` |
| Table 4, Figure 2 (image condition) | `analise/h1.py`, `analise/h2.py` | rows with `modo = raciocinio_imagem` in `h1_resumo.csv` and `h2_resumo.csv` |
| Table 5, Figure 3 (H3) | `analise/h3.py` | `analise/saida/h3_resumo.csv`, `h3_por_edicao.csv`, `h3_embaralhamento.csv`, `h3_memorizacao.csv` |

In the output files, `raciocinio` is the main condition (brief reasoning, then “Resposta: X”),
`raciocinio_embaralhado` uses shuffled options, `direto` asks for the letter only, and
`raciocinio_imagem` gives figure-dependent items as images.

## Reproducing the results

Requires Python ≥ 3.11. The analysis environment:

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
```

The scripts are meant to be run from the repository root, as `.venv/bin/python -I <script>`.
Reproduction has three levels, from cheapest to most expensive.

**1. From the versioned outputs (minutes, no GPU, no microdata).** The raw answers of every model
are in `coleta/saida/`, so the model scores, the H3 contamination tests and the summary report can
be recomputed directly:

```bash
.venv/bin/python -I analise/pontuar.py --so llms   # θ, ENEM score and l*z of each model × seed
.venv/bin/python -I analise/h3.py                  # H3a–H3d
.venv/bin/python -I analise/relatorio.py           # analise/saida/relatorio.html
```

**2. Student reference, H1 and H2 (needs the INEP microdata).** H1 and H2 compare models
with students, so they need the item-level responses in the microdata (≈ 15 GB of zips, public on
the INEP website). Build the data package, then score the students and run the analyses:

```bash
.venv/bin/pip install -r enem_dados/scripts/requirements.txt
bash   enem_dados/scripts/00_baixar.sh          # download the INEP zips
python enem_dados/scripts/01_extrair_converter.py
python enem_dados/scripts/02_padronizar.py
python enem_dados/scripts/03_itens_unicos.py
python enem_dados/scripts/04_validar.py
python enem_dados/scripts/05_documentar.py

.venv/bin/python -I analise/pontuar.py          # students: 20k random + all above the 99th percentile
.venv/bin/python -I analise/h1.py
.venv/bin/python -I analise/h2.py               # ≈ 20 min
.venv/bin/python -I analise/figuras.py
```

Sensitivity analyses with the recalibrated parameters and the full command list are in
[`analise/README.md`](analise/README.md).

**3. Collecting the model answers again (GPU).** Inference uses vLLM on a single GPU
(an RTX PRO 6000 in the paper) with Hugging Face model revisions pinned in
[`coleta/modelos.toml`](coleta/modelos.toml). Llama and Gemma are gated and need an accepted license
and a Hugging Face token. See [`coleta/README.md`](coleta/README.md).

## Data sources

- **ENEM microdata, item parameters and exam booklets**: [INEP](https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/microdados/enem),
  public data. SHA-256 checksums of the zips used are in [`enem_dados/checksums.txt`](enem_dados/checksums.txt).
- **Item text, 2022–2024**: [`maritaca-ai/enem`](https://huggingface.co/datasets/maritaca-ai/enem)
  (Pires et al., 2023), including INEP's official figure descriptions.
- **Item text, 2009–2017** (not used in the paper's analyses): [`eduagarcia/enem_challenge`](https://huggingface.co/datasets/eduagarcia/enem_challenge).
- **OLMo 2 training corpus search**: [infini-gram API](https://infini-gram.io/).

The item texts of 2018–2021 and 2025 were extracted from the INEP PDFs. Their figure descriptions
were written by a vision language model and reviewed against the page images (see
[`questoes/README.md`](questoes/README.md)).

## License

The code is released under the MIT License ([`LICENSE`](LICENSE)). The ENEM microdata and exam
booklets belong to INEP, and third-party datasets follow the licenses of their original sources.

## Citation

```bibtex
@misc{evangelista2026llmsenem,
  title  = {{LLMs} on the {ENEM} Scale: Does a Language Model's Score Measure the Same Construct as a Student's?},
  author = {Evangelista, Guilherme and Xavier, Artur and Flores, Victoria},
  year   = {2026},
  note   = {Universidade Federal de Minas Gerais},
  url    = {https://github.com/guihenri04/LLMEnem}
}
```
