#!/usr/bin/env python3
"""Etapa 3: gera a tabela com uma linha por item (CO_ITEM).

Na tabela `itens` o mesmo item aparece uma vez em cada caderno em que foi
usado (uma por cor, mais os cadernos adaptados, e às vezes em mais de um
ano). Aqui cada item vira uma linha só, com gabarito, habilidade, parâmetros
da TRI e marcações de onde ele foi aplicado.

Antes de juntar, confere se as aparições do mesmo item concordam entre si.
Quando discordam, fica na linha a versão mais frequente, o item é marcado
com IN_DIVERGENTE = 1 e todas as versões vão para `itens_divergentes.csv`.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comum import PARQUET_OPCOES, argumentos, conectar, ler_esquema, literal  # noqa: E402
from correcoes import ler_correcoes  # noqa: E402

# o que precisa ser igual em todas as aparições do mesmo item
ATRIBUTOS = ["SG_AREA", "TP_LINGUA", "TX_GABARITO", "CO_HABILIDADE",
             "NU_PARAM_A", "NU_PARAM_B", "NU_PARAM_C", "IN_ITEM_ABAN", "TX_MOTIVO_ABAN"]


def main() -> None:
    args = argumentos(__doc__.split("\n")[0]).parse_args()
    esquema = ler_esquema()
    aplicacoes = [esquema["aplicacao"]["padrao"]] + [v for _, v in esquema["aplicacao"]["regras"]]

    con = conectar(args)
    itens = args.pacote / "itens" / "itens.parquet"
    if not itens.exists():
        raise SystemExit(f"Não achei {itens}. Rode antes o 02_padronizar.py.")
    # Em alguns anos o INEP não informa a habilidade (2009, 2010 e parte de
    # 2013 a 2015). Quando o mesmo item aparece em outro ano com a habilidade
    # preenchida, e só existe um valor, ele é aproveitado; isso não conta
    # como divergência.
    con.execute(f"""
        CREATE TABLE itens AS
        SELECT * REPLACE (coalesce(CO_HABILIDADE,
            CASE WHEN min(CO_HABILIDADE) OVER item = max(CO_HABILIDADE) OVER item
                 THEN min(CO_HABILIDADE) OVER item END) AS CO_HABILIDADE)
        FROM read_parquet({literal(str(itens))})
        WHERE CO_ITEM IS NOT NULL   -- em 2009 há um item anulado sem código
        WINDOW item AS (PARTITION BY CO_ITEM)
    """)

    desconhecidas = con.execute(
        "SELECT DISTINCT TP_APLICACAO FROM itens WHERE TP_APLICACAO IS NOT NULL "
        f"AND TP_APLICACAO NOT IN ({', '.join(literal(a) for a in aplicacoes)})").fetchall()
    if desconhecidas:
        raise SystemExit(f"TP_APLICACAO com valor fora do esquema: {desconhecidas}")

    # Correções marcadas com so_neste_caderno em correcoes.toml mexem numa
    # linha por problema do caderno, não da questão. Essas linhas não entram
    # na comparação de versões: o item continua valendo o que vale nos demais.
    con.execute("CREATE TABLE so_do_caderno (NU_ANO INTEGER, CO_PROVA VARCHAR, CO_ITEM VARCHAR)")
    cfg = ler_correcoes()
    for entrada in cfg.get("anular", []) + cfg.get("trocar_gabarito", []):
        if entrada.get("so_neste_caderno"):
            con.executemany("INSERT INTO so_do_caderno VALUES (?, ?, ?)",
                            [(int(entrada["ano"]), p, entrada["item"]) for p in entrada["provas"]])

    attrs = ", ".join(ATRIBUTOS)
    # cada combinação distinta de atributos de um item é uma "versão"
    con.execute(f"""
        CREATE TABLE versoes AS
        SELECT CO_ITEM, {attrs},
               count(*) AS QT_LINHAS,
               count(DISTINCT (NU_ANO, CO_PROVA)) AS QT_PROVAS,
               min(NU_ANO) AS NU_ANO_PRIMEIRO,
               string_agg(DISTINCT CAST(NU_ANO AS VARCHAR), ';' ORDER BY CAST(NU_ANO AS VARCHAR)) AS TX_ANOS,
               string_agg(DISTINCT CO_PROVA, ';' ORDER BY CO_PROVA) AS TX_PROVAS
        FROM itens ANTI JOIN so_do_caderno USING (NU_ANO, CO_PROVA, CO_ITEM)
        GROUP BY CO_ITEM, {attrs}
    """)
    # a versão que fica: a mais frequente; no empate, a do ano mais antigo
    con.execute(f"""
        CREATE TABLE escolhida AS
        SELECT * EXCLUDE (ordem) FROM (
            SELECT CO_ITEM, {attrs},
                   count(*) OVER (PARTITION BY CO_ITEM) AS QT_VERSOES,
                   row_number() OVER (PARTITION BY CO_ITEM
                       ORDER BY QT_LINHAS DESC, NU_ANO_PRIMEIRO, TX_PROVAS) AS ordem
            FROM versoes)
        WHERE ordem = 1
    """)

    marcas = ",\n               ".join(
        f"CAST(max(CASE WHEN TP_APLICACAO = {literal(a)} THEN 1 ELSE 0 END) AS TINYINT) "
        f"AS IN_APLICACAO_{a.upper()}" for a in aplicacoes)
    destino = args.pacote / "itens_unicos"
    destino.mkdir(parents=True, exist_ok=True)
    con.execute(f"""
        COPY (
            SELECT e.CO_ITEM, e.{", e.".join(ATRIBUTOS)},
                   r.* EXCLUDE (CO_ITEM),
                   CAST(e.QT_VERSOES AS INTEGER) AS QT_VERSOES,
                   CAST(e.QT_VERSOES > 1 AS TINYINT) AS IN_DIVERGENTE
            FROM escolhida e JOIN (
                SELECT CO_ITEM,
                       max(IN_ITEM_ADAPTADO) AS IN_ITEM_ADAPTADO,
                       min(IN_ITEM_ADAPTADO) AS IN_SOMENTE_ADAPTADO,
               {marcas},
                       CAST(max(CASE WHEN TP_APLICACAO IS NULL THEN 1 ELSE 0 END) AS TINYINT)
                           AS IN_APLICACAO_DESCONHECIDA,
                       min(NU_ANO) AS NU_ANO_PRIMEIRO,
                       max(NU_ANO) AS NU_ANO_ULTIMO,
                       string_agg(DISTINCT CAST(NU_ANO AS VARCHAR), ';' ORDER BY CAST(NU_ANO AS VARCHAR)) AS TX_ANOS,
                       CAST(count(DISTINCT (NU_ANO, CO_PROVA)) AS INTEGER) AS QT_PROVAS
                FROM itens GROUP BY CO_ITEM) r USING (CO_ITEM)
            ORDER BY NU_ANO_PRIMEIRO, e.SG_AREA, CAST(e.CO_ITEM AS BIGINT)
        ) TO {literal(str(destino / 'itens_unicos.parquet'))} ({PARQUET_OPCOES})
    """)

    con.execute(f"""
        COPY (
            SELECT v.CO_ITEM, v.{", v.".join(ATRIBUTOS)}, v.QT_LINHAS, v.QT_PROVAS, v.TX_ANOS, v.TX_PROVAS
            FROM versoes v JOIN escolhida e USING (CO_ITEM)
            WHERE e.QT_VERSOES > 1
            ORDER BY CAST(v.CO_ITEM AS BIGINT), v.QT_LINHAS DESC
        ) TO {literal(str(destino / 'itens_divergentes.csv'))} (HEADER, DELIMITER ',')
    """)

    total, divergentes = con.execute(
        "SELECT count(*), count(*) FILTER (WHERE QT_VERSOES > 1) FROM escolhida").fetchone()
    codigos = con.execute("SELECT count(DISTINCT CO_ITEM) FROM itens").fetchone()[0]
    if total != codigos:
        raise SystemExit(f"itens_unicos ficou com {total} itens para {codigos} códigos")
    print(f"ok itens_unicos: {total:,} itens; {divergentes} com versões divergentes "
          f"(listados em itens_unicos/itens_divergentes.csv)")
    print("Etapa 3 concluída.")


if __name__ == "__main__":
    main()
