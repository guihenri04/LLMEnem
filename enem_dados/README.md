# enem_dados

Microdados do ENEM de 2009 a 2025, convertidos dos zips do INEP para Parquet, com os mesmos nomes de coluna e os mesmos tipos em todos os anos.

O pacote só muda o formato: nenhuma linha e nenhuma coluna do INEP foi descartada. Os valores são os do INEP, com exceção de 86 correções de gabarito, todas registradas em `correcoes.csv`. Não há análise, estimação de TRI nem modelo aqui.

## Tabelas

| Pasta | Uma linha por | O que tem | Anos | Linhas | Tamanho |
|---|---|---|---|---:|---:|
| `itens/` | item em cada caderno | gabarito, habilidade, parâmetros da TRI e aplicação de cada item | 2009-2025 | 51.180 | 506 KB |
| `itens_unicos/` | código de item (CO_ITEM) | os mesmos atributos, sem repetir o item por caderno | 2009-2025 | 7.220 | 158 KB |
| `provas/` | caderno de prova | cor, aplicação e número de participantes de cada caderno | 2009-2025 | 1.137 | 9 KB |
| `participantes/` | inscrito | perfil e questionário socioeconômico | 2009-2025 | 95.254.646 | 1,7 GB |
| `resultados/` | inscrito | escola, presença, cadernos, notas, respostas e redação | 2009-2025 | 95.254.646 | 6,2 GB |
| `redacao_avaliadores/` | inscrito | notas da redação por avaliador | 2019-2025 | 30.821.888 | 295,6 MB |
| `habitos_estudo/` | inscrito | questionário de hábitos de estudo na pandemia | 2022 | 2.467.086 | 29,4 MB |

As tabelas grandes ficam em um arquivo por ano, em pastas `ano=AAAA/`. As de itens ficam em um arquivo só.

Além delas, na raiz:

- `dicionario.csv`: todas as colunas de todas as tabelas, com tipo, descrição, anos em que existem e se a codificação muda entre anos.
- `categorias.csv`: o que quer dizer cada código de cada coluna categórica, ano a ano.
- `perguntas.csv`: o enunciado de cada pergunta dos questionários, ano a ano.
- `correcoes.csv`: cada valor que o pacote alterou em relação ao INEP, com o valor original e o motivo.
- `relatorio_validacao.md`: resultado das checagens contra os arquivos originais.
- `checksums.txt`: SHA-256 dos zips do INEP de onde tudo saiu.
- `scripts/`: o código que gerou o pacote.

## Como ler

Qualquer ferramenta que leia Parquet serve. Com DuckDB, direto dos arquivos:

```python
import duckdb

# itens de Matemática da aplicação regular de 2023, com os parâmetros da TRI
duckdb.sql("""
    SELECT CO_POSICAO, CO_ITEM, TX_GABARITO, NU_PARAM_A, NU_PARAM_B, NU_PARAM_C
    FROM 'enem_dados/itens/itens.parquet'
    WHERE NU_ANO = 2023 AND SG_AREA = 'MT' AND CO_PROVA = '1211'
    ORDER BY CO_POSICAO
""").show()

# nota média de Matemática por ano
duckdb.sql("""
    SELECT NU_ANO, avg(NU_NOTA_MT)
    FROM read_parquet('enem_dados/resultados/*/*.parquet')
    GROUP BY NU_ANO ORDER BY NU_ANO
""").show()
```

Com pandas (precisa do `pyarrow`), um ano de cada vez ou a tabela inteira com filtro:

```python
import pandas as pd

itens = pd.read_parquet("enem_dados/itens/itens.parquet")
res_2023 = pd.read_parquet("enem_dados/resultados/ano=2023/resultados_2023.parquet",
                           columns=["NU_INSCRICAO", "CO_PROVA_MT", "NU_NOTA_MT", "TX_RESPOSTAS_MT"])
```

As tabelas de inscritos são grandes (314 colunas em `participantes`, 43 em `resultados`, milhões de linhas por ano). Peça só as colunas de que precisa.

## Convenções

- Texto em UTF-8.
- Os nomes de coluna são os do INEP. A mesma coluna tem o mesmo nome e o mesmo tipo em todos os anos; quando o INEP usou outro nome num ano, o `dicionario.csv` diz qual era.
- Coluna que o INEP não publicou num ano existe na tabela daquele ano, inteira vazia (NULL).
- Campo vazio no CSV do INEP é NULL.
- Identificadores e códigos (`NU_INSCRICAO`, `NU_SEQUENCIAL`, `CO_*`, `SG_*`) são texto. Categorias numéricas (`TP_*`), ano e posição são inteiros. Indicadores (`IN_*`) são 0 ou 1. Notas e parâmetros da TRI são decimais.
- Em `TX_RESPOSTAS_*` e `TX_GABARITO_*` cada caractere corresponde a uma questão. As respostas foram copiadas sem nenhuma alteração; os gabaritos só mudam nas posições listadas em `correcoes.csv`.
- As perguntas dos questionários têm sempre o nome no formato `Q001` (o INEP usou `Q1` em 2009 e `Q01` em 2010).
- Colunas que o pacote acrescentou estão marcadas como "calculada pelo pacote" no `dicionario.csv`.

## O que você precisa saber antes de usar

**De 2024 em diante, não dá para ligar o perfil do inscrito às notas.** O INEP passou a publicar dois arquivos, `PARTICIPANTES` (com `NU_INSCRICAO`) e `RESULTADOS` (com `NU_SEQUENCIAL`), e declara no leia-me que eles não têm chave em comum, por causa da LGPD. Por isso o pacote tem duas tabelas em todos os anos: `participantes` e `resultados`. Até 2023 as duas saem do mesmo arquivo e se ligam por `NU_INSCRICAO`. De 2024 em diante não se ligam.

