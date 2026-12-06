# LLMs na escala do ENEM

**A nota de um modelo de linguagem mede o mesmo construto que a nota de um estudante?**

Guilherme Evangelista · Artur Xavier · Victoria Flores
Departamento de Ciência da Computação, Universidade Federal de Minas Gerais (UFMG)

📄 Artigo: [`paper/LLMs_on_the_ENEM_Scale.pdf`](paper/LLMs_on_the_ENEM_Scale.pdf) (em inglês)

---

Modelos de linguagem (LLMs) já tiram notas altas no ENEM. Mas a nota do ENEM é calculada pela
Teoria de Resposta ao Item (TRI), e uma nota da TRI só significa a mesma coisa para dois
respondentes quando os dois respondem *do jeito que o modelo prevê*, acertando e errando mais ou
menos as mesmas questões. Este repositório dá a nota de cinco LLMs abertos **exatamente como o INEP
dá a nota de um estudante** (modelo de 3 parâmetros, parâmetros oficiais dos itens, proficiência por
EAP na escala do ENEM). Depois compara cada modelo com estudantes reais de mesma proficiência θ,
tirados dos microdados oficiais (cerca de 95 milhões de participantes, 2009–2025).

Testamos três hipóteses nas 1.480 questões de múltipla escolha das edições de 2018 a 2025:

| | Hipótese | Resultado |
|---|---|---|
| **H1** | O padrão de respostas de um LLM é mais atípico que o de estudantes de mesmo θ (ajuste da pessoa, l\*z). | **Sustentada para 4 dos 5 modelos**, também sem as questões que dependem de figura. |
| **H2** | Os LLMs têm funcionamento diferencial e vão relativamente pior nas questões que dependem de figura. | **Sustentada.** Efeito de figura negativo nos 5 modelos (significativo em 4); ele quase dobra quando a figura é dada como imagem. |
| **H3** | As notas estão infladas por contaminação (provas nos dados de treino). | **Só em parte.** O único sinal vem do Llama 2 13B e some quando ele é retirado. |

## Resultados principais

| Modelo | Corte de treino | Seeds | Acerto | Percentil do l\*z (IC 95%)¹ | Efeito de figura² |
|---|---|---:|---:|---|---:|
| Llama 2 13B | set/2022 | 15 | 46% | 0,19 [0,14; 0,24] | −3,2 p.p. |
| Llama 3 8B | mar/2023 | 15 | 62% | 0,24 [0,17; 0,31] | −8,9 p.p. |
| OLMo 2 32B | dez/2023 | 3 | 71% | 0,25 [0,18; 0,32] | −12,7 p.p. |
| Gemma 3 27B | ago/2024 | 15 | 86% | 0,29 [0,23; 0,36] | −8,9 p.p. |
| Gemma 4 31B | jan/2025 | 15 | 97% | 0,47 [0,37; 0,56] | −3,3 p.p. |

¹ Percentil médio do l\*z do modelo entre estudantes de mesmo θ (|Δθ| < 0,15). O valor 0,5
corresponde a um estudante típico; abaixo dele, o padrão é mais atípico.
² Diferença de acerto em relação aos estudantes de mesmo θ, nas questões que dependem de figura
menos nas questões só de texto.

Com a figura dada como imagem em vez de descrição em texto (análise exploratória, só Gemma 3 e
Gemma 4), o efeito de figura vai de −8,9 para −18,3 p.p. e de −3,3 para −7,6 p.p., e o Gemma 4
passa a se distinguir dos estudantes em H1. As tabelas completas, as figuras e a discussão estão no
artigo.

## Estrutura do repositório

As pastas de primeiro nível formam um pipeline, dos dados brutos do INEP até as análises:

```
LLMEnem/
├── paper/          o artigo (PDF)
├── enem_dados/     microdados do ENEM 2009–2025 em Parquet: itens, parâmetros da TRI, gabaritos, cadernos
├── questoes/       banco de questões: texto, alternativas e descrição das figuras, ligados ao código do item no INEP
├── tri/            motor de TRI: 3PL, EAP/MAP, escala do ENEM, l*z com a correção de Snijders
├── coleta/         coleta das respostas dos LLMs com vLLM (GPU) e testes de contaminação
└── analise/        pontuação de modelos e estudantes, análises de H1–H3, figuras e relatório
```

