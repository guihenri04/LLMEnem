"""Aplica as correções de `correcoes.toml` e registra cada mudança.

Usado pelo 02_padronizar.py. Trabalha em duas frentes:

  * na tabela de itens (ainda em memória, `itens_base`), aplica as decisões
    manuais: anular questão, trocar gabarito, trocar habilidade;
  * no gabarito do arquivo de resultados (TX_GABARITO_*), calcula quais
    textos precisam ser trocados para ficarem de acordo com os itens.

Tudo o que muda em relação ao INEP vira uma linha do registro, que o
02_padronizar.py grava em `correcoes.csv`.
"""

from __future__ import annotations

import tomllib
from collections import Counter, defaultdict
from pathlib import Path

from comum import literal

ARQUIVO = Path(__file__).resolve().parent / "correcoes.toml"

CABECALHO = ["tabela", "ano", "caderno", "questao", "item", "coluna",
             "valor_inep", "valor_novo", "linhas_afetadas", "motivo"]

MOTIVO_ABAN_PADRAO = "Retirada pelo pacote enem_dados: os arquivos do INEP divergem"


def ler_correcoes() -> dict:
    with open(ARQUIVO, "rb") as f:
        return tomllib.load(f)


def _texto(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float):
        return repr(valor)
    return str(valor)


def _sql(valor) -> str:
    if valor is None:
        return "NULL"
    if isinstance(valor, (int, float)):
        return repr(valor)
    return literal(valor)


def aplicar_nos_itens(con, cfg: dict) -> tuple[list[list], dict[tuple, str]]:
    """Aplica as decisões manuais em `itens_base`.

    Devolve as linhas do registro e, por (ano, caderno, questão) tocado, o
    motivo: é o que autoriza levar a mesma mudança ao gabarito de resultados.
    """
    registro: list[list] = []
    manuais: dict[tuple, str] = {}

    def alterar(entrada: dict, novos: dict, leva_ao_gabarito: bool) -> None:
        ano, item = int(entrada["ano"]), entrada["item"]
        filtro = f"NU_ANO = {ano} AND CO_ITEM = {literal(item)}"
        if "provas" in entrada:
            filtro += f" AND CO_PROVA IN ({', '.join(literal(p) for p in entrada['provas'])})"
        linhas = con.execute(
            f"SELECT CO_PROVA, CO_POSICAO, {', '.join(novos)} FROM itens_base WHERE {filtro} "
            "ORDER BY CAST(CO_PROVA AS INTEGER), CO_POSICAO").fetchall()
        if not linhas:
            raise SystemExit(f"correcoes.toml: nenhuma linha de itens para o item {item} de {ano}")
        if "provas" in entrada:
            achadas = {l[0] for l in linhas}
            faltam = [p for p in entrada["provas"] if p not in achadas]
            if faltam:
                raise SystemExit(f"correcoes.toml: o item {item} de {ano} não está nos cadernos {faltam}")
        for prova, posicao, *antigos in linhas:
            for (coluna, novo), antigo in zip(novos.items(), antigos):
                if antigo != novo:
                    registro.append(["itens", ano, prova, posicao, item, coluna,
                                     _texto(antigo), _texto(novo), 1, entrada["motivo"]])
            if leva_ao_gabarito:
                manuais[(ano, prova, posicao)] = entrada["motivo"]
        atribuicoes = ", ".join(f"{c} = {_sql(v)}" for c, v in novos.items())
        con.execute(f"UPDATE itens_base SET {atribuicoes} WHERE {filtro}")

    for e in cfg.get("anular", []):
        alterar(e, {"TX_GABARITO": "X", "IN_ITEM_ABAN": 1,
                    "TX_MOTIVO_ABAN": e.get("motivo_aban", MOTIVO_ABAN_PADRAO),
                    "NU_PARAM_A": None, "NU_PARAM_B": None, "NU_PARAM_C": None}, True)
    for e in cfg.get("trocar_gabarito", []):
        alterar(e, {"TX_GABARITO": e["gabarito"]}, True)
    for e in cfg.get("trocar_habilidade", []):
        alterar(e, {"CO_HABILIDADE": int(e["habilidade"])}, False)
    return registro, manuais


def itens_de_outro_caderno(cfg: dict) -> dict[tuple, dict]:
    """(ano, caderno) -> decisão 'usar_itens_de'."""
    return {(int(e["ano"]), e["prova"]): e for e in cfg.get("usar_itens_de", [])}


