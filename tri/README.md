# tri: motor de TRI do projeto

Modelo de 3 parâmetros com os a, b, c publicados pelo INEP (`enem_dados/itens`),
para dar a qualquer respondente — estudante ou LLM — o θ e a nota na escala do
ENEM, e medir o ajuste da pessoa.

| Arquivo | O que faz |
|---|---|
| `tri.py` | itens de um caderno, correção das respostas, θ por EAP e por MAP, lz e lz* |
| `escala.py` | constantes da escala por área e validação contra a nota oficial (`validacao_escala.csv`) |
| `simulacao.py` | distribuição nula do lz* por simulação (`simulacao_lz.csv`) |

## Escala

A nota do INEP é `escala·θ + centro`, com θ por EAP (prior N(0,1), métrica
logística sem o fator 1,7). As constantes não são 100 e 500:

| Área | Escala | Centro |
|---|---|---|
| Ciências da Natureza (CN) | 113,09 | 501,15 |
| Ciências Humanas (CH) | 112,30 | 501,49 |
| Linguagens (LC) | 108,08 | 499,98 |
| Matemática (MT) | 129,63 | 500,03 |

Validação (`python -I tri/escala.py`, 5 mil participantes do maior caderno de
cada área e edição, 2018–2025): em 30 das 32 áreas-edição a nota recalculada
bate com a oficial com r = 1,00000 e erro médio de 0,02 a 0,05 ponto.

**Duas exceções**, em todos os cadernos de cor:

| Edição | Área | r | Erro médio |
|---|---|---|---|
| 2018 | Natureza | 0,982 | 11 pontos |
| 2019 | Matemática | 0,949 | 30 pontos |

Os parâmetros brutos do INEP são iguais aos do pacote, e o gabarito confere.
Não é item anulado nem fator de escala. Usando a nota oficial como θ, vários
itens se ajustam melhor aos parâmetros de outro item, num padrão de
deslocamento (em Matemática de 2019, a posição 162 se ajusta aos parâmetros da
161, a 145 aos da 144 etc.); reatribuir os parâmetros melhora a reprodução, mas
não a torna exata. A conclusão prudente: **os parâmetros publicados dessas duas
áreas-edição não são os que o INEP usou para dar a nota**. As análises devem
ser feitas com e sem elas (`escala.SUSPEITAS`).

## Ajuste da pessoa (lz*)

`lz_estrela` usa θ por MAP e a correção de Snijders (2001) para θ estimado. Na
simulação com os quatro cadernos azuis de 2023 (4 mil respondentes que seguem o
modelo, por nível de θ), a proporção abaixo de −1,645 fica entre 4% e 6% para
θ de −2 a 2. Em θ = 3 a estatística fica conservadora (1,5% a 4%): um modelo
de linguagem com nota muito alta tende a ser sinalizado menos, não mais.

O lz simples com θ por EAP fica mal calibrado (de 0% a 6%, conforme θ) e não
deve ser usado para H1.

## Parâmetros recalibrados (2018 CN e 2019 MT)

`recalibrar.py` reconstrói os a, b, c das duas áreas-edição em que os parâmetros
publicados não reproduzem a nota oficial. Para cada item (CO_ITEM, comum aos
quatro cadernos regulares de cor), escolhe a, b, c que minimizam
Σ(θ_EAP − θ_INEP)², com θ_INEP = (nota − centro)/escala, em 20 mil estudantes.
O alvo é o próprio EAP do INEP, então o encolhimento já está no critério
(a = exp(α), c = 0,5·sigmoid(γ); gradiente analítico; L-BFGS-B). Parte dos
parâmetros publicados e da melhor permutação deles. Numa etapa híbrida, os
itens cuja curva coincide com a de um conjunto publicado passam a usar
exatamente os valores publicados, e só os demais são reestimados. Saídas:
`parametros_recalibrados.csv` e `validacao_recalibracao.json`
(`python -I tri/recalibrar.py`, cerca de 25 min). Uso nas análises:
`tri.USAR_RECALIBRADOS = True` ou `analise/pontuar.py --recalibrado`.

Reprodução da nota em 12 mil estudantes de teste, separados do treino:

| Área-edição | Parâmetros | r | Erro médio | p99 | Máx. |
|---|---|---|---|---|---|
| 2019 MT | publicados | 0,9494 | 29,88 | 102,7 | 167,9 |
| 2019 MT | recalibrados (híbrido) | 1,0000 | 0,028 | 0,090 | 3,18 |
| 2018 CN | publicados | 0,9815 | 11,55 | 37,5 | 58,3 |
| 2018 CN | recalibrados (ajuste livre) | 1,0000 | 0,025 | 0,051 | 0,27 |

Conferência independente, com outra amostra de 5 mil estudantes por caderno:
erro médio de 0,025 a 0,029 ponto em dois cadernos de cada área-edição.

**O que mudou.** Em 2019 MT, 41 dos 44 itens têm a curva exata de um conjunto
publicado, mas 28 deles receberam o conjunto de outro item: os parâmetros
publicados estão atribuídos a itens errados. Os 3 itens restantes têm curva
quase plana em θ de −2 a 2. Em 2018 CN, 41 dos 45 itens têm a curva publicada;
4 itens (111414, 111564, 111612, 111637) não coincidem com nenhum conjunto
publicado, e dois deles são mal determinados (a ≈ 5–6, b ≈ 4).

**Checagem do método** em 2019 CN, cujos parâmetros reproduzem a nota: com 10
itens permutados, o método recupera os 44 conjuntos exatos; com permutação e
ruído, ou sem partir dos publicados, reproduz a nota mas com curvas diferentes
das verdadeiras (θ muda em média 0,13 a 0,18). Reproduzir a nota não garante as
curvas verdadeiras, e o lz* depende do formato delas.

**Uso.** As análises principais continuam sem as duas áreas-edição; com os
parâmetros recalibrados, elas entram só como sensibilidade (mais segura em
2019 MT, onde quase tudo são valores do INEP reatribuídos, do que em 2018 CN).