| Pasta | O que tem | Documentação |
|---|---|---|
| [`enem_dados/`](enem_dados/) | Conversão reproduzível dos zips de microdados do INEP para Parquet, com o mesmo esquema em todos os anos. Só as tabelas de itens estão no git; as de participantes (≈ 8 GB) são refeitas pelos scripts. | [README](enem_dados/README.md) |
| [`questoes/`](questoes/) | As 1.480 questões de 2018–2025 (431 dependem de figura), extraídas dos PDFs do INEP e conferidas contra a imagem das páginas, ou tiradas de datasets públicos. | [README](questoes/README.md) |
| [`tri/`](tri/) | Motor 3PL que reproduz a nota oficial do ENEM (30 das 32 áreas-edição, erro médio ≤ 0,05 ponto), simulação do l\*z e recalibração das 2 áreas-edição cujos parâmetros publicados não reproduzem a nota. | [README](tri/README.md) |
| [`coleta/`](coleta/) | Prompts, lista de modelos com a revisão do Hugging Face fixada, respostas brutas de cada modelo × modo × seed, teste de memorização e busca no corpus de treino do OLMo. | [README](coleta/README.md) |
| [`analise/`](analise/) | θ e l\*z de modelos e estudantes, scripts de H1–H3, tabelas de resultados (`saida/*.csv`), pré-registro e registro de decisões. | [README](analise/README.md) |

### Processo de pesquisa

As hipóteses da rodada principal foram **pré-registradas** antes de qualquer dado ser coletado
([`analise/PREREGISTRO.md`](analise/PREREGISTRO.md)). Cada decisão tomada durante a coleta e a
análise está registrada, com horário e motivo, em [`analise/DECISOES.md`](analise/DECISOES.md).
As análises acrescentadas depois (a condição com imagem e o Llama 2 com 15 seeds) são reportadas
como exploratórias. Uma descrição mais longa dos resultados está em
[`analise/RESULTADOS.md`](analise/RESULTADOS.md).

## De onde sai cada resultado do artigo

| Artigo | Script | Saída |
|---|---|---|
| §3.1 Validação do motor de TRI | `tri/escala.py` | `tri/validacao_escala.csv` |
| §3.1 Parâmetros recalibrados (Natureza 2018, Matemática 2019) | `tri/recalibrar.py` | `tri/parametros_recalibrados.csv`, `tri/validacao_recalibracao.json` |
| Tabela 1 (notas e acerto) | `analise/pontuar.py`, `analise/relatorio.py` | `analise/saida/llms.parquet`, `analise/saida/relatorio.html` |
| Tabela 2 e Figura 1a (H1) | `analise/h1.py` | `analise/saida/h1_resumo.csv`, `h1_casos.csv` |
| Tabela 3 e Figura 1b (H2) | `analise/h2.py` | `analise/saida/h2_resumo.csv`, `h2_grupos.csv`, `h2_questoes.csv` |
| Tabela 4 e Figura 2 (condição com imagem) | `analise/h1.py`, `analise/h2.py` | linhas com `modo = raciocinio_imagem` em `h1_resumo.csv` e `h2_resumo.csv` |
| Tabela 5 e Figura 3 (H3) | `analise/h3.py` | `analise/saida/h3_resumo.csv`, `h3_por_edicao.csv`, `h3_embaralhamento.csv`, `h3_memorizacao.csv` |

Nos arquivos de saída, `raciocinio` é a condição principal (raciocínio breve e depois
"Resposta: X"), `raciocinio_embaralhado` usa as alternativas embaralhadas, `direto` pede só a letra
e `raciocinio_imagem` mostra as questões que dependem de figura como imagem.

## Como reproduzir

