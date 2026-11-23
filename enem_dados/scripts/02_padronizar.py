#!/usr/bin/env python3
"""Etapa 2: aplica o mapa de esquema e grava as tabelas finais do pacote.

Lê os Parquets brutos da etapa 1 (tudo texto, nomes do INEP) e, seguindo o
`esquema.toml`, grava cada tabela com nomes padronizados, tipos corretos e as
mesmas colunas em todos os anos. Para a tabela de itens, também classifica
cada caderno de prova pela aplicação (regular, reaplicação, digital).

Também aplica as correções de `correcoes.toml` (gabaritos em que os arquivos
do INEP discordam) e grava em `correcoes.csv` cada valor alterado.

Para se algum arquivo do INEP tiver uma coluna que o mapa não conhece.
"""

from __future__ import annotations

import csv
import json
import re
import shutil
import sys
import unicodedata
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comum import (PARQUET_OPCOES, argumentos, aspas, conectar, ler_esquema,  # noqa: E402
                   ler_manifesto, literal, nome_questionario, sql_corrige_texto)
from correcoes import (CABECALHO, aplicar_nos_itens, itens_de_outro_caderno,  # noqa: E402
                       ler_correcoes, sincronizar_gabaritos)
from dicionarios_inep import ler_dicionarios, rotulos_das_provas  # noqa: E402

COLUNAS_PROVAS = [
    ("NU_ANO", "inteiro"), ("CO_PROVA", "codigo"), ("SG_AREA", "codigo"), ("TX_COR", "texto"),
    ("TX_DESCRICAO_PROVA", "texto"), ("TP_APLICACAO", "codigo"), ("TP_FONTE_APLICACAO", "codigo"),
    ("QT_ITENS", "inteiro"), ("CO_PROVA_ITENS", "codigo"), ("QT_PARTICIPANTES", "inteiro"),
]

TIPOS_SQL = {
    "codigo": "VARCHAR", "texto": "VARCHAR", "vetor": "VARCHAR",
    "inteiro": "INTEGER", "indicador": "TINYINT", "decimal": "DOUBLE",
}


def expressao(tipo: str, coluna_bruta: str) -> str:
    """SQL que converte uma coluna bruta (sempre texto) para o tipo do esquema."""
    q = aspas(coluna_bruta)
    limpo = f"nullif(trim({q}), '')"
    if tipo == "vetor":
        return q
    if tipo == "codigo":
        return limpo
    if tipo == "texto":
        return sql_corrige_texto(q)
    if tipo in ("inteiro", "indicador", "decimal"):
        # CAST (e não TRY_CAST): valor que não é número interrompe a etapa
        return f"CAST({limpo} AS {TIPOS_SQL[tipo]})"
    raise SystemExit(f"Tipo desconhecido no esquema: {tipo}")


# --- plano: de qual arquivo bruto sai cada (tabela, ano) -------------------

def planejar(esquema: dict, manifesto: dict) -> tuple[list[dict], dict[str, list]]:
    brutos = {(r["tabela"], r["ano"]): r for r in manifesto.values()}
    anos = sorted({r["ano"] for r in manifesto.values()})
    plano = []
    consumidas = defaultdict(set)   # arquivo bruto -> colunas usadas por alguma tabela

    for nome, tabela in esquema["tabelas"].items():
        tipos = dict(tabela["colunas"])
        for ano in anos:
            fontes = [f for f in tabela["fontes"]
                      if f.get("desde", 0) <= ano <= f.get("ate", 9999)
                      and (f["bruta"], ano) in brutos]
            if not fontes:
                continue
            if len(fontes) > 1:
                raise SystemExit(f"{nome} {ano}: mais de uma fonte no esquema")
            bruto = brutos[(fontes[0]["bruta"], ano)]
            renomear = tabela.get("renomear", {}).get(str(ano), {})
            mapa = {}   # coluna padronizada -> coluna bruta
            for coluna in bruto["colunas"]:
                if coluna.startswith("_SEM_NOME_"):
                    continue
                destino = renomear.get(coluna, coluna)
                if destino not in tipos:
                    destino = nome_questionario(coluna) if tabela.get("questionario") else None
                    if destino is None:
                        continue
                if destino in mapa:
                    raise SystemExit(f"{nome} {ano}: {mapa[destino]} e {coluna} viram a mesma coluna {destino}")
                mapa[destino] = coluna
                consumidas[bruto["nome"]].add(coluna)
            plano.append({"tabela": nome, "ano": ano, "bruto": bruto["nome"],
                          "parquet_bruto": bruto["parquet"], "mapa": mapa,
                          "linhas_bruto": bruto["linhas_parquet"]})

    # toda coluna de todo arquivo do INEP precisa ir para alguma tabela
    sobras = []
    for bruto in manifesto.values():
        for coluna in bruto["colunas"]:
            if not coluna.startswith("_SEM_NOME_") and coluna not in consumidas[bruto["nome"]]:
                sobras.append(f"{bruto['nome']}: {coluna}")
    if sobras:
        raise SystemExit(
            "Colunas do INEP que o esquema.toml não conhece (acrescente-as a uma tabela, "
            "ou a 'renomear' se for só um nome diferente):\n  " + "\n  ".join(sobras))

    # lista final de colunas de cada tabela: as do esquema, depois o questionário
    colunas = {}
    for nome, tabela in esquema["tabelas"].items():
        lista = [(c, t) for c, t in tabela["colunas"]]
        if tabela.get("questionario"):
            fixas = {c for c, _ in lista}
            perguntas = sorted({d for p in plano if p["tabela"] == nome
                                for d in p["mapa"] if d not in fixas})
            lista += [(q, "codigo") for q in perguntas]
        colunas[nome] = lista
    return plano, colunas


