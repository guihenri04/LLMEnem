#!/usr/bin/env python3
"""Etapa 4: confere o pacote contra os arquivos originais e gera o relatório.

Cada checagem termina em OK, AVISO ou FALHA. FALHA é quando o pacote não
corresponde ao que o INEP publicou (linha perdida, valor alterado, coluna de
tipo errado). AVISO é uma esquisitice que já vem dos dados do INEP e que quem
usa o pacote precisa conhecer. O script sai com erro se houver alguma FALHA.

Os valores que o pacote corrige de propósito (correcoes.csv) são conferidos à
parte: toda diferença em relação ao INEP precisa estar registrada lá, e nada
além do registrado pode ter mudado.

O resultado vai para `relatorio_validacao.md`, na raiz do pacote.
"""

from __future__ import annotations

import csv
import datetime
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comum import (MOJIBAKE_REGEX, argumentos, aspas, conectar, ler_esquema,  # noqa: E402
                   ler_manifesto, literal, pontuar, sql_corrige_texto)

TIPOS_PARQUET = {"codigo": "VARCHAR", "texto": "VARCHAR", "vetor": "VARCHAR",
                 "inteiro": "INTEGER", "indicador": "TINYINT", "decimal": "DOUBLE"}
NUMERICOS = ("inteiro", "indicador", "decimal")
# caractere de substituição, controles C1 (0x80-0x9F lidos como Latin-1) e mojibake
TEXTO_RUIM = "[�\u0080-\u009F]|" + MOJIBAKE_REGEX


def resumo_colunas(con, origem: str, colunas: list[tuple[str, str, str]], bruto: bool) -> dict:
    """Uma consulta com contagem e 'impressão digital' de cada coluna.

    colunas: (nome para o resultado, nome da coluna no arquivo, tipo do esquema).
    No arquivo bruto os valores são texto; a limpeza aplicada aqui é a mesma
    regra do esquema, escrita de forma independente do 02_padronizar.py.
    """
    partes = []
    for i, (_, coluna, tipo) in enumerate(colunas):
        q = aspas(coluna)
        if bruto and tipo != "vetor":
            q = f"nullif(trim({q}), '')"
        if tipo in NUMERICOS:
            valor = f"CAST({q} AS DOUBLE)"
            partes.append(f"struct_pack(n := count({q}), soma := sum({valor}), "
                          f"minimo := min({valor}), maximo := max({valor})) AS c{i}")
        elif tipo == "texto":
            partes.append(f"struct_pack(n := count({q}), "
                          f"ruim := count(*) FILTER (WHERE regexp_matches({q}, {literal(TEXTO_RUIM)})), "
                          f"acento := count(*) FILTER (WHERE regexp_matches({q}, '[^\\x00-\\x7F]'))) AS c{i}")
        else:
            partes.append(f"struct_pack(n := count({q}), x := bit_xor(hash({q})), "
                          f"soma := sum(hash({q}) % 1000003)) AS c{i}")
    linha = con.execute(f"SELECT count(*), {', '.join(partes)} FROM {origem}").fetchone()
    return {"linhas": linha[0], **{colunas[i][0]: linha[i + 1] for i in range(len(colunas))}}