Precisa de Python 3.11 ou mais novo. O ambiente da análise:

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Os scripts são rodados da raiz do repositório, como `.venv/bin/python -I <script>`. A reprodução
tem três níveis, do mais barato ao mais caro.

**1. A partir das saídas versionadas (minutos, sem GPU, sem microdados).** As respostas brutas de
todos os modelos estão em `coleta/saida/`, então as notas dos modelos, os testes de contaminação
(H3) e a página-resumo podem ser recalculados direto:

```bash
.venv/bin/python -I analise/pontuar.py --so llms   # θ, nota e l*z de cada modelo × seed
.venv/bin/python -I analise/h3.py                  # H3a–H3d
.venv/bin/python -I analise/relatorio.py           # analise/saida/relatorio.html
```

**2. Referência humana, H1 e H2 (precisa dos microdados do INEP).** H1 e H2 comparam os modelos com
estudantes, por isso precisam das respostas item a item que estão nos microdados (≈ 15 GB de zips,
públicos no site do INEP). Monte o pacote de dados, pontue os estudantes e rode as análises:

```bash
.venv/bin/pip install -r enem_dados/scripts/requirements.txt
bash   enem_dados/scripts/00_baixar.sh          # baixa os zips do INEP
python enem_dados/scripts/01_extrair_converter.py
python enem_dados/scripts/02_padronizar.py
python enem_dados/scripts/03_itens_unicos.py
python enem_dados/scripts/04_validar.py
python enem_dados/scripts/05_documentar.py

.venv/bin/python -I analise/pontuar.py          # estudantes: 20 mil aleatórios + todos acima do percentil 99
.venv/bin/python -I analise/h1.py
.venv/bin/python -I analise/h2.py               # ~20 min
.venv/bin/python -I analise/figuras.py
```

As análises de sensibilidade com os parâmetros recalibrados e a lista completa de comandos estão
em [`analise/README.md`](analise/README.md).

**3. Coletar de novo as respostas dos modelos (GPU).** A inferência usa o vLLM numa única GPU (uma
RTX PRO 6000 no artigo), com as revisões dos modelos no Hugging Face fixadas em
[`coleta/modelos.toml`](coleta/modelos.toml). Llama e Gemma são de acesso restrito e precisam de
licença aceita e de um token do Hugging Face. Ver [`coleta/README.md`](coleta/README.md).

## Fontes de dados

- **Microdados do ENEM, parâmetros dos itens e cadernos de prova**:
  [INEP](https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/microdados/enem), dados
  públicos. O SHA-256 dos zips usados está em [`enem_dados/checksums.txt`](enem_dados/checksums.txt).
- **Texto das questões de 2022–2024**: [`maritaca-ai/enem`](https://huggingface.co/datasets/maritaca-ai/enem)
  (Pires et al., 2023), com as descrições oficiais de figura do INEP.
- **Texto das questões de 2009–2017** (não usado nas análises do artigo):
  [`eduagarcia/enem_challenge`](https://huggingface.co/datasets/eduagarcia/enem_challenge).
- **Busca no corpus de treino do OLMo 2**: [API do infini-gram](https://infini-gram.io/).

O texto das questões de 2018–2021 e 2025 foi extraído dos PDFs do INEP. As descrições de figura
dessas edições foram escritas por um modelo de linguagem com visão e conferidas contra a imagem
das páginas (ver [`questoes/README.md`](questoes/README.md)).

## Licença

O código está sob a licença MIT ([`LICENSE`](LICENSE)). Os microdados e as provas são do INEP, e os
datasets de terceiros seguem as licenças das fontes originais.

## Como citar

```bibtex
@misc{evangelista2026llmsenem,
  title  = {{LLMs} on the {ENEM} Scale: Does a Language Model's Score Measure the Same Construct as a Student's?},
  author = {Evangelista, Guilherme and Xavier, Artur and Flores, Victoria},
  year   = {2026},
  note   = {Universidade Federal de Minas Gerais},
  url    = {https://github.com/guihenri04/LLMEnem}
}
```