def sql_selecao(tarefa: dict, colunas: list, trabalho: Path) -> str:
    # trocas de gabarito decididas em correcoes.py: (área, caderno, texto antigo, texto novo)
    trocas = defaultdict(list)
    for area, prova, antigo, novo in tarefa.get("trocas", []):
        trocas[f"TX_GABARITO_{area}"].append((f"CO_PROVA_{area}", prova, antigo, novo))
    partes = []
    for nome, tipo in colunas:
        if nome in tarefa["mapa"] and nome in trocas:
            valor = expressao(tipo, tarefa["mapa"][nome])
            casos = " ".join(
                f"WHEN {expressao('codigo', tarefa['mapa'][coluna_prova])} = {literal(prova)} "
                f"AND {valor} = {literal(antigo)} THEN {literal(novo)}"
                for coluna_prova, prova, antigo, novo in trocas[nome])
            partes.append(f"CASE {casos} ELSE {valor} END AS {aspas(nome)}")
        elif nome in tarefa["mapa"]:
            partes.append(f"{expressao(tipo, tarefa['mapa'][nome])} AS {aspas(nome)}")
        elif nome == "NU_ANO":
            partes.append(f"CAST({tarefa['ano']} AS INTEGER) AS {aspas(nome)}")
        else:
            partes.append(f"CAST(NULL AS {TIPOS_SQL[tipo]}) AS {aspas(nome)}")
    origem = literal(str(trabalho / tarefa["parquet_bruto"]))
    return f"SELECT {', '.join(partes)} FROM read_parquet({origem})"


def gravar_particao(tarefa: dict, colunas: list, args) -> dict:
    con = conectar(args)
    origem = literal(str(args.trabalho / tarefa["parquet_bruto"]))

    # colunas sem nome (cabeçalho terminando em ';') só podem ser descartadas se vazias
    sem_nome = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet({origem})").fetchall()
                if r[0].startswith("_SEM_NOME_")]
    for coluna in sem_nome:
        if con.execute(f"SELECT count({aspas(coluna)}) FROM read_parquet({origem})").fetchone()[0]:
            raise SystemExit(f"{tarefa['bruto']}: coluna sem nome no cabeçalho tem dados")

    pasta = args.pacote / tarefa["tabela"] / f"ano={tarefa['ano']}"
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"{tarefa['tabela']}_{tarefa['ano']}.parquet"
    parcial = destino.with_suffix(".parquet.parcial")
    con.execute(f"COPY ({sql_selecao(tarefa, colunas, args.trabalho)}) "
                f"TO {literal(str(parcial))} ({PARQUET_OPCOES})")
    linhas = con.execute(f"SELECT count(*) FROM read_parquet({literal(str(parcial))})").fetchone()[0]
    con.close()
    parcial.replace(destino)
    return {**tarefa, "linhas": linhas, "arquivo": str(destino.relative_to(args.pacote)),
            "colunas_sem_nome_descartadas": sem_nome}