def perto(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def conferir_particao(tarefa: dict, colunas: list, extras: list, chave: list,
                      corrigidas: set, args) -> dict:
    """Compara uma partição do pacote com o arquivo bruto de onde ela saiu.

    `colunas` são as que vêm do INEP; `extras`, as que o pacote calcula (só
    entram na conferência do esquema); `corrigidas`, as que têm valores
    alterados de propósito neste ano (conferidas à parte, contra o correcoes.csv).
    """
    con = conectar(args)
    falhas, avisos = [], []
    nome = f"{tarefa['tabela']} {tarefa['ano']}"
    arquivo = args.pacote / tarefa["arquivo"]
    # hive_partitioning = false: sem isso o DuckDB acrescenta a coluna "ano" tirada do nome da pasta
    final = f"read_parquet({literal(str(arquivo))}, hive_partitioning = false)"
    if tarefa["tabela"] == "itens":
        final = f"(SELECT * FROM {final} WHERE NU_ANO = {tarefa['ano']})"
    bruto = f"read_parquet({literal(str(args.trabalho / tarefa['parquet_bruto']))})"
    tipos = dict(colunas)

    # esquema do arquivo: mesmas colunas, na mesma ordem, com o tipo do mapa
    descrito = [(r[0], r[1]) for r in con.execute(f"DESCRIBE SELECT * FROM {final}").fetchall()]
    esperado = [(c, TIPOS_PARQUET[t]) for c, t in colunas] + [(c, TIPOS_PARQUET[t]) for c, t in extras]
    if descrito != esperado:
        falhas.append(f"{nome}: colunas ou tipos diferentes do esquema")

    mapa = tarefa["mapa"]
    r_final = resumo_colunas(con, final, [(c, c, t) for c, t in colunas], bruto=False)
    r_bruto = resumo_colunas(con, bruto, [(c, mapa[c], tipos[c]) for c in mapa], bruto=True)

    if r_final["linhas"] != tarefa["linhas_csv"]:
        falhas.append(f"{nome}: {r_final['linhas']:,} linhas no pacote, {tarefa['linhas_csv']:,} no CSV do INEP")

    vazias_inep, ausentes = [], []
    for coluna, tipo in colunas:
        f = r_final[coluna]
        if coluna not in mapa:
            if coluna == "NU_ANO":
                if not (f["n"] == r_final["linhas"] and f["minimo"] == f["maximo"] == tarefa["ano"]):
                    falhas.append(f"{nome}: NU_ANO não é {tarefa['ano']} em todas as linhas")
            elif f["n"]:
                falhas.append(f"{nome}: {coluna} não existe no arquivo do INEP mas tem valores")
            else:
                ausentes.append(coluna)
            continue
        b = r_bruto[coluna]
        if coluna in corrigidas:
            pass    # conferida em auditar_correcoes
        elif f["n"] != b["n"]:
            falhas.append(f"{nome}: {coluna} tem {f['n']:,} valores no pacote e {b['n']:,} no INEP")
        elif tipo in NUMERICOS:
            if not (perto(f["soma"], b["soma"]) and perto(f["minimo"], b["minimo"])
                    and perto(f["maximo"], b["maximo"])):
                falhas.append(f"{nome}: {coluna} mudou de valor na conversão para número")
        elif tipo != "texto" and (f["x"], f["soma"]) != (b["x"], b["soma"]):
            falhas.append(f"{nome}: {coluna} tem valores diferentes dos do INEP")
        if tipo == "indicador" and f["n"] and not (f["minimo"] >= 0 and f["maximo"] <= 1):
            falhas.append(f"{nome}: indicador {coluna} tem valor fora de 0/1")
        if tipo == "texto" and f["ruim"]:
            falhas.append(f"{nome}: {coluna} tem {f['ruim']:,} valores com acento quebrado")
        if coluna == "NU_ANO" and f["n"] and not (f["minimo"] == f["maximo"] == tarefa["ano"]):
            falhas.append(f"{nome}: NU_ANO diferente de {tarefa['ano']}")
        if f["n"] == 0 and b["n"] == 0:
            vazias_inep.append(coluna)

    acentos = sum(r_final[c]["acento"] for c, t in colunas if t == "texto")
    corrigidos = sum(r_bruto[c]["ruim"] for c in mapa if tipos[c] == "texto")

    # chave: sem repetição dentro do ano
    repetidas = None
    if chave:
        exprs = ", ".join(aspas(c) for c in chave)
        repetidas = con.execute(
            f"SELECT count(*) FROM (SELECT 1 FROM {final} GROUP BY {exprs} HAVING count(*) > 1)").fetchone()[0]
    con.close()
    return {"tabela": tarefa["tabela"], "ano": tarefa["ano"], "linhas": r_final["linhas"],
            "linhas_csv": tarefa["linhas_csv"], "falhas": falhas, "avisos": avisos,
            "vazias_inep": vazias_inep, "ausentes": ausentes, "acentos": acentos,
            "corrigidos": corrigidos, "repetidas": repetidas}


def limpo(coluna: str, tipo: str) -> str:
    """Valor de uma coluna do arquivo bruto, já no tipo do esquema."""
    q = f"nullif(trim({aspas(coluna)}), '')"
    if tipo in NUMERICOS:
        return f"CAST({q} AS DOUBLE)"
    return sql_corrige_texto(aspas(coluna)) if tipo == "texto" else q


def auditar_correcoes(con, registro: list[dict], padronizacao: dict, args) -> list[str]:
    """Confere que as diferenças entre o pacote e o INEP são exatamente as do correcoes.csv."""
    problemas = []
    particoes = padronizacao["particoes"]
    tipos_itens = dict(map(tuple, padronizacao["colunas"]["itens"]))
    itens = f"read_parquet({literal(str(args.pacote / 'itens' / 'itens.parquet'))})"

    # itens: linha a linha, pela chave (caderno, questão, língua, item)
    esperado = defaultdict(int)
    for r in registro:
        if r["tabela"] == "itens":
            esperado[(int(r["ano"]), r["coluna"])] += 1
    for (ano, coluna), n in sorted(esperado.items()):
        t = particoes[f"itens/{ano}"]
        mapa = t["mapa"]
        bruto = f"read_parquet({literal(str(args.trabalho / t['parquet_bruto']))})"
        lingua = f"CAST({limpo(mapa['TP_LINGUA'], 'codigo')} AS INTEGER)" if "TP_LINGUA" in mapa else "NULL"
        valor_final = f"CAST(f.{aspas(coluna)} AS DOUBLE)" if tipos_itens[coluna] in NUMERICOS else f"f.{aspas(coluna)}"
        diferentes, casadas = con.execute(f"""
            WITH b AS (
                SELECT {limpo(mapa['CO_PROVA'], 'codigo')} AS prova,
                       CAST({limpo(mapa['CO_POSICAO'], 'codigo')} AS INTEGER) AS posicao,
                       {lingua} AS lingua, {limpo(mapa['CO_ITEM'], 'codigo')} AS item,
                       {limpo(mapa[coluna], tipos_itens[coluna])} AS valor
                FROM {bruto})
            SELECT count(*) FILTER (WHERE b.valor IS DISTINCT FROM {valor_final}), count(*)
            FROM b JOIN {itens} f
              ON f.NU_ANO = {ano} AND f.CO_PROVA = b.prova AND f.CO_POSICAO = b.posicao
             AND f.TP_LINGUA IS NOT DISTINCT FROM b.lingua AND f.CO_ITEM IS NOT DISTINCT FROM b.item
        """).fetchone()
        if casadas != t["linhas_bruto"]:
            problemas.append(f"itens {ano}: não consegui casar todas as linhas com o arquivo do INEP")
        if diferentes != n:
            problemas.append(f"itens {ano}, {coluna}: {diferentes} valores diferentes do INEP, {n} registrados")

    # resultados: a contagem de cada (caderno, gabarito) do INEP, depois das
    # trocas registradas, tem de ser igual à contagem do pacote
    trocas = defaultdict(list)
    for ano, area, prova, antigo, novo, _ in padronizacao["itens"]["trocas_gabarito"]:
        trocas[(ano, area)].append((prova, antigo, novo))
    registrados = {(int(r["ano"]), r["coluna"]) for r in registro if r["tabela"] == "resultados"}
    if registrados != {(ano, f"TX_GABARITO_{area}") for ano, area in trocas}:
        problemas.append("resultados: as trocas de gabarito aplicadas não são as mesmas do correcoes.csv")
    for (ano, area), lista in sorted(trocas.items()):
        t = particoes[f"resultados/{ano}"]
        bruto = f"read_parquet({literal(str(args.trabalho / t['parquet_bruto']))})"
        final = f"read_parquet({literal(str(args.pacote / t['arquivo']))}, hive_partitioning = false)"
        antes = Counter(dict(((p, g), n) for p, g, n in con.execute(
            f"SELECT {limpo(t['mapa'][f'CO_PROVA_{area}'], 'codigo')}, {aspas(t['mapa'][f'TX_GABARITO_{area}'])}, "
            f"count(*) FROM {bruto} GROUP BY ALL").fetchall()))
        depois = Counter(dict(((p, g), n) for p, g, n in con.execute(
            f"SELECT CO_PROVA_{area}, TX_GABARITO_{area}, count(*) FROM {final} GROUP BY ALL").fetchall()))
        for prova, antigo, novo in lista:
            antes[(prova, novo)] += antes.pop((prova, antigo), 0)
        if antes != depois:
            problemas.append(f"resultados {ano}, TX_GABARITO_{area}: diferenças além das registradas no correcoes.csv")

    # provas: os cadernos apontados para os itens de outro
    provas = f"read_parquet({literal(str(args.pacote / 'provas' / 'provas.parquet'))})"
    for r in registro:
        if r["tabela"] == "provas":
            atual = con.execute(f"SELECT CO_PROVA_ITENS FROM {provas} WHERE NU_ANO = {int(r['ano'])} "
                                f"AND CO_PROVA = {literal(r['caderno'])}").fetchone()
            if not atual or atual[0] != r["valor_novo"]:
                problemas.append(f"provas {r['ano']} caderno {r['caderno']}: CO_PROVA_ITENS diferente do registrado")
    return problemas


def conferir_gabaritos(con, args) -> tuple[int, list[str]]:
    """O gabarito montado com os itens é igual ao TX_GABARITO_* de resultados?

    Feito sobre as tabelas finais, para cada caderno com participantes, usando
    os itens indicados por provas.CO_PROVA_ITENS. Em Linguagens comparam-se as
    40 últimas questões (o começo depende da língua estrangeira).
    """
    itens = f"read_parquet({literal(str(args.pacote / 'itens' / 'itens.parquet'))})"
    provas = f"read_parquet({literal(str(args.pacote / 'provas' / 'provas.parquet'))})"
    resultados = f"read_parquet({literal(str(args.pacote / 'resultados'))} || '/*/*.parquet', hive_partitioning = false)"
    # um gabarito por caderno e por versão (na prova digital de 2020, o caderno
    # de Linguagens tem duas versões, uma por língua)
    versoes = defaultdict(list)
    for ano, prova, gabarito, n, posicoes in con.execute(f"""
            SELECT NU_ANO, CO_PROVA,
                   string_agg(TX_GABARITO, '' ORDER BY CO_POSICAO) FILTER (WHERE comum),
                   count(*) FILTER (WHERE comum), count(DISTINCT CO_POSICAO) FILTER (WHERE comum)
            FROM (SELECT *, SG_AREA <> 'LC' OR TP_LINGUA IS NULL AS comum FROM {itens})
            GROUP BY NU_ANO, CO_PROVA, TP_VERSAO_DIGITAL""").fetchall():
        versoes[(ano, prova)].append(gabarito if n == posicoes else None)
    origem = {(a, p): q for a, p, q in con.execute(
        f"SELECT NU_ANO, CO_PROVA, CO_PROVA_ITENS FROM {provas} WHERE CO_PROVA_ITENS IS NOT NULL").fetchall()}
    partes = " UNION ALL ".join(
        f"SELECT NU_ANO, '{a}' AS area, CO_PROVA_{a} AS prova, TX_GABARITO_{a} AS gabarito FROM {resultados} "
        f"WHERE CO_PROVA_{a} IS NOT NULL AND TX_GABARITO_{a} IS NOT NULL GROUP BY ALL" for a in ("CN", "CH", "LC", "MT"))
    iguais, problemas = set(), defaultdict(set)
    for ano, area, prova, gabarito in con.execute(partes).fetchall():
        if (ano, prova) not in origem:
            continue    # caderno sem itens: aparece em outra checagem
        chaves = versoes[(ano, origem[(ano, prova)])]
        if not chaves or any(c is None for c in chaves):
            problemas[(ano, area)].add(f"{prova} (mais de um item por questão)")
        elif any((gabarito[-40:] == c[-40:]) if area == "LC" else (gabarito == c) for c in chaves):
            iguais.add((ano, prova))
        else:
            problemas[(ano, area)].add(prova)
    lista = [f"{ano} {area}: gabarito diferente nos cadernos {', '.join(sorted(pv))}"
             for (ano, area), pv in sorted(problemas.items())]
    return len(iguais), lista


def faixas(anos: list[int]) -> str:
    """[2009, 2010, 2011, 2013] -> '2009-2011, 2013'."""
    anos = sorted(set(anos))
    partes, inicio, anterior = [], None, None
    for ano in anos + [None]:
        if inicio is None:
            inicio = ano
        elif ano is None or ano != anterior + 1:
            partes.append(str(inicio) if inicio == anterior else f"{inicio}-{anterior}")
            inicio = ano
        anterior = ano
    return ", ".join(partes)


def main() -> None:
    p = argumentos(__doc__.split("\n")[0])
    p.add_argument("--paralelo", type=int, default=1, help="quantas partições conferir ao mesmo tempo")
    args = p.parse_args()

    esquema = ler_esquema()
    manifesto = ler_manifesto(args.trabalho)
    caminho = args.trabalho / "padronizacao.json"
    if not caminho.exists():
        raise SystemExit(f"Não achei {caminho}. Rode antes o 02_padronizar.py.")
    padronizacao = json.loads(caminho.read_text(encoding="utf-8"))

    checagens = []   # (nome, resultado, detalhe)
    falhas, avisos = [], []

    def registrar(nome: str, problemas: list, detalhe_ok: str, grave: bool = True) -> None:
        if not problemas:
            checagens.append((nome, "OK", detalhe_ok))
        else:
            checagens.append((nome, "FALHA" if grave else "AVISO", f"{len(problemas)} ocorrência(s), listadas abaixo"))
            (falhas if grave else avisos).extend(problemas)

    # --- todo CSV do INEP virou alguma tabela -------------------------------
    usados = {t["bruto"] for t in padronizacao["particoes"].values()}
    registrar("Todo CSV dos zips entrou em alguma tabela",
              [f"{n} não foi usado" for n in manifesto if n not in usados],
              f"{len(manifesto)} CSVs")

    # --- correções registradas ----------------------------------------------
    caminho_registro = args.pacote / "correcoes.csv"
    registro = []
    if caminho_registro.exists():
        with open(caminho_registro, encoding="utf-8", newline="") as f:
            registro = list(csv.DictReader(f))
    corrigidas = defaultdict(set)
    for r in registro:
        corrigidas[(r["tabela"], int(r["ano"]))].add(r["coluna"])

    # --- partição por partição, contra o arquivo bruto ----------------------
    tarefas = []
    for t in padronizacao["particoes"].values():
        t = {**t, "linhas_csv": manifesto[t["bruto"]]["linhas_csv"]}
        colunas = [tuple(c) for c in padronizacao["colunas"][t["tabela"]]]
        derivadas = set(esquema["tabelas"][t["tabela"]].get("derivadas", {}))
        extras = [c for c in colunas if c[0] in derivadas]
        colunas = [c for c in colunas if c[0] not in derivadas]
        chave = [] if t["tabela"] == "itens" else esquema["tabelas"][t["tabela"]]["chave"]
        tarefas.append((t, colunas, extras, chave, corrigidas[(t["tabela"], t["ano"])]))
    with ProcessPoolExecutor(max_workers=args.paralelo) as pool:
        resultados = list(pool.map(conferir_particao, *zip(*tarefas), [args] * len(tarefas)))
    resultados.sort(key=lambda r: (r["tabela"], r["ano"]))

    registrar("Contagem de linhas igual à do CSV original; colunas e tipos conforme o esquema; "
              "valores de cada coluna iguais aos do INEP (fora as correções registradas); "
              "indicadores só com 0 e 1; acentos corretos",
              [f for r in resultados for f in r["falhas"]],
              f"{len(resultados)} arquivos (tabela e ano), {sum(r['linhas'] for r in resultados):,} linhas")

    # a contagem de linhas já garante que o pacote não duplicou nada; chave
    # repetida aqui é linha repetida no próprio arquivo do INEP
    registrar("Chave sem repetição dentro de cada ano",
              [f"{r['tabela']} {r['ano']}: {r['repetidas']:,} chaves aparecem em mais de uma linha no arquivo do INEP"
               for r in resultados if r["repetidas"]],
              "participantes, resultados, redacao_avaliadores e habitos_estudo", grave=False)

    con = conectar(args)
    itens = f"read_parquet({literal(str(args.pacote / 'itens' / 'itens.parquet'))})"
    provas = f"read_parquet({literal(str(args.pacote / 'provas' / 'provas.parquet'))})"
    unicos = f"read_parquet({literal(str(args.pacote / 'itens_unicos' / 'itens_unicos.parquet'))})"

    registrar("Toda diferença em relação ao INEP está registrada no correcoes.csv, e só elas",
              auditar_correcoes(con, registro, padronizacao, args),
              f"{len(registro)} alterações registradas")

    # --- itens --------------------------------------------------------------
    n_itens = con.execute(f"SELECT count(*) FROM {itens}").fetchone()[0]
    esperado = sum(r["linhas_csv"] for r in resultados if r["tabela"] == "itens")
    registrar("Tabela de itens tem a soma das linhas dos arquivos de itens de todos os anos",
              [] if n_itens == esperado else [f"itens tem {n_itens:,} linhas, esperado {esperado:,}"],
              f"{n_itens:,} linhas")

    sem_param = con.execute(f"""
        SELECT NU_ANO, CO_PROVA, CO_POSICAO, CO_ITEM FROM {itens}
        WHERE TP_APLICACAO = 'regular' AND IN_ITEM_ABAN = 0
          AND (NU_PARAM_A IS NULL OR NU_PARAM_B IS NULL OR NU_PARAM_C IS NULL)
        ORDER BY ALL""").fetchall()
    registrar("Nenhum item válido da aplicação regular sem parâmetros da TRI",
              [f"{a} prova {pv} questão {pos} item {it}" for a, pv, pos, it in sem_param],
              "todo item regular não anulado tem a, b e c")

    incoerentes = con.execute(f"""
        SELECT count(*) FROM {itens}
        WHERE IN_ITEM_ABAN = 1 AND (NU_PARAM_A IS NOT NULL OR NU_PARAM_B IS NOT NULL OR NU_PARAM_C IS NOT NULL)
    """).fetchone()[0]
    registrar("Item anulado não traz parâmetros",
              [f"{incoerentes} linhas de item anulado com parâmetro preenchido"] if incoerentes else [],
              "coerente em todas as linhas", grave=False)

    repetidos = con.execute(f"""
        SELECT NU_ANO, CO_PROVA, count(*) FROM (
            SELECT NU_ANO, CO_PROVA, CO_POSICAO, TP_LINGUA FROM {itens}
            GROUP BY ALL HAVING count(*) > 1) GROUP BY ALL ORDER BY ALL""").fetchall()
    registrar("Uma linha por questão em cada caderno",
              [f"{a} prova {pv}: {n} questões com mais de um item (o INEP juntou dois cadernos no mesmo código)"
               for a, pv, n in repetidos],
              "sem repetição", grave=False)

    sem_codigo = con.execute(f"SELECT NU_ANO, count(*) FROM {itens} WHERE CO_ITEM IS NULL GROUP BY ALL").fetchall()
    registrar("Todo item tem código",
              [f"{a}: {n} linhas sem CO_ITEM (ficam fora de itens_unicos)" for a, n in sem_codigo],
              "sem linhas sem código", grave=False)

    # --- cadernos -----------------------------------------------------------
    resumo_itens = padronizacao["itens"]
    n_iguais, gabaritos_diferentes = conferir_gabaritos(con, args)
    registrar("Gabarito da tabela de itens igual ao TX_GABARITO da tabela de resultados",
              [g + " (sem decisão em correcoes.toml)" for g in gabaritos_diferentes],
              f"{n_iguais} cadernos conferidos", grave=False)
    registrar("Classificação dos cadernos sem contradição",
              resumo_itens["avisos_provas"],
              "nenhum caderno com rótulos em conflito", grave=False)

    sem_aplicacao = con.execute(f"""
        SELECT NU_ANO, count(*), sum(QT_PARTICIPANTES) FROM {provas}
        WHERE TP_APLICACAO IS NULL GROUP BY ALL ORDER BY ALL""").fetchall()
    registrar("Todo caderno tem a aplicação identificada",
              [f"{a}: {n} cadernos sem TP_APLICACAO ({int(part or 0):,} participantes)" for a, n, part in sem_aplicacao],
              "todos identificados", grave=False)

    sem_itens = con.execute(f"""
        SELECT NU_ANO, count(*), sum(QT_PARTICIPANTES) FROM {provas}
        WHERE CO_PROVA_ITENS IS NULL AND QT_PARTICIPANTES > 0 GROUP BY ALL ORDER BY ALL""").fetchall()
    registrar("Todo caderno feito por algum participante tem itens",
              [f"{a}: {n} cadernos sem itens, feitos por {int(part):,} participantes (soma das quatro áreas)"
               for a, n, part in sem_itens],
              "todos têm itens", grave=False)

    # --- itens únicos -------------------------------------------------------
    n_unicos, n_distintos, divergentes = con.execute(f"""
        SELECT (SELECT count(*) FROM {unicos}),
               (SELECT count(DISTINCT CO_ITEM) FROM {itens}),
               (SELECT count(*) FROM {unicos} WHERE IN_DIVERGENTE = 1)""").fetchone()
    registrar("itens_unicos tem uma linha por CO_ITEM",
              [] if n_unicos == n_distintos else [f"{n_unicos:,} linhas para {n_distintos:,} códigos"],
              f"{n_unicos:,} itens")
    codigos = con.execute(f"SELECT CO_ITEM FROM {unicos} WHERE IN_DIVERGENTE = 1 ORDER BY CAST(CO_ITEM AS BIGINT)").fetchall()
    registrar("Mesmo CO_ITEM com os mesmos atributos em todos os cadernos",
              [f"{divergentes} códigos aparecem com atributos diferentes em anos diferentes; para identificar "
               "uma questão, use o ano junto com o código (ver itens_unicos/itens_divergentes.csv): "
               + ", ".join(c[0] for c in codigos)] if divergentes else [],
              "sem divergência", grave=False)
    con.close()

    # --- colunas vazias -----------------------------------------------------
    vazias = defaultdict(list)
    for r in resultados:
        for coluna in r["vazias_inep"]:
            vazias[(r["tabela"], coluna)].append(r["ano"])
    registrar("Coluna que existe no arquivo do INEP tem algum valor",
              [f"{t}.{c}: vazia no arquivo do INEP em {faixas(anos)}" for (t, c), anos in sorted(vazias.items())],
              "nenhuma coluna do INEP veio inteira vazia", grave=False)

    # --- relatório ----------------------------------------------------------
    linhas = ["# Relatório de validação", "",
              f"Gerado por `scripts/04_validar.py` em {datetime.date.today().isoformat()}.", "",
              "**FALHA** quer dizer que o pacote não corresponde ao que o INEP publicou. "
              "**AVISO** é uma particularidade que já vem dos dados do INEP.", "",
              f"Resultado: {sum(1 for c in checagens if c[1] == 'OK')} checagens OK, "
              f"{sum(1 for c in checagens if c[1] == 'AVISO')} com aviso, "
              f"{sum(1 for c in checagens if c[1] == 'FALHA')} com falha.", "",
              "## Checagens", "", "| Checagem | Resultado | Detalhe |", "|---|---|---|"]
    linhas += [f"| {n} | {r} | {d} |" for n, r, d in checagens]
    if falhas:
        linhas += ["", "## Falhas", ""] + [f"- {f}" for f in falhas]
    if avisos:
        linhas += ["", "## Avisos", ""] + [f"- {a}" for a in avisos]

    linhas += ["", "## Linhas por tabela e ano", "",
               "As duas contagens precisam ser iguais: a do CSV dentro do zip do INEP e a do Parquet do pacote.", "",
               "| Tabela | Ano | Linhas no CSV do INEP | Linhas no pacote |", "|---|---|---:|---:|"]
    linhas += [f"| {r['tabela']} | {r['ano']} | {r['linhas_csv']:,} | {r['linhas']:,} |" for r in resultados]

    corrigidos = sum(r["corrigidos"] for r in resultados)
    linhas += ["", "## Acentos", "",
               f"- Valores de texto com acento no pacote: {sum(r['acentos'] for r in resultados):,}.",
               f"- Valores que vieram do INEP com acento quebrado e foram consertados: {corrigidos:,}.",
               "- Valores com acento quebrado que restaram: "
               + ("0." if not any("acento quebrado" in f for f in falhas) else "ver Falhas.")]

    ausentes = defaultdict(list)
    for r in resultados:
        for coluna in r["ausentes"]:
            ausentes[(r["tabela"], coluna)].append(r["ano"])
    agrupado = defaultdict(list)
    for (tabela, coluna), anos in ausentes.items():
        agrupado[(tabela, faixas(anos))].append(coluna)
    linhas += ["", "## Colunas que não existem em todos os anos", "",
               "Esperado: o INEP não publicou a coluna nesses anos, então ela aparece vazia (NULL).", "",
               "| Tabela | Anos sem a coluna | Colunas |", "|---|---|---|"]
    for (tabela, anos), colunas in sorted(agrupado.items()):
        perguntas = [c for c in colunas if c.startswith("Q") and c[1:4].isdigit()]
        outras = [c for c in colunas if c not in perguntas]
        texto = ", ".join(outras)
        if len(perguntas) == 1:
            texto += (", " if texto else "") + f"pergunta {perguntas[0]} do questionário"
        elif perguntas:
            texto += (", " if texto else "") + f"{len(perguntas)} perguntas do questionário ({perguntas[0]} a {perguntas[-1]})"
        linhas.append(f"| {tabela} | {anos} | {texto} |")

    (args.pacote / "relatorio_validacao.md").write_text(
        pontuar("\n".join(linhas)) + "\n", encoding="utf-8")
    (args.trabalho / "validacao.json").write_text(
        json.dumps({"checagens": checagens, "falhas": falhas, "avisos": avisos,
                    "particoes": resultados}, ensure_ascii=False, indent=1), encoding="utf-8")
    for nome, resultado, detalhe in checagens:
        print(pontuar(f"[{resultado}] {nome}: {detalhe}"))
    if falhas:
        raise SystemExit(f"{len(falhas)} falha(s). Veja {args.pacote / 'relatorio_validacao.md'}")
    print("Etapa 4 concluída sem falhas.")


if __name__ == "__main__":
    main()
