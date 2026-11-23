# Relatório de validação

Gerado por `scripts/04_validar.py` em 2026-11-23.

**FALHA** quer dizer que o pacote não corresponde ao que o INEP publicou. **AVISO** é uma particularidade que já vem dos dados do INEP.

Resultado: 9 checagens OK, 7 com aviso, 0 com falha.

## Checagens

| Checagem | Resultado | Detalhe |
|---|---|---|
| Todo CSV dos zips entrou em alguma tabela | OK | 43 CSVs |
| Contagem de linhas igual à do CSV original; colunas e tipos conforme o esquema; valores de cada coluna iguais aos do INEP (fora as correções registradas); indicadores só com 0 e 1; acentos corretos | OK | 59 arquivos (tabela e ano), 223.849.446 linhas |
| Chave sem repetição dentro de cada ano | AVISO | 1 ocorrência(s), listadas abaixo |
| Toda diferença em relação ao INEP está registrada no correcoes.csv, e só elas | OK | 86 alterações registradas |
| Tabela de itens tem a soma das linhas dos arquivos de itens de todos os anos | OK | 51.180 linhas |
| Nenhum item válido da aplicação regular sem parâmetros da TRI | OK | todo item regular não anulado tem a, b e c |
| Item anulado não traz parâmetros | OK | coerente em todas as linhas |
| Uma linha por questão em cada caderno | AVISO | 8 ocorrência(s), listadas abaixo |
| Todo item tem código | AVISO | 1 ocorrência(s), listadas abaixo |
| Gabarito da tabela de itens igual ao TX_GABARITO da tabela de resultados | OK | 650 cadernos conferidos |
| Classificação dos cadernos sem contradição | OK | nenhum caderno com rótulos em conflito |
| Todo caderno tem a aplicação identificada | AVISO | 3 ocorrência(s), listadas abaixo |
| Todo caderno feito por algum participante tem itens | AVISO | 1 ocorrência(s), listadas abaixo |
| itens_unicos tem uma linha por CO_ITEM | OK | 7.220 itens |
| Mesmo CO_ITEM com os mesmos atributos em todos os cadernos | AVISO | 1 ocorrência(s), listadas abaixo |
| Coluna que existe no arquivo do INEP tem algum valor | AVISO | 2 ocorrência(s), listadas abaixo |

## Avisos

- habitos_estudo 2022: 3 chaves aparecem em mais de uma linha no arquivo do INEP
- 2013 prova 187: 45 questões com mais de um item (o INEP juntou dois cadernos no mesmo código)
- 2013 prova 188: 45 questões com mais de um item (o INEP juntou dois cadernos no mesmo código)
- 2013 prova 189: 50 questões com mais de um item (o INEP juntou dois cadernos no mesmo código)
- 2013 prova 190: 45 questões com mais de um item (o INEP juntou dois cadernos no mesmo código)
- 2020 prova 691: 40 questões com mais de um item (o INEP juntou dois cadernos no mesmo código)
- 2020 prova 692: 40 questões com mais de um item (o INEP juntou dois cadernos no mesmo código)
- 2020 prova 693: 40 questões com mais de um item (o INEP juntou dois cadernos no mesmo código)
- 2020 prova 694: 40 questões com mais de um item (o INEP juntou dois cadernos no mesmo código)
- 2009: 4 linhas sem CO_ITEM (ficam fora de itens_unicos)
- 2011: 4 cadernos sem TP_APLICACAO (0 participantes)
- 2012: 2 cadernos sem TP_APLICACAO (0 participantes)
- 2014: 12 cadernos sem TP_APLICACAO (0 participantes)
- 2009: 4 cadernos sem itens, feitos por 468 participantes (soma das quatro áreas)
- 9 códigos aparecem com atributos diferentes em anos diferentes; para identificar uma questão, use o ano junto com o código (ver itens_unicos/itens_divergentes.csv): 28698, 59566, 59611, 60204, 60227, 60235, 75845, 76318, 76955
- itens.TX_MOTIVO_ABAN: vazia no arquivo do INEP em 2012, 2015
- participantes.Q043: vazia no arquivo do INEP em 2010

## Linhas por tabela e ano

As duas contagens precisam ser iguais: a do CSV dentro do zip do INEP e a do Parquet do pacote.

