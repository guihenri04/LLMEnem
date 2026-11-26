# Registro de decisões (rodada 2)

Decisões tomadas durante a rodada 2, executada de forma autônoma na madrugada
de 26/11/2026 (horários em UTC; Brasília = UTC−3).

| Hora (UTC) | Decisão | Motivo |
|---|---|---|
| 04:05 | 15 seeds por modelo; mais 5 (total 20) só se o resto terminar até 09:00 UTC | pedido do Guilherme |
| 04:05 | Llama 2 13B por último e só se a licença tiver sido aprovada | pedido do Guilherme |
| 04:05 | PRs ficam abertos, sem merge; sem teto de custo na AWS | pedido do Guilherme |
| 04:08 | OLMo 2 32B Instruct (0325) como modelo extra de H3 | dados de treino indexados no infini-gram (`v4_olmo-2-0325-32b-instruct_llama`), o que dá verdade de campo por questão; corte declarado dez/2023 |
| 04:08 | OLMo e Llama 2 com `max_tokens` = 1536 | contexto de 4096 tokens; prompt maior que o contexto fica sem resposta (`TX_FIM = prompt_longo`) |
| 04:10 | Embaralhamento sempre muda a letra da alternativa correta | senão parte das respostas "embaralhadas" seria igual à original e diluiria o teste |
| 04:10 | Alternativas embaralhadas e modo "só a letra": 3 seeds por modelo | suficiente para a comparação por questão em H3b; o orçamento de tempo vai para as 15 seeds |
| 04:10 | Teste de memorização com os modelos base (Llama 3 8B, Gemma 3 27B pt, Gemma 4 31B, OLMo 2 32B), geração determinística de 64 tokens a partir da primeira metade do enunciado (até 250 palavras), sem as descrições de figura; só questões com ≥ 60 palavras | modelos instruct não continuam texto cru de forma confiável |
| 04:12 | Recalibração dos parâmetros de Natureza 2018 e Matemática 2019 e busca no infini-gram feitas por subagentes (Sonnet, raciocínio alto), conferidas antes de usar | trabalho paralelo, como pedido |
| 04:12 | Pré-registro escrito antes de coletar a rodada 2 (`PREREGISTRO.md`) | — |
| 05:20 | Não abrir uma segunda instância para paralelizar a GPU | criar recursos novos na conta sem o Guilherme ver é um passo grande; com uma instância a parte obrigatória termina perto de 09:00 UTC |
| 05:20 | Regra das 20 seeds: as 5 seeds extras rodam se a coleta obrigatória (15 seeds, embaralhado, só a letra, OLMo, memorização) terminar até 09:00 UTC | interpretação de "tudo pronto até as 6:00"; as análises dependem dos dados e não podem estar prontas antes deles |
| 05:20 | Rodei H1–H3 nos dados parciais para depurar os scripts | nenhuma hipótese, medida ou limiar foi mudado depois disso; o pré-registro continua valendo como escrito |
| 05:20 | Amostra das 4 áreas (H1c): 2024 e 2025 sem NU_INSCRICAO nos microdados; corrigido o filtro que descartava essas linhas | bug encontrado na verificação |
| 05:20 | H1a: vizinhança por θ_EAP de cada área; em H1c, por θ médio das 4 áreas | o lz* combinado soma provas de traços diferentes |
| 06:05 | Recalibração (subagente) conferida de forma independente: erro médio 0,025–0,029 ponto em amostra nova | — |
| 06:05 | Parâmetros recalibrados usados só como sensibilidade em H1, como no pré-registro | em 2018 CN 4 itens são estimados (2 mal determinados); reproduzir a nota não garante as curvas, e o lz* depende delas |
| 06:57 | Busca no infini-gram (subagente) conferida: refiz uma consulta marcada e obtive a mesma contagem | — |
| 06:57 | H3d fica com poder muito baixo: só 10 de 1480 questões aparecem nos dados do OLMo (7 de inglês, 3 de Matemática 2019, área-edição suspeita); na análise principal sobram 7 | a busca exata quase não acha texto em português num corpus majoritariamente em inglês; o resultado é um piso, não uma medida de contaminação |
| 06:57 | Regra de marcação do subagente mantida, inclusive o teto de 20 ocorrências por alternativa | evita marcar alternativas genéricas (ex.: "128 + 64 + ... + 1") |
| 08:58 | Coleta obrigatória não termina até 09:00 UTC (Gemma 4 acabou às 08:58; faltam OLMo e memorização): fica com 15 seeds | regra combinada |
| 08:59 | Licença do Llama 2 aprovada (acesso confirmado às 08:59): Llama 2 13B entra no fim, 3 seeds em cada modo | pedido do Guilherme |
| 10:28 | Coleta encerrada (TUDO_FIM) e instância desligada logo depois; respostas, logs e lista de pacotes copiados para o repositório | — |
| 10:40 | H3: o efeito fixo de questão passou a ser absorvido por subtração da média (FWL), com um modelo de referência fora das indicadoras de modelo × área | a versão com indicadoras de questão dava erro-padrão degenerado (colinearidade entre modelo × área e questão); o estimador pontual é o mesmo |
| 10:40 | H3: acrescentada a robustez "tirando um modelo de cada vez" | o efeito com 5 modelos dependia de um só (Llama 2); isso precisa estar no relatório |
| 10:45 | `RESULTADOS.md` reescrito para a rodada 2; a versão da rodada 1 fica no histórico do git (PR #5) | — |
| 13:50 (26/11) | Llama 2 13B ampliado para 15 seeds no modo principal e 15 com alternativas embaralhadas, a pedido do Guilherme, para confirmar ou derrubar o sinal de H3 que só aparecia nele | acréscimo depois de ver os resultados: reportado como confirmação, separado da análise pré-registrada |
| 13:50 | H3b passa a usar, em cada modelo, as seeds que existem nos dois modos (0–2 nos demais; 0–14 no Llama 2) | comparar a mesma quantidade de seeds com e sem embaralhamento |
| 14:10 (26/11) | Condição "com imagem" para Gemma 3 e Gemma 4 (pedido do Guilherme): as 431 questões com figura mostradas como imagem recortada do caderno azul, com o texto sem as descrições; 15 seeds | separar modalidade de construto em H1 e H2; análise posterior ao pré-registro, reportada como exploratória |
| 14:10 | No modo com imagem, as questões sem figura reaproveitam as respostas do modo texto das mesmas seeds (`coleta/combinar_imagem.py`) | o prompt delas seria idêntico; economiza 70% da GPU |
| 14:10 | Recortes altos divididos em até 4 faixas com 10% de sobreposição (proporção ≤ 1,4) | o modelo redimensiona cada imagem para um quadrado; um recorte alto inteiro ficaria ilegível |
| 15:51 (26/11) | Llama 2 com 15 seeds terminado; teste do modo com imagem (4 questões do Gemma 3) conferido antes da coleta completa: o modelo descreve o cartum/figura na resposta, ou seja, lê a imagem | — |
| 19:12 | Coleta com imagem encerrada (letra válida em 99,9%) e instância desligada; logs e scripts (`llama2_15.sh`, `visao.sh`) copiados para `coleta/saida/logs/` | — |
| 19:15 | `combinar_imagem.py`: `.arrow()` do DuckDB devolve um leitor, não uma tabela; trocado por `.to_arrow_table()` | erro na primeira execução |
