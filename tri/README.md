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
