# Resultados: LLMs na régua do ENEM (rodada 2)

Cinco modelos abertos responderam as 1.480 questões do ENEM de 2018 a 2025
(texto, com figuras descritas), com temperatura 0,7; o Gemma 3 e o Gemma 4
também com as figuras em imagem:

| Modelo | Corte de treino | Seeds (modo principal) | Acerto | Nota média CH / CN / LC / MT |
|---|---|---|---|---|
| Llama 2 13B | set/2022 | 15 | 45% | 613 / 512 / 561 / 479 |
| Llama 3 8B | mar/2023 | 15 | 62% | 687 / 623 / 631 / 568 |
| OLMo 2 32B | dez/2023 | 3 | 71% | 746 / 671 / 645 / 688 |
| Gemma 3 27B | ago/2024 | 15 | 86% | 783 / 749 / 681 / 824 |
| Gemma 4 31B | jan/2025 | 15 | 97% | 831 / 845 / 769 / 964 |

Além do modo principal (raciocínio breve e "Resposta: X"), cada modelo rodou
3 seeds com as alternativas embaralhadas (15 no Llama 2) e 3 no modo "só a
letra"; os modelos
base fizeram o teste de memorização. As hipóteses foram pré-registradas antes
da coleta (`PREREGISTRO.md`); as decisões tomadas durante a execução estão em
`DECISOES.md`. Salvo indicação, os números excluem Natureza 2018 e Matemática
2019 (parâmetros publicados não reproduzem a nota; ver `tri/README.md`) e usam
inglês em Linguagens. A referência humana são estudantes da mesma área-edição
com θ a menos de 0,15 do modelo.

## Resumo

| Hipótese | Resultado |
|---|---|
| **H1** ajuste da pessoa | **Sustentada** para 4 dos 5 modelos: o padrão de acertos é mais atípico que o de estudantes de mesma nota, também sem as questões de figura. O Gemma 4 não se distingue dos estudantes lendo descrições, mas passa a se distinguir vendo a figura em imagem (exploratória). |
| **H2** DIF | **Sustentada.** Os cinco modelos vão relativamente pior nas questões que dependem de figura (significativo em 4). Llama 2 13B, Llama 3 8B e Gemma 3 27B têm mais de 15% das questões com DIF forte (41%, 36% e 24%). |
| **H3** contaminação | **Pelo critério do pré-registro, sustentada, mas só por causa do Llama 2 13B.** Nos três modelos principais não há sinal; sem o Llama 2, o efeito some. |

## H1 — ajuste da pessoa

Posição percentil do lz* do modelo entre estudantes de mesmo θ (0,5 = igual a
um estudante típico; abaixo de 0,5 = padrão mais atípico). IC 95% por bootstrap
de área-edição (`h1.py`, figuras `saida/fig_h1_lz.png` e
`saida/fig_h1_percentil.png`):

| Modelo | Casos | Percentil (H1a) | Sem figura (H1b) | lz* < −1,645 | Esperado |
|---|---|---|---|---|---|
| Llama 2 13B | 450 | **0,19** (0,15–0,25) | **0,22** (0,17–0,28) | 37% | 6% |
| Llama 3 8B | 450 | **0,24** (0,18–0,31) | **0,30** (0,22–0,38) | 37% | 7% |
| OLMo 2 32B | 90 | **0,25** (0,18–0,32) | **0,37** (0,30–0,45) | 33% | 8% |
| Gemma 3 27B | 450 | **0,29** (0,23–0,36) | **0,37** (0,29–0,46) | 22% | 9% |
| Gemma 4 31B | 450 | 0,47 (0,37–0,56) | 0,59 (0,48–0,70) | 5% | 4% |

- **H1b:** tirar as questões que dependem de figura aproxima os modelos dos
  estudantes, mas o desajuste continua em quatro deles. A figura explica parte
  do efeito, não todo.
- **H1c** (as 4 áreas da edição somadas, `h1_combinado.csv`): lz* abaixo do
  corte em 62% (Llama 3), 68% (Gemma 3), 71% (OLMo) e 80% (Llama 2) das
  edições, contra 5% a 15% dos estudantes de nota média semelhante. O Gemma 4
  fica acima de todos os estudantes das 4 áreas, sem comparação humana possível.