# --- itens: tabela única e classificação dos cadernos ----------------------

def sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def aplicacao_do_rotulo(rotulo: str, regras: dict) -> str:
    normal = sem_acento(rotulo).lower()
    for padrao, valor in regras["regras"]:
        if re.search(padrao, normal):
            return valor
    return regras["padrao"]


def familias(conjuntos: dict[str, set]) -> dict[str, int]:
    """Agrupa cadernos que têm os mesmos itens (pelo menos metade em comum).

    Cadernos de cores diferentes da mesma aplicação trazem os mesmos itens em
    outra ordem, então caem na mesma família.
    """
    pai = {p: p for p in conjuntos}

    def raiz(p):
        while pai[p] != p:
            pai[p] = pai[pai[p]]
            p = pai[p]
        return p

    provas = sorted(conjuntos)
    for i, a in enumerate(provas):
        for b in provas[i + 1:]:
            comum = len(conjuntos[a] & conjuntos[b])
            if comum and comum >= 0.5 * min(len(conjuntos[a]), len(conjuntos[b])):
                pai[raiz(a)] = raiz(b)
    raizes = sorted({raiz(p) for p in provas})
    return {p: raizes.index(raiz(p)) for p in provas}


AREAS = ["CN", "CH", "LC", "MT"]


def chave_gabarito(gabarito: str, area: str) -> str:
    """Parte do gabarito que identifica o caderno.

    Em Linguagens o começo do gabarito depende da língua estrangeira (e o
    formato mudou ao longo dos anos), então valem só as 40 últimas questões.
    """
    return gabarito[-40:] if area == "LC" else gabarito


def gabaritos_dos_itens(con) -> tuple[dict[tuple, str], dict[tuple, str]]:
    """Por (ano, área, prova): o gabarito montado com os itens, na ordem das
    questões, e a sequência de códigos de item na mesma ordem."""
    linhas = con.execute("""
        SELECT NU_ANO, SG_AREA, CO_PROVA,
               string_agg(TX_GABARITO, '' ORDER BY CO_POSICAO)
                   FILTER (WHERE SG_AREA <> 'LC' OR TP_LINGUA IS NULL),
               string_agg(coalesce(CO_ITEM, '?'), ',' ORDER BY CO_POSICAO, TP_LINGUA)
        FROM itens_base GROUP BY ALL
    """).fetchall()
    gabaritos = {(ano, area, prova): chave_gabarito(g, area) for ano, area, prova, g, _ in linhas if g}
    sequencias = {(ano, area, prova): seq for ano, area, prova, _, seq in linhas}
    return gabaritos, sequencias


def gabaritos_dos_resultados(con, plano: list, trabalho: Path) -> dict[tuple, dict]:
    """(ano, área, prova) -> número de participantes, gabaritos vistos (texto completo
    com contagem) e a chave de cada um."""
    saida = {}
    for t in plano:
        if t["tabela"] != "resultados":
            continue
        origem = literal(str(trabalho / t["parquet_bruto"]))
        partes = []
        for area in AREAS:
            prova, gabarito = t["mapa"].get(f"CO_PROVA_{area}"), t["mapa"].get(f"TX_GABARITO_{area}")
            if prova and gabarito:
                partes.append(f"SELECT {literal(area)} AS area, nullif(trim({aspas(prova)}), '') AS prova, "
                              f"{aspas(gabarito)} AS gabarito, count(*) AS n "
                              f"FROM read_parquet({origem}) GROUP BY ALL")
        if not partes:
            continue
        for area, prova, gabarito, n in con.execute(" UNION ALL ".join(partes)).fetchall():
            if prova is None:
                continue
            d = saida.setdefault((t["ano"], area, prova),
                                 {"participantes": 0, "chaves": set(), "gabaritos": {}})
            d["participantes"] += n
            d["gabaritos"][gabarito] = d["gabaritos"].get(gabarito, 0) + n
            if gabarito:
                d["chaves"].add(chave_gabarito(gabarito, area))
    return saida