def _gabarito_completo(linhas: list, area: str, tamanho: int | None) -> str | None:
    """Monta o gabarito do caderno inteiro no formato do arquivo de resultados."""
    comuns = "".join(l["gabarito"] for l in linhas if l["lingua"] is None)
    if area != "LC":
        return comuns if len(comuns) == tamanho else None
    ingles = "".join(l["gabarito"] for l in linhas if l["lingua"] == 0)
    espanhol = "".join(l["gabarito"] for l in linhas if l["lingua"] == 1)
    if tamanho == 50 and len(ingles) == len(espanhol) == 5 and len(comuns) == 40:
        return ingles + espanhol + comuns     # 5 de inglês, 5 de espanhol, 40 comuns
    if tamanho == 45 and not ingles and not espanhol and len(comuns) == 45:
        return comuns                         # 2009: sem língua estrangeira
    return None


def sincronizar_gabaritos(con, itens_do_caderno: dict, gab_result: dict,
                          manuais: dict) -> tuple[list[list], list[list], list[str]]:
    """Compara o gabarito de resultados com os itens (já corrigidos).

    Só muda o gabarito de resultados em três situações: questão anulada nos
    itens, gabarito ausente (só hifens) e questão com decisão manual. Devolve
    as linhas do registro, as trocas de texto a fazer em cada (ano, área,
    caderno) e os avisos.
    """
    por_caderno = defaultdict(list)
    for ano, prova, posicao, lingua, item, gabarito, aban, motivo in con.execute("""
            SELECT NU_ANO, CO_PROVA, CO_POSICAO, TP_LINGUA, CO_ITEM, TX_GABARITO, IN_ITEM_ABAN, TX_MOTIVO_ABAN
            FROM itens_base ORDER BY NU_ANO, CO_PROVA, CO_POSICAO, TP_LINGUA""").fetchall():
        por_caderno[(ano, prova)].append({"posicao": posicao, "lingua": lingua, "item": item,
                                          "gabarito": gabarito, "aban": aban, "motivo": motivo})

    # tamanho usual do gabarito em cada (ano, área), para preencher os ausentes
    tamanhos = defaultdict(Counter)
    for (ano, area, _), r in gab_result.items():
        for g, n in r["gabaritos"].items():
            if g and set(g) != {"-"}:
                tamanhos[(ano, area)][len(g)] += n

    registro, trocas, avisos = [], [], []
    for (ano, area, prova), r in sorted(gab_result.items(), key=lambda kv: (kv[0][0], int(kv[0][2]))):
        origem = itens_do_caderno.get((ano, prova))
        if origem is None:
            continue
        linhas = por_caderno[(ano, origem)]
        comuns = [l for l in linhas if area != "LC" or l["lingua"] is None]
        if len({l["posicao"] for l in comuns}) != len(comuns):
            continue    # mais de um item por questão (duas versões sob o mesmo código)
        if area == "LC":
            comuns = comuns[-40:]   # o começo depende da língua e o formato varia entre anos
        coluna = f"TX_GABARITO_{area}"

        for antigo, n in sorted(r["gabaritos"].items(), key=lambda kv: kv[0] or ""):
            if not antigo:
                continue
            if set(antigo) == {"-"}:
                usual = tamanhos[(ano, area)].most_common(1)
                novo = _gabarito_completo(linhas, area, usual[0][0] if usual else None)
                if novo is None:
                    avisos.append(f"{ano} caderno {prova} ({area}): gabarito ausente e não foi possível montar com os itens")
                    continue
                registro.append(["resultados", ano, prova, "", "", coluna, antigo, novo, n,
                                 "Gabarito ausente no arquivo de resultados (só hifens); "
                                 "preenchido com o gabarito do arquivo de itens."])
                trocas.append([ano, area, prova, antigo, novo, n])
                continue
            if len(antigo) < len(comuns):
                avisos.append(f"{ano} caderno {prova} ({area}): gabarito de resultados mais curto que os itens")
                continue
            cauda = list(antigo[-len(comuns):])
            mudou = False
            for i, l in enumerate(comuns):
                if cauda[i] == l["gabarito"]:
                    continue
                if (ano, origem, l["posicao"]) in manuais:
                    motivo = manuais[(ano, origem, l["posicao"])]
                elif l["gabarito"] == "X" and l["aban"] == 1:
                    motivo = (f"Questão anulada no arquivo de itens ({l['motivo'] or 'sem motivo informado'}); "
                              f"o gabarito do arquivo de resultados trazia '{cauda[i]}'.")
                else:
                    continue    # diferença sem decisão: fica como veio e o 04_validar.py acusa
                registro.append(["resultados", ano, prova, l["posicao"], l["item"] or "", coluna,
                                 cauda[i], l["gabarito"], n, motivo])
                cauda[i] = l["gabarito"]
                mudou = True
            if mudou:
                trocas.append([ano, area, prova, antigo,
                               antigo[:len(antigo) - len(comuns)] + "".join(cauda), n])
    return registro, trocas, avisos