**O mesmo código pode querer dizer coisas diferentes em anos diferentes.** O pacote não recodifica categorias. Exemplos: `TP_SEXO` é M/F, mas 0/1 em 2012; `TP_STATUS_REDACAO` usa letras até 2012 e números depois, com significados que mudam; `TP_ESTADO_CIVIL`, `TP_ESCOLA`, `TP_ENSINO` e `TP_ANO_CONCLUIU` também mudam. A coluna `categorias_entre_anos` do `dicionario.csv` diz quais colunas têm esse problema, e o `categorias.csv` traz o significado de cada código em cada ano.

**As perguntas do questionário mudam de um ano para outro.** `Q006` não é a mesma pergunta em 2010 e em 2023. O enunciado de cada pergunta em cada ano está no `perguntas.csv`.

**Para identificar uma questão, use o ano junto com o código.** Alguns poucos códigos de `CO_ITEM` aparecem com atributos diferentes em anos diferentes: ou o mesmo código foi usado para questões distintas, ou a mesma questão foi válida num ano e anulada em outro. Em `itens_unicos` eles têm `IN_DIVERGENTE = 1`, a linha traz a versão mais frequente e todas as versões estão em `itens_unicos/itens_divergentes.csv`.

**A aplicação de cada caderno (`TP_APLICACAO`) nem sempre vem do INEP.** O dicionário do INEP só dá rótulo a parte dos códigos de prova. Para os demais, o pacote olha os itens: caderno que tem os mesmos itens de um caderno rotulado recebe a mesma aplicação, e `TP_FONTE_APLICACAO` fica como `inferida`. Quando nem isso é possível, `TP_APLICACAO` é NULL.

**Para juntar respostas e itens, use `provas.CO_PROVA_ITENS`, não `CO_PROVA` direto.** Ele diz sob qual código estão os itens de cada caderno. Quase sempre é o próprio código, mas não em 2025 (os cadernos de Belém têm um código nos resultados e outro nos itens) nem nos cadernos de ledor de 2013.

**Os gabaritos foram corrigidos onde os arquivos do INEP discordavam; ver `correcoes.csv`.** Questão anulada aparece como `X` no gabarito, tanto em `itens` quanto em `resultados`, e sai da correção.

**Há cadernos sem aplicação identificada e itens sem código.** Alguns cadernos de 2011, 2012 e 2014, que nenhum participante da base fez, ficaram com `TP_APLICACAO` NULL. Em 2009, quatro linhas de um item anulado não têm `CO_ITEM`.

**O texto das questões não está aqui.** Os arquivos do INEP só trazem o código de cada item. Os cadernos em PDF estão dentro dos zips originais (o zip de 2025 não traz os PDFs).

**A grafia de alguns textos varia entre anos.** `TX_COR` aparece como `AMARELA`, `Amarela` e `AMARELO`; os nomes de município vêm em maiúsculas sem acento em alguns anos e com acento em outros. Para identificar um caderno use `CO_PROVA`, e para município use `CO_MUNICIPIO_*`.

A última validação terminou com 9 checagens OK, 7 com aviso e 0 com falha. O detalhe está em `relatorio_validacao.md`.

## De onde veio

Os zips foram baixados de `https://download.inep.gov.br/microdados/` (`microdados_enem_AAAA.zip` e `competencias_redacao_enem_AAAA.zip`). O `checksums.txt` traz o SHA-256 de cada um. O INEP republica arquivos antigos de tempos em tempos; se o hash de um zip baixado hoje for diferente, o conteúdo mudou.

Este README foi gerado em 2026-11-23.

## Como refazer do zero

Precisa de Python 3.11 ou mais novo, dos pacotes em `scripts/requirements.txt` e do programa `unzip` (o zip de 2025 usa um método de compressão que o Python não lê).

```bash
pip install -r enem_dados/scripts/requirements.txt

bash   enem_dados/scripts/00_baixar.sh              # baixa os zips (cerca de 15 GB)
python enem_dados/scripts/01_extrair_converter.py   # zip -> Parquet bruto, um CSV por vez
python enem_dados/scripts/02_padronizar.py          # aplica o mapa de esquema
python enem_dados/scripts/03_itens_unicos.py        # uma linha por item
python enem_dados/scripts/04_validar.py             # confere contra os originais
python enem_dados/scripts/05_documentar.py          # dicionário, categorias, README
```

Os zips ficam em `data/microdados_enem/` e os arquivos intermediários em `data/trabalho/`, as duas fora do pacote. As etapas 01, 02 e 04 aceitam `--paralelo N` para processar vários arquivos ao mesmo tempo.

## Como acrescentar um ano novo

1. Baixe o zip novo para `data/microdados_enem/` (ou rode o `00_baixar.sh` com o ano final novo).
2. Rode as etapas de 01 a 05.
3. Se o INEP tiver criado ou renomeado alguma coluna, a etapa 02 para e diz qual coluna de qual arquivo não está no mapa. Acrescente-a em `scripts/esquema.toml` (ou em `renomear`, se for só um nome diferente para uma coluna que já existe) e rode de novo.
4. Leia o `relatorio_validacao.md`. Se ele acusar cadernos em que o gabarito dos itens difere do gabarito dos resultados, decida qual vale, registre a decisão em `scripts/correcoes.toml` e rode de novo a partir da etapa 02.

O `esquema.toml` e o `correcoes.toml` são os únicos arquivos que precisam de edição manual.