- **Sensibilidade:** com Natureza 2018 e Matemática 2019 recalibradas, os
  percentis mudam no máximo 0,02. Com as alternativas embaralhadas o quadro é
  o mesmo. No modo "só a letra", os quatro modelos desajustados continuam
  desajustados, e o Gemma 4 também passa a destoar (percentil 0,34, IC 0,24–0,45;
  26% dos casos abaixo do corte): sem raciocinar, ele responde de forma menos
  parecida com um estudante (`h1_resumo.csv`).
- **Ressalva:** o Gemma 4 fica acima de quase todos os estudantes em cerca de
  30% dos casos; ali o lz* é conservador e a comparação é com a simulação do
  3PL, não com humanos.

## H2 — funcionamento diferencial

Δ = proporção de acerto do modelo − proporção de acerto dos estudantes de mesmo
θ, por questão (`h2.py`, figura `saida/fig_h2_figura.png`).

**H2a (figura).** Regressão logística com offset logit(p_humano):

| Modelo | Log-odds de "depende de figura" | p (unilateral) | Δ figura − Δ sem figura |
|---|---|---|---|
| Llama 3 8B | −0,53 | < 0,001 | −8,9 p.p. |
| Gemma 3 27B | −0,85 | < 0,001 | −8,9 p.p. |
| Gemma 4 31B | −1,09 | < 0,001 | −3,3 p.p. |
| OLMo 2 32B | −0,82 | < 0,001 | −12,7 p.p. |
| Llama 2 13B | −0,17 | 0,06 | −3,2 p.p. |

**H2b (DIF forte por questão).** Com 15 seeds, a probabilidade de acerto do
modelo em cada questão é estimada; questão com DIF C = |Δ| ≥ 0,10 e
significativo com FDR de 5%:

| Modelo | DIF C | Modelo acerta menos | Modelo acerta mais |
|---|---|---|---|
| Llama 3 8B | **36%** | 16% | 20% |
| Gemma 3 27B | **24%** | 13% | 11% |
| Gemma 4 31B | 6% | 4% | 2% |
| Llama 2 13B | **41%** | 17% | 24% |

Com 3 seeds, o OLMo 2 (1%) não tem poder para esse teste.

**H2c (qualidade da descrição).** O efeito de figura é parecido nas edições com
descrição oficial do INEP (2022–2024) e nas com descrição escrita por modelo
(interação não significativa em nenhum modelo; p de 0,17 a 0,81). O efeito não
parece vir da qualidade da descrição.

**Grupos secundários** (Holm): nos dois modelos menores, Δ é maior em questões
de texto curto (Llama 3 +7,7 p.p.; Gemma 3 +5,7 p.p.) e menor nas longas;
fórmula e tabela não fazem diferença.

## H3 — contaminação

Quatro testes, todos com "prova anterior ao corte de treino" e efeito fixo de
questão (o efeito vem de a mesma questão ser anterior ao corte para um modelo e
posterior para outro) (`h3.py`, figura `saida/fig_h3.png`):

| Teste | 5 modelos | 3 modelos principais | Sem o Llama 2 |
|---|---|---|---|
| H3a resíduo do 3PL | **+2,5 p.p.** (−0,1 a 5,1), p = 0,03 | −1,9 p.p. (−5,1 a 1,2) | −0,7 p.p. (−3,7 a 2,3) |
| H3b queda ao embaralhar | **+2,7 p.p.** (0,2 a 5,2), p = 0,02 | +1,6 p.p. (−1,6 a 4,8) | +1,6 p.p. (−1,5 a 4,7) |
| H3c memorização (ROUGE-L) | −0,005 (−0,013 a 0,003) | — | — |
| H3d OLMo: questão nos dados de treino | +2,4 p.p. (−20 a 24), 10 questões | — | — |

**Leitura.**
- Pelo critério pré-registrado (ao menos dois de H3a–H3d positivos com
  p < 0,05), H3 é sustentada. Mas H3a e H3b dependem inteiramente do Llama 2
  13B, o modelo de corte mais antigo (provas de 2018–2021 antes do corte): tirar
  o Llama 2 anula os dois; tirar outro modelo mantém ao menos um deles
  (sem o OLMo, H3a cai para +1,3 p.p., p = 0,18; sem o Gemma 4, H3b fica com
  p = 0,06).
- No Llama 2 (15 seeds), as questões anteriores ao corte têm resíduo de
  +4,6 p.p. contra +1,3 p.p. nas posteriores, e a queda ao embaralhar é de
  3,2 contra 0,8 p.p. Com 15 seeds o efeito encolheu um pouco em relação à
  rodada com 3 (5,1 contra 1,5; 3,9 contra 0,5), mas continua. É um sinal
  compatível com contaminação, mas vem de um modelo só, e o IC 95% de H3a
  já encosta no zero.
