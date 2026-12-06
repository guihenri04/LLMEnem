# analise

Pontua modelos e estudantes com o mesmo motor de TRI (`tri/`) e testa as três
hipóteses do trabalho. Os resultados estão descritos em `RESULTADOS.md`, as
hipóteses foram fixadas antes da coleta em `PREREGISTRO.md`, e as decisões
tomadas durante a execução estão em `DECISOES.md`.

| Arquivo | O que faz | Saídas em `saida/` |
|---|---|---|
| `comum.py` | leitura dos dados, constantes (janela de θ, corte do lz*, datas de corte de treino) | — |
| `pontuar.py` | θ por EAP, nota na escala do ENEM, θ por MAP e lz* de cada respondente (modelos e estudantes), com e sem as questões que dependem de figura | `llms.parquet`, `estudantes*.parquet` |
| `h1.py` | H1, ajuste da pessoa: percentil do lz* do modelo entre estudantes de mesmo θ | `h1_resumo.csv`, `h1_casos.csv`, `h1_por_area.csv`, `h1_combinado*.csv`, `h1_resumo_com_recalibradas.csv` |
| `h2.py` | H2, funcionamento diferencial: efeito de figura (regressão logística), DIF por questão, grupos secundários | `h2_resumo.csv`, `h2_questoes.csv`, `h2_grupos.csv` |
| `h3.py` | H3, contaminação: resíduo do 3PL e queda ao embaralhar antes e depois do corte, memorização, OLMo | `h3_resumo.csv`, `h3_por_edicao.csv`, `h3_residuos.csv`, `h3_embaralhamento.csv`, `h3_memorizacao.csv` |
| `figuras.py` | figuras de H1–H3 | `fig_h1_lz.png`, `fig_h1_percentil.png`, `fig_h2_figura.png`, `fig_h3.png` |
| `relatorio.py` | página-resumo do projeto, preenchendo `relatorio_modelo.html` com os números dos CSVs | `relatorio.html` |

## Respondentes

- **Modelos** (`saida/llms.parquet`): 5 modelos × modo × seed × 8 edições × 4
  áreas. Em Linguagens há uma linha com inglês (`TP_LINGUA = 0`, a principal) e
  outra com espanhol (`1`). Resposta sem letra válida conta como erro.
- **Estudantes** (`saida/estudantes.parquet`, fora do git, 90 MB): por
  área-edição, 20 mil estudantes aleatórios do caderno azul
  (`ESTRATO = aleatorio`) e todos os estudantes acima do percentil 99 dos quatro
  cadernos de cor (`ESTRATO = alto`), para haver humanos com o θ dos modelos mais
  fortes. Cada modelo é comparado só com estudantes de mesmo θ (|Δθ| < 0,15);
  com menos de 50 vizinhos, a referência é a distribuição simulada do 3PL.

`IN_SUSPEITA = 1` marca Natureza 2018 e Matemática 2019, cujos parâmetros
publicados não reproduzem a nota oficial (ver `tri/README.md`). As análises
principais as excluem. Com os parâmetros recalibrados elas entram só como
análise de sensibilidade.

Na coluna `MODO`, `raciocinio` é a condição principal, `raciocinio_embaralhado`
tem as alternativas embaralhadas, `direto` pede só a letra e
`raciocinio_imagem` mostra as questões com figura como imagem (ver
`coleta/README.md`).

## Como refazer

Da raiz do repositório, com o ambiente de `requirements.txt`.

**Sem os microdados.** As respostas dos modelos estão versionadas em
`coleta/saida/`; a pontuação dos modelos, H3 e a página-resumo saem direto delas
(segundos):

```bash
.venv/bin/python -I analise/pontuar.py --so llms
.venv/bin/python -I analise/h3.py
.venv/bin/python -I analise/relatorio.py
```

**Com os microdados** (montados em `enem_dados/` pelos scripts de
`enem_dados/scripts/`): a amostra de estudantes, H1, H2 e as figuras.

```bash
.venv/bin/python -I coleta/combinar_imagem.py      # completa o modo com imagem
.venv/bin/python -I analise/pontuar.py             # modelos e estudantes (~20 min)
.venv/bin/python -I analise/pontuar.py --so llms --recalibrado --anos 2018 2019
.venv/bin/python -I analise/pontuar.py --so estudantes --recalibrado --anos 2018 2019
.venv/bin/python -I analise/h1.py
.venv/bin/python -I analise/h2.py                  # ~20 min
.venv/bin/python -I analise/h3.py
.venv/bin/python -I analise/figuras.py
.venv/bin/python -I analise/relatorio.py
```

As duas linhas com `--recalibrado` gravam em `saida/recalibrado/` e alimentam a
sensibilidade de H1 (`h1_resumo_com_recalibradas.csv`).
