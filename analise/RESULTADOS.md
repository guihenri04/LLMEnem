# Resultados: LLMs na régua do ENEM

Três modelos abertos (Llama 3 8B, Gemma 3 27B, Gemma 4 31B), 3 seeds cada,
responderam as 1.480 questões do ENEM de 2018 a 2025 (texto, com figuras
descritas). θ e lz* vêm do 3PL com os parâmetros publicados pelo INEP
(`tri/`). A referência humana são estudantes da mesma área-edição com θ a menos
de 0,15 do modelo (`analise/pontuar.py`). Salvo indicação, os números excluem
Natureza 2018 e Matemática 2019, cujos parâmetros publicados não reproduzem a
nota oficial (`tri/README.md`), e usam inglês em Linguagens.

Nota média recalculada (escala do ENEM):

| Modelo | CH | CN | LC | MT |
|---|---|---|---|---|
| Llama 3 8B | 683 | 625 | 628 | 544 |
| Gemma 3 27B | 785 | 749 | 686 | 822 |
| Gemma 4 31B | 832 | 844 | 772 | 961 |

## H1 — ajuste da pessoa

Proporção de casos (modelo × seed × edição × área) com lz* < −1,645
(`h1.py`, figura `saida/fig_h1_lz.png`):

| Modelo | Casos | Sinalizados (IC 95%) | Estudantes de mesmo θ | Simulação do 3PL | p (vs. estudantes) |
|---|---|---|---|---|---|
| Llama 3 8B | 90 | **37%** (23–50%) | 7% | 5% | < 0,001 |
| Gemma 3 27B | 90 | **18%** (8–30%) | 9% | 4% | 0,005 |
| Gemma 4 31B | 90 | 6% (0–14%) | 4% | 3% | 0,09 |

O lz* médio do modelo fica abaixo do dos estudantes de mesmo θ em 1,18
(Llama; IC −1,56 a −0,78), 0,85 (Gemma 3; −1,33 a −0,46) e 0,23 (Gemma 4;
−0,59 a +0,08). O desajuste do Gemma 3 se concentra em Matemática (52% dos
casos). Incluir as áreas-edição suspeitas ou usar espanhol não muda o quadro.

**Leitura:** a hipótese (mais de 5% dos respondentes LLM com lz* abaixo do
corte) se confirma para os dois modelos menores, também na comparação com
humanos de mesma nota. O Gemma 4 não se distingue dos humanos, mas com uma
ressalva: em 28 de 90 casos ele fica acima de quase todos os estudantes (6
acima do máximo), onde o lz* é conservador e a comparação humana é rala.

## H2 — funcionamento diferencial

Diferença padronizada de acerto (STD P-DIF) entre o modelo (média das 3 seeds)
e os estudantes de mesmo θ, por questão (`h2.py`, figura
`saida/fig_h2_figura.png`).

Por grupo de questões, o padrão mais claro é a dependência de figura:

| Modelo | Não depende de figura | Depende de figura |
|---|---|---|
| Llama 3 8B | +5,6 p.p. (3,3 a 7,8) | −5,4 p.p. (−9,2 a −1,8) |
| Gemma 3 27B | +3,8 p.p. (2,0 a 5,4) | −5,5 p.p. (−9,1 a −1,7) |
| Gemma 4 31B | +2,4 p.p. (1,4 a 3,4) | −1,5 p.p. (−4,2 a +0,9) |

Os modelos acertam mais que humanos de mesma nota nas questões só de texto e
menos nas que dependem da figura, mesmo com a figura descrita. Nos dois modelos
menores há também um gradiente por tamanho do texto: acertam mais que os
humanos nas questões curtas (Llama +8,8 p.p., Gemma 3 +5,8 p.p.) e o mesmo ou
menos nas longas. Por área, fórmula ou tabela não há diferença clara.

Questões com resultado improvável para um estudante de mesmo θ (teste binomial
exato das 3 seeds, α = 0,05): 10% no Llama, 8% no Gemma 3 e 3% no Gemma 4,
contra 1% a 1,5% esperados. Esse teste supõe as 3 seeds independentes, o que
não é verdade para um modelo; ele exagera a contagem, e por isso a leitura de
H2 deve se apoiar na análise por grupo. O limiar original da hipótese (15% das
questões com DIF B ou C de Mantel–Haenszel) não é testável com 9 respondentes.

## H3 — contaminação

Resíduo de cada questão (acerto − P do 3PL, com um θ por modelo × área para
todas as edições), regredido em "prova anterior ao corte de treino", com
efeito fixo de questão e de modelo × área (`h3.py`, figura
`saida/fig_h3_residuo.png`):

| Medida | Efeito de ser anterior ao corte | IC 95% | p |
|---|---|---|---|
| Resíduo do 3PL | −2,0 p.p. | −5,8 a +1,8 | 0,30 |
| STD P-DIF contra humanos (H2) | −2,6 p.p. | −7,5 a +2,3 | 0,30 |
| Resíduo do 3PL, sem o Gemma 4 | −3,6 p.p. | −12,2 a +5,1 | 0,42 |

**Leitura:** não há sinal de contaminação. Nas provas anteriores ao corte, os
modelos não acertam mais do que o θ deles prevê; o intervalo exclui uma
vantagem maior que cerca de 2 pontos percentuais por questão. Por edição, o
resíduo oscila sem quebra na data de corte (o Llama vai melhor em 2022 e 2023,
de um lado e de outro do corte).

Limites: só três datas de corte; contaminação por provas anteriores a 2018 ou
pelo estilo do ENEM em geral não é detectada por este desenho; e a data de
corte declarada pode não cobrir dados de ajuste posteriores.

## Para refazer

```
.venv/bin/python -I analise/pontuar.py     # θ e lz* de estudantes e modelos (~10 min)
.venv/bin/python -I analise/h1.py
.venv/bin/python -I analise/h2.py          # ~15 min
.venv/bin/python -I analise/h3.py
.venv/bin/python -I analise/figuras.py
```
