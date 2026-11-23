"""Lê os dicionários de dados (.xlsx) que o INEP distribui dentro de cada zip.

As planilhas têm sempre o mesmo desenho: uma linha por variável, com nome,
descrição, tamanho e tipo, seguida de uma linha por categoria (código e
rótulo) quando a variável é categórica. Este módulo transforma isso numa lista
plana, uma entrada por (variável, categoria).
"""

from __future__ import annotations

import re
from pathlib import Path

import openpyxl

# aba da planilha -> tabela bruta da etapa 1
ABAS = [
    (r"ITENS", "itens"),
    (r"PARTICIPANTES", "participantes"),
    (r"QUEST_HAB", "habitos_estudo"),
    (r"MICRODADOS|INSCRITOS", "microdados"),
    (r"RESULTADOS", "resultados"),
]

NOME_VARIAVEL = re.compile(r"[A-Z][A-Z0-9_]+")


def _texto(celula) -> str:
    if celula is None:
        return ""
    return re.sub(r"[ \t\r\n]+", " ", str(celula)).strip()


def _sem_nota_de_rodape(texto: str) -> str:
    """'Número de inscrição1' -> 'Número de inscrição' (o 1 é chamada de rodapé)."""
    texto = re.sub(r"[¹²³⁴⁵⁶⁷⁸⁹]+", "", texto)
    texto = re.sub(r"(?<=\.) \d$", "", texto)
    return re.sub(r"(?<=[^\W\d_])\d$", "", texto).strip()


def tabela_da_aba(aba: str, arquivo: str) -> str:
    if arquivo.startswith("competencias_redacao"):
        return "redacao"
    for padrao, tabela in ABAS:
        if re.search(padrao, aba, flags=re.I):
            return tabela
    raise SystemExit(f"Aba desconhecida no dicionário {arquivo}: {aba}")


def ler_planilha(caminho: Path) -> list[dict]:
    """Uma entrada por variável (categoria vazia) e uma por categoria."""
    ano = int(re.search(r"(\d{4})$", caminho.stem).group(1))
    saida = []
    wb = openpyxl.load_workbook(caminho, read_only=True, data_only=True)
    for ws in wb.worksheets:
        tabela = tabela_da_aba(ws.title, caminho.name)
        col = None          # índice da coluna "NOME DA VARIÁVEL"
        atual = None        # variável sendo lida
        for linha in ws.iter_rows(values_only=True):
            celulas = [_texto(c) for c in linha]
            if col is None:
                for i, c in enumerate(celulas):
                    if re.search(r"nome da vari", c, flags=re.I):
                        col = i
                continue
            c = (celulas[col:] + [""] * 6)[:6]
            nome, descricao, categoria, rotulo, tamanho, tipo = c
            if NOME_VARIAVEL.fullmatch(nome) and (descricao or tamanho or tipo):
                atual = {
                    "ano": ano, "tabela": tabela, "variavel": nome,
                    "descricao": _sem_nota_de_rodape(descricao),
                    "tamanho": tamanho, "tipo_inep": tipo,
                    "categorias": [],
                }
                saida.append(atual)
                if categoria or rotulo:
                    atual["categorias"].append((categoria, rotulo))
            elif atual is not None and not nome:
                if categoria or rotulo:
                    atual["categorias"].append((categoria, rotulo))
                elif descricao:
                    atual["descricao"] += " " + descricao   # descrição continua na linha de baixo
            elif nome:
                atual = None    # título de seção ou nota de rodapé
    wb.close()
    return saida


def ler_dicionarios(pasta: Path) -> list[dict]:
    arquivos = sorted(Path(pasta).glob("*.xlsx"))
    if not arquivos:
        raise SystemExit(f"Nenhum dicionário em {pasta}. Rode antes o 01_extrair_converter.py.")
    variaveis = []
    for arquivo in arquivos:
        variaveis.extend(ler_planilha(arquivo))
    return variaveis


def rotulos_das_provas(variaveis: list[dict]) -> dict[tuple[int, str], tuple[str, str]]:
    """(ano, CO_PROVA) -> (área, rótulo que o dicionário dá ao caderno).

    O rótulo é algo como 'Azul (Reaplicação)'. A área vem do nome da variável
    (CO_PROVA_MT -> MT).
    """
    rotulos = {}
    for v in variaveis:
        m = re.fullmatch(r"CO_PROVA_(CN|CH|LC|MT)", v["variavel"])
        if m:
            for codigo, rotulo in v["categorias"]:
                if codigo:
                    rotulos[(v["ano"], codigo)] = (m.group(1), rotulo)
    return rotulos