def classificar_provas(con, rotulos: dict, regras: dict, gab_result: dict,
                       outro_caderno: dict) -> tuple[list[tuple], dict, list[list]]:
    """Devolve as linhas da tabela `provas`, um resumo para o relatório de
    validação e as linhas do registro de correções (cadernos cujos itens
    estão sob outro código por decisão manual)."""
    linhas = con.execute("""
        SELECT NU_ANO, SG_AREA, CO_PROVA, min(TX_COR), count(DISTINCT TX_COR),
               count(*), list(DISTINCT CO_ITEM)
        FROM itens_base GROUP BY ALL ORDER BY ALL
    """).fetchall()
    gab_itens, seq_itens = gabaritos_dos_itens(con)

    avisos = []
    por_grupo = defaultdict(dict)
    info = {}
    for ano, area, prova, cor, n_cores, n, itens in linhas:
        if (ano, prova) in info:
            raise SystemExit(f"{ano}: código de prova {prova} usado em mais de uma área")
        por_grupo[(ano, area)][prova] = set(itens)
        info[(ano, prova)] = (area, cor, n)
        if n_cores > 1:
            avisos.append(f"{ano} prova {prova}: mais de um valor de TX_COR")

    # todos os cadernos conhecidos: os dos itens, os do dicionário e os dos participantes
    areas = {(ano, prova): area for (ano, prova), (area, _, _) in info.items()}
    for (ano, prova), (area, _) in rotulos.items():
        if areas.setdefault((ano, prova), area) != area:
            avisos.append(f"{ano} prova {prova}: área diferente nos itens e no dicionário")
    for (ano, area, prova) in gab_result:
        if areas.setdefault((ano, prova), area) != area:
            avisos.append(f"{ano} prova {prova}: área diferente nos itens e nos resultados")

    # Caderno sem itens: procura, entre os cadernos com itens do mesmo ano e
    # área, um que tenha exatamente o mesmo gabarito. Acontece em 2025, quando
    # os cadernos de Belém aparecem nos resultados com um código e nos itens
    # com outro.
    equivalente = {}
    for (ano, prova), area in areas.items():
        if (ano, prova) in info:
            continue
        chaves = gab_result.get((ano, area, prova), {}).get("chaves", set())
        if len(chaves) != 1:
            continue
        chave = next(iter(chaves))
        iguais = [q for q in por_grupo.get((ano, area), {}) if gab_itens.get((ano, area, q)) == chave]
        if not iguais:
            continue
        # Vários cadernos podem ter o mesmo gabarito: os adaptados seguem a
        # ordem de uma das cores, às vezes trocando um item. Se os candidatos
        # não trazem todos os mesmos itens, ficam só os da mesma cor do rótulo.
        if len({seq_itens[(ano, area, q)] for q in iguais}) > 1 and (ano, prova) in rotulos:
            cor = sem_acento(rotulos[(ano, prova)][1]).lower()[:3]
            iguais = [q for q in iguais if sem_acento(info[(ano, q)][1] or "").lower()[:3] == cor]
        if iguais and len({seq_itens[(ano, area, q)] for q in iguais}) == 1:
            equivalente[(ano, prova)] = min(iguais, key=int)
        else:
            avisos.append(f"{ano} prova {prova}: mais de um caderno com o mesmo gabarito e itens diferentes")

    def aplicacao_rotulada(ano, prova):
        return aplicacao_do_rotulo(rotulos[(ano, prova)][1], regras) if (ano, prova) in rotulos else None

    saida = {}
    for (ano, area), conjuntos in sorted(por_grupo.items()):
        fam = familias(conjuntos)
        aplic_familia = defaultdict(set)
        for prova in conjuntos:
            if aplicacao_rotulada(ano, prova):
                aplic_familia[fam[prova]].add(aplicacao_rotulada(ano, prova))
        for (a, sem_itens), com_itens in equivalente.items():
            if a == ano and com_itens in conjuntos and aplicacao_rotulada(a, sem_itens):
                aplic_familia[fam[com_itens]].add(aplicacao_rotulada(a, sem_itens))
        for prova in conjuntos:
            if (ano, prova) in rotulos:
                saida[(ano, prova)] = (aplicacao_rotulada(ano, prova), "dicionario")
                continue
            candidatas = aplic_familia[fam[prova]]
            if len(candidatas) == 1:
                aplicacao = next(iter(candidatas))
            elif candidatas == {"regular", "digital"}:
                # em 2021 e 2022 a prova digital usou os mesmos itens da impressa;
                # todo caderno digital tem rótulo, então o que sobra é impresso
                aplicacao = "regular"
            else:
                aplicacao = None
                if candidatas:
                    avisos.append(f"{ano} prova {prova}: família com aplicações {sorted(candidatas)}")
            saida[(ano, prova)] = (aplicacao, "inferida" if aplicacao else None)

    tabela = []
    registro = []
    for (ano, prova), decisao in outro_caderno.items():
        if (ano, prova) not in areas or (ano, decisao["usar"]) not in info:
            raise SystemExit(f"correcoes.toml: usar_itens_de {ano} {prova} -> {decisao['usar']} cita caderno inexistente")
    for (ano, prova), area in sorted(areas.items(), key=lambda kv: (kv[0][0], int(kv[0][1]))):
        _, cor, n = info.get((ano, prova), (area, None, 0))
        rotulo = rotulos.get((ano, prova), (None, None))[1]
        if (ano, prova) in saida:
            aplicacao, fonte = saida[(ano, prova)]
        else:
            aplicacao = aplicacao_rotulada(ano, prova)
            fonte = "dicionario" if aplicacao else None
        resultado = gab_result.get((ano, area, prova), {"participantes": 0})
        com_itens = prova if (ano, prova) in info else equivalente.get((ano, prova))
        if (ano, prova) in outro_caderno:
            decisao = outro_caderno[(ano, prova)]
            registro.append(["provas", ano, prova, "", "", "CO_PROVA_ITENS",
                             com_itens or "", decisao["usar"], 1, decisao["motivo"]])
            com_itens = decisao["usar"]
        tabela.append((ano, prova, area, cor, rotulo, aplicacao, fonte, n,
                       com_itens, resultado["participantes"]))
    resumo = {"avisos_provas": avisos,
              "provas_equivalentes": {f"{a}/{p}": q for (a, p), q in sorted(equivalente.items())}}
    return tabela, resumo, registro


