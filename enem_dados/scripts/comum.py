"""Caminhos, leitura do mapa de esquema e utilidades usadas por todos os scripts."""

from __future__ import annotations

import argparse
import json
import re
import tomllib
from pathlib import Path

import duckdb

SCRIPTS = Path(__file__).resolve().parent
PACOTE = SCRIPTS.parent
RAIZ = PACOTE.parent
ESQUEMA = SCRIPTS / "esquema.toml"

PARQUET_OPCOES = "FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 500000"


def argumentos(descricao: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=descricao)
    p.add_argument("--zips", type=Path, default=RAIZ / "data" / "microdados_enem",
                   help="pasta com os zips baixados do INEP")
    p.add_argument("--trabalho", type=Path, default=RAIZ / "data" / "trabalho",
                   help="pasta de arquivos intermediários (pode ser apagada depois)")
    p.add_argument("--pacote", type=Path, default=PACOTE,
                   help="pasta onde o pacote final é gravado")
    p.add_argument("--threads", type=int, default=8, help="threads do DuckDB por tarefa")
    p.add_argument("--memoria", default="24GB", help="limite de memória do DuckDB por tarefa")
    return p


def conectar(args) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    tmp = Path(args.trabalho) / "tmp_duckdb"
    tmp.mkdir(parents=True, exist_ok=True)
    con.execute(f"SET threads = {int(args.threads)}")
    con.execute(f"SET memory_limit = '{args.memoria}'")
    con.execute(f"SET temp_directory = '{tmp}'")
    return con


def ler_esquema() -> dict:
    with open(ESQUEMA, "rb") as f:
        return tomllib.load(f)


def ler_manifesto(trabalho: Path) -> dict:
    caminho = Path(trabalho) / "manifesto.json"
    if not caminho.exists():
        raise SystemExit(f"Não achei {caminho}. Rode antes o 01_extrair_converter.py.")
    return json.loads(caminho.read_text(encoding="utf-8"))


def aspas(nome: str) -> str:
    """Identificador SQL entre aspas duplas."""
    return '"' + nome.replace('"', '""') + '"'


def literal(texto: str) -> str:
    """Literal de texto SQL."""
    return "'" + str(texto).replace("'", "''") + "'"


def pontuar(texto: str) -> str:
    """Troca o separador de milhar de vírgula para ponto: '51,180 linhas' -> '51.180 linhas'."""
    return re.sub(r"(?<=\d),(?=\d{3}(?!\d))", ".", texto)


def nome_questionario(coluna: str) -> str | None:
    """Q1, Q01 e Q001 viram Q001; Q025A continua Q025A. Devolve None se não for do questionário."""
    m = re.fullmatch(r"Q0*(\d{1,3})([A-Z]?)", coluna)
    return f"Q{int(m.group(1)):03d}{m.group(2)}" if m else None


# --- correção de texto duplamente codificado -------------------------------
# Alguns valores vêm do INEP com UTF-8 lido como Latin-1 ("NÃ£o" em vez de
# "Não"). A troca abaixo desfaz isso, sequência por sequência.

def _pares_mojibake() -> list[tuple[str, str]]:
    pares = []
    for codigo in range(0xA0, 0x100):
        certo = chr(codigo)
        try:
            errado = certo.encode("utf-8").decode("cp1252")
        except UnicodeDecodeError:
            errado = certo.encode("utf-8").decode("latin-1")
        pares.append((errado, certo))
    # as sequências mais longas primeiro não fazem diferença aqui (todas têm 2
    # caracteres), mas "Ã" seguido de espaço duro precisa vir antes do resto
    return sorted(pares, key=lambda p: p[0], reverse=True)


MOJIBAKE = _pares_mojibake()
MOJIBAKE_REGEX = "[ÃÂ][\u0080-¿ŒœŠšŸŽžƒˆ˜–-›€™]"


def sql_corrige_texto(expr: str) -> str:
    """Expressão SQL que tira espaços das pontas, troca vazio por NULL e desfaz mojibake."""
    troca = f"trim({expr})"
    cadeia = troca
    for errado, certo in MOJIBAKE:
        cadeia = f"replace({cadeia}, {literal(errado)}, {literal(certo)})"
    return (f"nullif(CASE WHEN regexp_matches({troca}, {literal(MOJIBAKE_REGEX)}) "
            f"THEN {cadeia} ELSE {troca} END, '')")