| Tabela | Ano | Linhas no CSV do INEP | Linhas no pacote |
|---|---|---:|---:|
| habitos_estudo | 2022 | 2.467.086 | 2.467.086 |
| itens | 2009 | 1.440 | 1.440 |
| itens | 2010 | 1.480 | 1.480 |
| itens | 2011 | 925 | 925 |
| itens | 2012 | 1.015 | 1.015 |
| itens | 2013 | 1.295 | 1.295 |
| itens | 2014 | 1.665 | 1.665 |
| itens | 2015 | 2.775 | 2.775 |
| itens | 2016 | 2.590 | 2.590 |
| itens | 2017 | 1.850 | 1.850 |
| itens | 2018 | 1.850 | 1.850 |
| itens | 2019 | 1.945 | 1.945 |
| itens | 2020 | 4.415 | 4.415 |
| itens | 2021 | 5.365 | 5.365 |
| itens | 2022 | 5.365 | 5.365 |
| itens | 2023 | 5.550 | 5.550 |
| itens | 2024 | 5.550 | 5.550 |
| itens | 2025 | 6.105 | 6.105 |
| participantes | 2009 | 4.148.720 | 4.148.720 |
| participantes | 2010 | 4.611.614 | 4.611.614 |
| participantes | 2011 | 5.366.931 | 5.366.931 |
| participantes | 2012 | 5.791.065 | 5.791.065 |
| participantes | 2013 | 7.173.563 | 7.173.563 |
| participantes | 2014 | 8.722.248 | 8.722.248 |
| participantes | 2015 | 7.746.427 | 7.746.427 |
| participantes | 2016 | 8.627.179 | 8.627.179 |
| participantes | 2017 | 6.731.278 | 6.731.278 |
| participantes | 2018 | 5.513.733 | 5.513.733 |
| participantes | 2019 | 5.095.171 | 5.095.171 |
| participantes | 2020 | 5.783.109 | 5.783.109 |
| participantes | 2021 | 3.389.832 | 3.389.832 |
| participantes | 2022 | 3.476.105 | 3.476.105 |
| participantes | 2023 | 3.933.955 | 3.933.955 |
| participantes | 2024 | 4.332.944 | 4.332.944 |
| participantes | 2025 | 4.810.772 | 4.810.772 |
| redacao_avaliadores | 2019 | 5.095.171 | 5.095.171 |
| redacao_avaliadores | 2020 | 5.783.109 | 5.783.109 |
| redacao_avaliadores | 2021 | 3.389.832 | 3.389.832 |
| redacao_avaliadores | 2022 | 3.476.105 | 3.476.105 |
| redacao_avaliadores | 2023 | 3.933.955 | 3.933.955 |
| redacao_avaliadores | 2024 | 4.332.944 | 4.332.944 |
| redacao_avaliadores | 2025 | 4.810.772 | 4.810.772 |
| resultados | 2009 | 4.148.720 | 4.148.720 |
| resultados | 2010 | 4.611.614 | 4.611.614 |
| resultados | 2011 | 5.366.931 | 5.366.931 |
| resultados | 2012 | 5.791.065 | 5.791.065 |
| resultados | 2013 | 7.173.563 | 7.173.563 |
| resultados | 2014 | 8.722.248 | 8.722.248 |
| resultados | 2015 | 7.746.427 | 7.746.427 |
| resultados | 2016 | 8.627.179 | 8.627.179 |
| resultados | 2017 | 6.731.278 | 6.731.278 |
| resultados | 2018 | 5.513.733 | 5.513.733 |
| resultados | 2019 | 5.095.171 | 5.095.171 |
| resultados | 2020 | 5.783.109 | 5.783.109 |
| resultados | 2021 | 3.389.832 | 3.389.832 |
| resultados | 2022 | 3.476.105 | 3.476.105 |
| resultados | 2023 | 3.933.955 | 3.933.955 |
| resultados | 2024 | 4.332.944 | 4.332.944 |
| resultados | 2025 | 4.810.772 | 4.810.772 |

## Acentos

- Valores de texto com acento no pacote: 56.965.948.
- Valores que vieram do INEP com acento quebrado e foram consertados: 3.
- Valores com acento quebrado que restaram: 0.

## Colunas que não existem em todos os anos

Esperado: o INEP não publicou a coluna nesses anos, então ela aparece vazia (NULL).

| Tabela | Anos sem a coluna | Colunas |
|---|---|---|
| itens | 2009 | TP_LINGUA |
| itens | 2009-2012 | IN_ITEM_ADAPTADO |
| itens | 2009-2019, 2021-2025 | TP_VERSAO_DIGITAL |
| participantes | 2009 | TP_ESTADO_CIVIL, TP_COR_RACA |
| participantes | 2009-2010 | TP_ANO_CONCLUIU |
| participantes | 2009-2010, 2017-2025 | NO_ENTIDADE_CERTIFICACAO, CO_UF_ENTIDADE_CERTIFICACAO, SG_UF_ENTIDADE_CERTIFICACAO |
| participantes | 2009-2010, 2024-2025 | TP_ESCOLA |
| participantes | 2009-2012 | TP_NACIONALIDADE |
| participantes | 2009-2014 | IN_TREINEIRO |
| participantes | 2010, 2012, 2015-2025 | 13 perguntas do questionário (Q063 a Q075) |
| participantes | 2010, 2015-2025 | 5 perguntas do questionário (Q058 a Q062) |
| participantes | 2010-2012, 2015-2025 | pergunta Q076 do questionário |
| participantes | 2010-2025 | IN_QSE, 217 perguntas do questionário (Q077 a Q293) |
| participantes | 2015-2025 | 7 perguntas do questionário (Q051 a Q057) |
| participantes | 2017-2025 | IN_CERTIFICADO, 23 perguntas do questionário (Q028 a Q050) |
| participantes | 2019-2025 | 2 perguntas do questionário (Q026 a Q027) |
| participantes | 2024-2025 | 2 perguntas do questionário (Q024 a Q025) |
| redacao_avaliadores | 2019-2024 | NU_SEQUENCIAL |
| redacao_avaliadores | 2025 | NU_INSCRICAO |
| resultados | 2009 | TP_LINGUA |
| resultados | 2009-2023 | NU_SEQUENCIAL, CO_ESCOLA |
| resultados | 2024-2025 | NU_INSCRICAO |
