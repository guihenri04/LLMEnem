# analise

`pontuar.py` dá θ (EAP), nota na escala do ENEM, θ por MAP e lz* a cada
respondente, com o motor de `tri/` e os itens do caderno azul regular:

- `saida/llms.parquet`: 3 modelos × 3 seeds × 8 edições × 4 áreas; em
  Linguagens, uma linha com inglês (`TP_LINGUA` 0, a principal) e outra com
  espanhol (1). Resposta sem letra válida conta como erro.
- `saida/estudantes.parquet` (fora do git, 90 MB): por área-edição, 20 mil
  estudantes aleatórios do caderno azul (`ESTRATO = aleatorio`) e todos os
  estudantes acima do percentil 99, dos quatro cadernos de cor
  (`ESTRATO = alto`), para haver humanos com o θ dos modelos mais fortes.

`IN_SUSPEITA = 1` marca Natureza 2018 e Matemática 2019, cujos parâmetros
publicados não reproduzem a nota oficial (ver `tri/README.md`). Nelas, 27% dos
estudantes de Matemática 2019 ficam abaixo do corte do lz*, contra 5% a 9% nas
demais áreas-edição, o que reforça que os parâmetros estão errados.

Para refazer: `.venv/bin/python -I analise/pontuar.py` (cerca de 10 minutos).
