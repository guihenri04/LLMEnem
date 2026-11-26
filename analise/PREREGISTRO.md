# Pré-registro da rodada 2

Escrito em 26/11/2026, às 04h12 UTC (01h12 de Brasília; commit dce97da no GitHub), antes de qualquer dado
da rodada 2 ser coletado ou olhado. As análises da rodada 1 (3 seeds; PR #5)
foram exploratórias; as hipóteses abaixo foram reformuladas a partir delas e
serão testadas com os dados novos, sem mudar depois de vê-los. Mudanças
posteriores, se houver, vão para `DECISOES.md` com data e motivo.

## Dados da rodada 2

- Modelos principais (Llama 3 8B, Gemma 3 27B, Gemma 4 31B): seeds 3 a 14,
  somando 15 seeds com as da rodada 1, no mesmo modo ("raciocinio",
  temperatura 0,7). Se tudo o mais terminar até 06h de Brasília, mais 5 seeds
  (15 a 19), somando 20.
- Os mesmos modelos com as alternativas embaralhadas (3 seeds; a alternativa
  correta sempre muda de letra) e no modo "só a letra" (3 seeds).
- OLMo 2 32B Instruct (corte dez/2023), cujos dados de treino são públicos:
  3 seeds em cada modo. Llama 2 13B (corte set/2022) só se a licença for
  aprovada a tempo.
- Teste de memorização com os modelos base: completar a segunda metade do
  enunciado a partir da primeira.

Análise principal: sem Natureza 2018 e Matemática 2019 (parâmetros publicados
não reproduzem a nota). Se a recalibração desses parâmetros reproduzir a nota
oficial (erro médio < 1 ponto em amostra de validação), elas entram como
análise de sensibilidade, não na principal. Linguagens em inglês.

## H1 — ajuste da pessoa

**H1a.** Para cada modelo, o lz* dos casos (modelo × seed × edição × área) fica,
em média, abaixo do lz* de estudantes de mesmo θ (|Δθ| < 0,15). Medida: posição
percentil do lz* do caso na distribuição dos estudantes de mesmo θ; sob a nula,
uniforme com média 0,5. Teste: média dos percentis < 0,5, IC 95% por bootstrap
de área-edição. Casos sem ao menos 50 estudantes vizinhos usam a distribuição
simulada do 3PL no θ do caso.

**H1b (robustez).** O resultado de H1a se mantém ao recalcular θ e lz* sem as
questões que dependem de figura. Se o efeito sumir, H1 passa a ser lida como
efeito de modalidade (figura), não de construto.

**H1c.** lz* com as 4 áreas da edição juntas (180 questões) mostra o mesmo sinal.

## H2 — funcionamento diferencial

**H2a (principal).** Questões que dependem de figura têm DIF negativo: a
proporção de acerto do modelo (média das 15 seeds) menos a dos estudantes de
mesmo θ é menor que nas questões que não dependem de figura. Teste: regressão
logística binomial com offset logit(p_humanos), indicador de figura e efeito
por modelo, erros-padrão agrupados por questão; hipótese unilateral. Limiar de
relevância: diferença de ao menos 3 pontos percentuais.

**H2b.** A proporção de questões com DIF de categoria C (|Δ| ≥ 0,10 e
significativo com FDR de Benjamini–Hochberg a 5%) passa de 15% em algum
modelo. Com 15 seeds a probabilidade de acerto do modelo em cada questão é
estimada, e o teste binomial por questão é válido (as seeds são amostras
independentes do mesmo modelo).

**H2c (controle).** O efeito de figura de H2a é parecido nas edições com
descrição oficial do INEP (2022–2024, caderno do ledor) e nas com descrição
escrita por modelo (2018–2021, 2025). Diferença grande indica que parte do
efeito é da qualidade da descrição.

Correção de Holm entre os grupos de questões secundários (fórmula, tabela,
tamanho do texto).

## H3 — contaminação

**H3a.** Com o desenho da rodada 1 (resíduo do 3PL, efeito fixo de questão e
de modelo × área), agora com 15 seeds e o OLMo 2: as questões de provas
anteriores ao corte de treino têm resíduo maior. Unilateral.

**H3b (embaralhamento).** A queda de acerto ao embaralhar as alternativas é
maior nas provas anteriores ao corte. Medida: acerto normal − acerto
embaralhado (3 seeds de cada), na mesma questão e modelo; regressão com efeito
fixo de questão e de modelo; unilateral.

**H3c (memorização).** Nos modelos base, a continuação do enunciado reproduz
mais o texto original (número de palavras iguais em sequência; ROUGE-L) nas
provas anteriores ao corte. Mesma estrutura de efeitos fixos.

**H3d (verdade de campo).** No OLMo 2, as questões cujo texto aparece nos
dados de treino (busca exata no infini-gram) têm resíduo maior e queda maior
ao embaralhar do que as que não aparecem.

Interpretação: H3 é sustentada se ao menos duas de H3a–H3d derem efeito na
direção prevista com p < 0,05; um efeito nulo com intervalo estreito é
reportado como evidência contra contaminação relevante.