def gravar_itens(esquema: dict, plano: list, colunas: dict, args) -> dict:
    con = conectar(args)
    tarefas = [t for t in plano if t["tabela"] == "itens"]
    uniao = " UNION ALL ".join(sql_selecao(t, colunas["itens"], args.trabalho) for t in tarefas)
    con.execute(f"CREATE TABLE itens_base AS {uniao}")

    # correções manuais nos itens, antes de classificar e de comparar gabaritos
    cfg = ler_correcoes()
    registro, manuais = aplicar_nos_itens(con, cfg)

    rotulos = rotulos_das_provas(ler_dicionarios(args.trabalho / "dicionarios"))
    gab_result = gabaritos_dos_resultados(con, plano, args.trabalho)
    linhas, resumo, registro_provas = classificar_provas(
        con, rotulos, esquema["aplicacao"], gab_result, itens_de_outro_caderno(cfg))

    # gabarito do arquivo de resultados: fica de acordo com os itens corrigidos
    itens_do_caderno = {(l[0], l[1]): l[8] for l in linhas if l[8]}
    registro_gabaritos, trocas, avisos_gabaritos = sincronizar_gabaritos(
        con, itens_do_caderno, gab_result, manuais)
    resumo["avisos_provas"] += avisos_gabaritos
    registro = registro + registro_provas + registro_gabaritos
    args.pacote.mkdir(parents=True, exist_ok=True)
    with open(args.pacote / "correcoes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CABECALHO)
        w.writerows(registro)
    tipos_provas = ", ".join(f"{aspas(c)} {TIPOS_SQL[t]}" for c, t in COLUNAS_PROVAS)
    con.execute(f"CREATE TABLE provas ({tipos_provas})")
    con.executemany(f"INSERT INTO provas VALUES ({', '.join('?' * len(COLUNAS_PROVAS))})", linhas)

    for nome in ("itens", "provas"):
        (args.pacote / nome).mkdir(parents=True, exist_ok=True)
    base = ", ".join("i." + aspas(c) for c, _ in colunas["itens"])
    con.execute(f"""
        COPY (
            SELECT {base}, p.TX_DESCRICAO_PROVA, p.TP_APLICACAO, p.TP_FONTE_APLICACAO
            FROM itens_base i LEFT JOIN provas p USING (NU_ANO, CO_PROVA)
            ORDER BY i.NU_ANO, CAST(i.CO_PROVA AS INTEGER), i.CO_POSICAO, i.TP_LINGUA NULLS FIRST, i.CO_ITEM
        ) TO {literal(str(args.pacote / 'itens' / 'itens.parquet'))} ({PARQUET_OPCOES})""")
    con.execute(f"""
        COPY (SELECT * FROM provas ORDER BY NU_ANO, CAST(CO_PROVA AS INTEGER))
        TO {literal(str(args.pacote / 'provas' / 'provas.parquet'))} ({PARQUET_OPCOES})""")
    n_itens = con.execute("SELECT count(*) FROM itens_base").fetchone()[0]
    con.close()
    return {
        "itens": [{**t, "arquivo": "itens/itens.parquet"} for t in tarefas],
        "linhas_itens": n_itens, "linhas_provas": len(linhas), **resumo,
        "correcoes": len(registro), "trocas_gabarito": trocas,
    }


def main() -> None:
    p = argumentos(__doc__.split("\n")[0])
    p.add_argument("--paralelo", type=int, default=1, help="quantas partições gravar ao mesmo tempo")
    p.add_argument("--so", default=None, help="grava só as tabelas cujo nome contém este texto")
    args = p.parse_args()

    esquema = ler_esquema()
    manifesto = ler_manifesto(args.trabalho)
    plano, colunas = planejar(esquema, manifesto)

    def quero(tabela: str) -> bool:
        return args.so is None or args.so in tabela

    resumo_caminho = args.trabalho / "padronizacao.json"
    resumo = {"particoes": {}, "colunas": {}}
    if args.so and resumo_caminho.exists():
        resumo = json.loads(resumo_caminho.read_text(encoding="utf-8"))

    # as pastas das tabelas são saída deste script: recomeça do zero
    for tabela in list(esquema["tabelas"]) + ["provas"]:
        if quero(tabela) or (tabela == "provas" and quero("itens")):
            shutil.rmtree(args.pacote / tabela, ignore_errors=True)

    if quero("itens"):
        r = gravar_itens(esquema, plano, colunas, args)
        for t in r.pop("itens"):
            resumo["particoes"][f"itens/{t['ano']}"] = t
        resumo["itens"] = r
        print(f"ok itens: {r['linhas_itens']:,} linhas; provas: {r['linhas_provas']:,}; "
              f"correções registradas: {r['correcoes']}", flush=True)
    elif "itens" not in resumo:
        raise SystemExit("Rode antes a tabela de itens: as correções de gabarito saem dela.")

    tarefas = [t for t in plano if t["tabela"] != "itens" and quero(t["tabela"])]
    tarefas.sort(key=lambda t: -t["linhas_bruto"])
    for t in tarefas:
        if t["tabela"] == "resultados":
            t["trocas"] = [x[1:5] for x in resumo["itens"]["trocas_gabarito"] if x[0] == t["ano"]]
    falhas = []
    with ProcessPoolExecutor(max_workers=args.paralelo) as pool:
        futuros = {pool.submit(gravar_particao, t, colunas[t["tabela"]], args): t for t in tarefas}
        for futuro in as_completed(futuros):
            t = futuros[futuro]
            try:
                r = futuro.result()
            except Exception as erro:  # noqa: BLE001 - relata e segue com as outras
                falhas.append(f"{t['tabela']} {t['ano']}")
                print(f"FALHOU {t['tabela']} {t['ano']}: {erro}", flush=True)
                continue
            resumo["particoes"][f"{r['tabela']}/{r['ano']}"] = r
            sinal = "ok" if r["linhas"] == r["linhas_bruto"] else "LINHAS DIFERENTES"
            print(f"{sinal} {r['tabela']} {r['ano']}: {r['linhas']:,} linhas", flush=True)

    derivadas = esquema["tabelas"]["itens"].get("derivadas", {})
    resumo["colunas"] = {t: [list(c) for c in cs] for t, cs in colunas.items()}
    resumo["colunas"]["itens"] += [[n, d["tipo"]] for n, d in derivadas.items()]
    resumo["colunas"]["provas"] = [list(c) for c in COLUNAS_PROVAS]
    resumo_caminho.write_text(json.dumps(resumo, ensure_ascii=False, indent=1), encoding="utf-8")

    if falhas:
        raise SystemExit(f"Falharam: {falhas}")
    print("Etapa 2 concluída.")


if __name__ == "__main__":
    main()
