# questoes: texto das questões do ENEM ligado aos itens do INEP

Texto, alternativas e descrição das figuras das questões do ENEM (aplicação
regular), uma linha por item, com o `CO_ITEM` dos microdados. **De 2018 a 2025
a cobertura é completa**: as 185 questões de cada edição. De 2009 a 2017 só há
as questões sem figura do `enem_challenge`. Junta três fontes:

| Edições | Fonte | Questões | Itens da prova azul | Com figura descrita |
|---|---|---|---|---|
| 2018–2021, 2025 | extraídas do PDF do INEP (este diretório) | 925 | 925 | 272 |
| 2022–2024 | [`maritaca-ai/enem`](https://huggingface.co/datasets/maritaca-ai/enem), completado pelo PDF | 527 + 28 | 555 | 159 |
| 2009–2014, 2016–2017 | [`eduagarcia/enem_challenge`](https://huggingface.co/datasets/eduagarcia/enem_challenge) | 919 | 1.474 | 0 |
| 2015 | nenhuma (ver abaixo) | 0 | 185 | — |
| **Total** | | **2.399** | **3.139** | **431** |

Em 2022–2024, o PDF completa as 28 questões que o maritaca não traz: as 5 de
espanhol de cada edição e as 13 que o caderno do ledor troca por outras (ver
"Como foi feito").

Por edição:

| Edição | Questões | Faltam | O que falta |
|---|---|---|---|
| 2009 | 115 | 64 | questões com figura, tabela ou fórmula |
| 2010–2014 | 108 a 117 | 68 a 77 | idem, mais as 10 de língua estrangeira |
| 2015 | 0 | 185 | tudo: o "2015" do enem_challenge é a reaplicação (PPL) |
| 2016–2017 | 121 e 116 | 64 e 69 | como 2010–2014 |
| 2018–2025 | 185 | 0 | — |

Nas edições de 2010 em diante a prova tem 185 itens: 45 por área, mais as cinco
de língua estrangeira, que existem em inglês e em espanhol. Em 2009 não havia
língua estrangeira.

## Arquivos

- `questoes.parquet` e `questoes.jsonl`: a tabela (mesmo conteúdo nos dois formatos).
- `scripts/publicos.py`: liga os dois datasets públicos ao `CO_ITEM`.
- `revisao/*.jsonl`: o resultado da revisão por imagem, um arquivo por lote.
  É a única parte que não se refaz rodando os scripts.
- `revisao/INSTRUCOES.md`: as regras que os revisores seguiram.
- `scripts/`: o que baixa os PDFs, extrai, prepara a revisão e monta a tabela.
- `imagens/` (fora do git): PNG de cada questão e de cada página do caderno azul.

## Colunas

| Coluna | O que é |
|---|---|
| `NU_ANO`, `CO_ITEM` | Chave. Liga com `enem_dados/itens` e `itens_unicos` (parâmetros a, b, c). |
| `SG_AREA` | LC, CH, CN ou MT. |
| `TP_LINGUA` | 0 inglês, 1 espanhol; vazio nas demais questões. |
| `CO_PROVA`, `CO_POSICAO` | Caderno azul e posição do item nele, como nos microdados (até 2017 a posição dos microdados nem sempre é o número impresso). |
| `TX_GABARITO`, `IN_ITEM_ABAN`, `CO_HABILIDADE` | Copiados de `enem_dados/itens`. |
| `TX_TEXTO_APOIO` | Texto usado por várias questões (só 2025, questões 6 a 10). |
| `TX_ENUNCIADO` | Textos, figuras descritas, referências e o comando da questão. |
| `TX_ALTERNATIVA_A` … `_E` | As alternativas, sem a letra. |
| `QT_FIGURAS` | Quantas figuras foram descritas (enunciado e alternativas). |
| `IN_DEPENDE_FIGURA` | 1 quando não dá para responder sem a figura ou sua descrição. |
| `TP_ORIGEM_TEXTO` | `revisada` (conferida contra a imagem), `automatica`, `maritaca-ai/enem` ou `eduagarcia/enem_challenge`. |
| `TX_OBSERVACAO` | Dúvida de leitura que o revisor não conseguiu resolver. |
| `TX_ARQUIVO_IMAGEM` | Caminho do PNG da questão (só nas extraídas do PDF). |
| `TX_ID_FONTE` | Identificador da questão na fonte (`2018_001_ing`, `2023/questao_18`, `2017_91`). |

Convenções do texto (nas extraídas do PDF): figura vira `[Descrição da imagem: ...]` no ponto em que
aparece; tabela vira tabela em Markdown; fórmula simples usa Unicode (`CO₂`,
`10⁻³`) e fórmula em mais de um nível usa LaTeX entre cifrões. Erros de digitação
da prova impressa foram mantidos.

## Como foi feito

**Datasets públicos** (`publicos.py`, chamado por `04_montar.py`): nenhum dos
dois diz de qual caderno veio a numeração. Para cada bloco de 45 questões,
procura-se, entre os cadernos da aplicação regular, o caderno e o deslocamento
de numeração em que o gabarito do dataset bate com o do INEP. Todos os blocos
ligados bateram em 100% das questões com gabarito. Conferi nos PDFs dois casos
que o gabarito sozinho não resolve:

- O texto do maritaca é o do **caderno do ledor**: fórmulas por extenso ("f
  zero") e figuras descritas pelo INEP. Nesse caderno o INEP troca algumas
  questões por outras, às vezes com o mesmo gabarito. As 13 questões trocadas
  (2022: 5; 2023: 4; 2024: 4) foram identificadas pelo caderno; o texto do
  maritaca para elas ficou de fora, porque não é o do item da prova regular, e
  a questão da prova regular veio do PDF.
- O "2015" do enem_challenge é a reaplicação (PPL): o texto das questões só
  aparece no caderno da reaplicação. Ficou de fora inteiro.

**Edições extraídas do PDF** (2018–2021 e 2025 inteiras; em 2022–2024, só as
questões que o maritaca não cobre):

1. **Download** (`01_baixar_provas.sh`): para cada edição, o caderno azul dos dois
   dias, um segundo caderno de outra cor e os gabaritos, do site do INEP.
2. **Extração** (`02_extrair.py`): separa as questões do PDF, liga cada uma ao
   `CO_ITEM` pela posição no caderno e gera a imagem de cada questão. O gabarito
   do PDF foi comparado com o dos microdados e bateu nos 16 cadernos azuis (2018–2025).
3. **Triagem** (`03_preparar_revisao.py`): aceita direto a questão de Linguagens
   ou Humanas sem figura nem tabela cujo texto sai idêntico nos dois cadernos.
   Todo o resto vai para revisão.
4. **Revisão por imagem**: um revisor (modelo de linguagem com visão) compara o
   rascunho com a imagem da questão, corrige o texto e as fórmulas e descreve as
   figuras. `conferir_revisao.py` valida o formato.
5. **Montagem** (`04_montar.py`): junta tudo e só grava se as 1.480 questões de 2018–2025
   estiverem presentes, uma vez cada, com enunciado e cinco alternativas.

Para refazer (precisa do `pymupdf` no ambiente):

```
questoes/scripts/00_baixar_publicos.sh
questoes/scripts/01_baixar_provas.sh
.venv/bin/python -I questoes/scripts/02_extrair.py
.venv/bin/python -I questoes/scripts/03_preparar_revisao.py
.venv/bin/python -I questoes/scripts/04_montar.py
```

## Limites que convém conhecer

- **As fontes não têm o mesmo formato.** O enem_challenge junta cada texto numa
  linha só e não tem nenhuma questão com figura nem de língua estrangeira; o
  maritaca usa a versão do ledor. Uma análise que compare edições deve levar a
  fonte (`TP_ORIGEM_TEXTO`) em conta.
- **2009–2017 estão incompletas, e de forma não aleatória**: faltam justamente
  as questões com figura, tabela ou fórmula, que são mais frequentes em
  Matemática e Natureza.

- **As descrições de figura foram escritas por modelo de linguagem**, não são as
  do caderno do ledor do INEP. Valores lidos de gráficos sem números impressos
  são aproximados.
- **2018 e 2021 têm PDF com texto cifrado**: parte das fontes não traz a tabela
  de caracteres. Em 2018 a troca foi desfeita por programa e o texto revisado
  bate palavra por palavra com o extraído. Em 2021 cerca de 530 palavras (quase
  todas acentuadas) dependem só da leitura da imagem pelo revisor.
- **198 questões não passaram por revisão** (`TP_ORIGEM_TEXTO = 'automatica'`).
  Num controle com 33 questões só de texto que foram revisadas, a extração
  automática deu o mesmo texto do revisor em 30; as outras 3 tinham trecho
  desenhado fora da camada de texto, defeito que a triagem detecta e manda para
  revisão.
- **Seis questões têm `TX_OBSERVACAO`**, com dúvida de leitura em figura pequena.
- Só a aplicação regular. Reaplicação e prova digital ficaram de fora.