- Nos três modelos principais não há sinal em nenhum teste. O intervalo de
  H3a exclui uma vantagem acima de cerca de 1 ponto percentual por questão.
- O teste de memorização não acha diferença: os modelos base reproduzem em
  média uma palavra do texto original, antes e depois do corte.
- A busca nos dados de treino do OLMo achou só 10 das 1.480 questões (7 de
  inglês): o corpus é quase todo em inglês e a busca é por texto exato. H3d não
  tem poder.

## Com a figura em imagem (exploratória)

Fora do pré-registro, a pedido do Guilherme: o Gemma 3 e o Gemma 4 aceitam
imagem, então as 431 questões com figura foram rodadas de novo com o recorte da
questão no caderno azul (texto sem as descrições), nas mesmas 15 seeds. As
questões sem figura reaproveitam as respostas do modo texto
(`coleta/combinar_imagem.py`). Se o efeito de figura fosse só de modalidade (o
modelo não via a figura), ele deveria sumir com a imagem.

| Modelo | Condição | Acerto nas questões com figura | Efeito da figura (H2a) | Percentil do lz* (H1) | Nota CH / CN / LC / MT |
|---|---|---|---|---|---|
| Gemma 3 27B | descrição | 78% | −8,9 p.p. | 0,29 (0,23–0,36) | 783 / 749 / 681 / 824 |
| Gemma 3 27B | imagem | 67% | **−18,3 p.p.** | **0,21** (0,15–0,29) | 774 / 715 / 681 / 786 |
| Gemma 4 31B | descrição | 95% | −3,3 p.p. | 0,47 (0,37–0,56) | 831 / 845 / 769 / 964 |
| Gemma 4 31B | imagem | 91% | **−7,6 p.p.** | **0,34** (0,25–0,44) | 831 / 827 / 773 / 927 |

- Com a imagem, o efeito de figura dobra nos dois modelos (p < 0,001) e o
  padrão de acertos fica mais atípico. O Gemma 4, que lendo descrições não se
  distinguia dos estudantes em H1, passa a se distinguir (19% dos casos abaixo
  do corte de lz*, contra 4,5% esperado).
- A descrição em texto ajudava os modelos. Ver a figura como o estudante vê não
  os aproxima dos estudantes; a diferença em questões de figura não é só falta
  de acesso à imagem.
- DIF forte: 30% das questões no Gemma 3 (24% com descrição) e 7% no Gemma 4
  (6%).
- Ressalvas: o recorte é da prova impressa (figuras altas divididas em até 4
  faixas) e o codificador de imagem dos modelos trabalha em baixa resolução;
  parte da queda pode ser leitura da imagem, não raciocínio. Ainda assim, é a
  mesma informação que o estudante recebe.

## Limites

- O OLMo tem 3 seeds; os testes por questão de H2 não valem para ele.
- Sem as questões que dependem de figura o desajuste diminui, mas mostrar a
  figura em imagem (Gemma 3 e 4) o aumenta: a diferença nas questões de figura
  não se resolve dando ao modelo a mesma modalidade do estudante.
- Descrições de figura de 2018–2021 e 2025 foram escritas por modelo; H2c não
  achou diferença em relação às oficiais.
- H3 não detecta familiaridade com o estilo do ENEM aprendida em provas
  anteriores a 2018, nem contaminação nos dados de ajuste posteriores à data de
  corte declarada.

## Para refazer

```
.venv/bin/python -I coleta/combinar_imagem.py                              # completa o modo com imagem
.venv/bin/python -I analise/pontuar.py                                    # θ e lz* (estudantes ~20 min)
.venv/bin/python -I analise/pontuar.py --so llms --recalibrado --anos 2018 2019
.venv/bin/python -I analise/pontuar.py --so estudantes --recalibrado --anos 2018 2019
.venv/bin/python -I analise/h1.py
.venv/bin/python -I analise/h2.py                                          # ~20 min
.venv/bin/python -I analise/h3.py
.venv/bin/python -I analise/figuras.py
```

A coleta (GPU) está em `coleta/` (`coletar.py`, `memorizacao.py`,
`olmo_infinigram.py`); os comandos exatos estão nos logs em `coleta/saida/logs/`.
