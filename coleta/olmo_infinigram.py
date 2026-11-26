"""Cada questão do ENEM aparece nos dados de treino do OLMo 2 32B Instruct?

Consulta a API pública do infini-gram (https://api.infini-gram.io/), que conta
ocorrências exatas de sequências de tokens (tokenizador do Llama 2) em todo o
corpus de treino do modelo (índice `v4_olmo-2-0325-32b-instruct_llama`: pré-treino
OLMo-mix-1124 + dados de pós-treino). Para cada questão de 2018 a 2025 monta
trechos exatos do texto e conta quantas vezes cada um ocorre.

Trechos (todos sem as descrições de figura entre colchetes, que não estavam na
prova impressa, e sem linhas de fonte/referência, que existem na web
independentemente da prova):

  CMD    cauda do comando da questão (última linha do enunciado, até 20 palavras;
         se ficar curta, completa com a linha anterior)
  CRZ_*  cruzamento comando -> alternativa A (10 últimas palavras do comando +
         10 primeiras da alternativa), em variantes de separador/letra, porque o
         texto guardado não tem as letras "A", "(A)" etc. que a prova mostra
  SEQ_*  alternativa A + "B" + alternativa B (quando curtas, é muito específico
         da prova)
  ALT1/2 as duas alternativas mais longas (>= 8 palavras)
  BASE1/2 dois trechos de ~16 palavras do texto-base (início do enunciado); só BASE1 é consultado
          por padrão, para caber no tempo (a evidência mais fraca)

Regra conservadora IN_NO_TREINO = 1 se CMD, ou algum CRZ_*, ou SEQ_*, ou pelo
menos 2 alternativas tiverem contagem >= 1 (com trecho de pelo menos MIN_TOKENS
tokens, para não contar trechos genéricos; alternativas com mais de TETO_ALT ocorrências
também não contam, por serem genéricas). Todas as contagens e as strings
consultadas ficam no parquet; a regra pode ser refeita com `marcar()`.

Limitações da API: consulta de no máximo 1000 caracteres; ~0,5 s por consulta; limite
de ~1 consulta/s sustentada (acima disso, erro 403 por ~60 s; o script espaça as consultas);
o índice casa por fronteira de token, então quebras de linha do PDF, aspas e
travessões diferentes impedem casamento (a contagem é um piso, não um teto).
Termos "AND"/"OR" em maiúsculas seriam lidos como operadores e são evitados.

Uso:
    python coleta/olmo_infinigram.py                       # CMD, CRZ_S, CRZ_NL, ALT1, ALT2, BASE1 (~7 mil consultas, ~2 h)
    python coleta/olmo_infinigram.py --anos 2018 2019      # subconjunto
    python coleta/olmo_infinigram.py --indice v4_olmo-mix-1124_llama --saida X.parquet
O cache (JSONL, uma consulta por linha) permite retomar após falha.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

import pandas as pd

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
URL = "https://api.infini-gram.io/"
INDICE_PADRAO = "v4_olmo-2-0325-32b-instruct_llama"
INTERVALO = 1.05     # s entre inícios de consulta (~57/min): a API bloqueia por ~60 s (403) quando passa de ~1 consulta/s sustentada
MIN_TOKENS = 20      # trechos menores que isso não entram na regra de marcação
TETO_ALT = 20        # alternativa com mais ocorrências que isso é texto genérico (ex.: "128 + 64 + ... + 1")
MAX_CHARS = 950      # a API recusa mais de 1000 caracteres

# ---------------------------------------------------------------- texto

RE_DESC = re.compile(r"\[Descri[çc][ãa]o[^\]]*\]", re.S)
RE_REF_INICIO = re.compile(
    r"^(Dispon[ií]vel em|Available (at|in)|Dispon[ií]ble en|Acesso em|Acessado em|Fonte:|"
    r"Adaptad[oa] de|Texto adaptad[oa])", re.I)
RE_REF_AUTOR = re.compile(r"^[A-ZÀ-Ý][A-ZÀ-Ý'’\-]+(\s+[A-ZÀ-Ý'’\-]+)*,\s+[A-ZÀ-Ý]\.")
RE_REF_FIM = re.compile(r"\((adaptad[oa]|fragmento|texto adaptad[oa]|trecho)[^)]*\)\.?\s*$", re.I)
RE_REF_MEIO = re.compile(r"(Dispon[ií]vel em|Acesso em|Acessado em)\s*:?", re.I)
RE_RUIM = re.compile(r"[|$\\^_{}<>]|\bAND\b|\bOR\b|https?://|www\.")


def limpar(t: str | None) -> str:
    t = RE_DESC.sub(" ", t or "")
    t = t.replace(" ", " ").replace("​", "")
    t = re.sub(r"[ \t]+", " ", t)
    return t.strip()


def linhas_de(t: str) -> list[str]:
    return [l.strip() for l in t.split("\n") if l.strip()]


def eh_referencia(l: str) -> bool:
    return bool(RE_REF_INICIO.match(l) or RE_REF_AUTOR.match(l) or RE_REF_FIM.search(l)
                or (RE_REF_MEIO.search(l) and len(l.split()) < 40))


def sufixo_limpo(texto: str) -> str:
    """Maior sufixo sem caracteres problemáticos (tabelas, LaTeX, URL)."""
    m = list(RE_RUIM.finditer(texto))
    return texto[m[-1].end():].strip() if m else texto


def prefixo_limpo(texto: str) -> str:
    m = RE_RUIM.search(texto)
    return texto[:m.start()].strip() if m else texto


def cauda(texto: str, n: int) -> str:
    return " ".join(texto.split()[-n:])


def cabeca(texto: str, n: int) -> str:
    return " ".join(texto.split()[:n])


def n_pal(t: str) -> int:
    return len(t.split())


def partes(q: dict) -> dict:
    """Separa comando, texto-base e alternativas de uma questão."""
    texto = limpar((q.get("TX_TEXTO_APOIO") or "") + "\n" + (q.get("TX_ENUNCIADO") or ""))
    ls = linhas_de(texto)
    comando = ""
    if ls:
        comando = sufixo_limpo(ls[-1])
        i = len(ls) - 1
        # completa comandos curtos com a(s) linha(s) anterior(es) que não sejam referência
        while n_pal(comando) < 12 and i > 0:
            i -= 1
            if eh_referencia(ls[i]):
                break
            prev = sufixo_limpo(ls[i])
            if not prev:
                break
            comando = prev + "\n" + comando
            if RE_RUIM.search(ls[i]):
                break
    corpo = [prefixo_limpo(RE_REF_MEIO.split(l)[0]) for l in ls[:-1] if not eh_referencia(l)]
    corpo = [l for l in corpo if l]
    alts = {k: limpar(q.get(f"TX_ALTERNATIVA_{k}")) for k in "ABCDE"}
    return {"comando": comando, "corpo": corpo, "alts": alts}


def janela(linha: str, n: int, ini: int = 0) -> str:
    p = linha.split()
    return " ".join(p[ini: ini + n])


def trechos_base(corpo: list[str], n: int = 16) -> list[str]:
    """Dois trechos de n palavras, de linhas distintas quando possível."""
    cand = [l for l in corpo if n_pal(l) >= n - 4 and not RE_RUIM.search(l)]
    if not cand:
        return []
    out = [janela(cand[0], n)]
    if len(cand) > 1:
        out.append(janela(cand[1], n))
    elif n_pal(cand[0]) >= 2 * n - 4:
        out.append(janela(cand[0], n, n))
    return [o for o in out if o]


SEPARADORES = {
    "S": " ",           # sem letra, mesma linha
    "N": "\n",          # sem letra, linha nova
    "L": " A ",         # letra solta na mesma linha
    "NL": "\nA ",       # letra solta em linha nova
    "NP": "\n(A) ",     # (A) em linha nova
    "LP": " (A) ",      # (A) na mesma linha
}


# No piloto (80 questões de 2018-2021) nenhuma das 6 variantes casou nenhuma vez; para caber no limite
# de taxa da API ficam as duas mais plausíveis: texto contínuo (sem letras) e letra em linha nova.
VARIANTES_PADRAO = ("S", "NL")


def consultas(q: dict, variantes_cruz=VARIANTES_PADRAO, com_seq=True) -> dict[str, str]:
    """Nome -> string consultada (só os trechos viáveis)."""
    p = partes(q)
    out: dict[str, str] = {}
    cmd, alts = p["comando"], p["alts"]
    if n_pal(cmd) >= 4:
        out["CMD"] = cauda(cmd, 20)
    a = sufixo_limpo(alts["A"]) if not RE_RUIM.search(alts["A"]) else ""
    if cmd and a:
        for v in variantes_cruz:
            out[f"CRZ_{v}"] = cauda(cmd, 10) + SEPARADORES[v] + cabeca(a, 10)
    b = alts["B"] if not RE_RUIM.search(alts["B"]) else ""
    if com_seq and a and b:
        out["SEQ_NL"] = cabeca(a, 12) + "\nB " + cabeca(b, 12)
    longas = sorted((k for k in "ABCDE" if n_pal(alts[k]) >= 8 and not RE_RUIM.search(alts[k])),
                    key=lambda k: -n_pal(alts[k]))[:2]
    for i, k in enumerate(longas, 1):
        out[f"ALT{i}"] = cabeca(alts[k], 20)
    for i, t in enumerate(trechos_base(p["corpo"]), 1):
        out[f"BASE{i}"] = t
    return {k: v for k, v in out.items() if v.strip() and len(v) <= MAX_CHARS}


# ---------------------------------------------------------------- API + cache


class Cliente:
    def __init__(self, indice: str, cache: Path, so_cache: bool = False):
        self.indice = indice
        self.so_cache = so_cache
        self.cache = cache
        self.mem: dict[str, dict] = {}
        if cache.exists():
            for l in cache.read_text().splitlines():
                try:
                    r = json.loads(l)
                except json.JSONDecodeError:
                    continue
                if r.get("indice") == indice:
                    self.mem[r["q"]] = r
        self.arq = cache.open("a")
        self.n_api = 0
        self.ultimo = 0.0

    def contar(self, query: str) -> dict:
        if query in self.mem:
            return self.mem[query]
        espera = self.ultimo + INTERVALO - time.time()
        if espera > 0:
            time.sleep(espera)
        self.ultimo = time.time()
        corpo = json.dumps({"index": self.indice, "query_type": "count", "query": query}).encode()
        for tentativa in range(10):
            try:
                req = urllib.request.Request(URL, data=corpo, headers={"Content-Type": "application/json"})
                j = json.load(urllib.request.urlopen(req, timeout=60))
                if "error" in j:
                    if "limit your input" in j["error"] or "empty" in j["error"].lower():
                        j = {"count": None, "approx": None, "token_ids": [], "erro": j["error"]}
                    else:
                        raise RuntimeError(j["error"])
                break
            except Exception as e:  # rede, 5xx, limite de taxa
                espera = 65 if "403" in str(e) else min(60, 2 ** tentativa)
                print(f"  falha ({str(e)[:80]}); nova tentativa em {espera}s", file=sys.stderr)
                time.sleep(espera)
        else:
            raise SystemExit("API indisponível após várias tentativas; interrompendo (o cache foi salvo).")
        r = {"indice": self.indice, "q": query, "count": j.get("count"), "approx": j.get("approx"),
             "n_tokens": len(j.get("token_ids", [])), "erro": j.get("erro")}
        self.mem[query] = r
        self.arq.write(json.dumps(r, ensure_ascii=False) + "\n")
        self.arq.flush()
        self.n_api += 1
        return r


# ---------------------------------------------------------------- regra


def marcar(linha: dict) -> int:
    """IN_NO_TREINO conservador (ver docstring do módulo)."""
    def acerto(nome, teto=None):
        c, n = linha.get(f"QT_{nome}"), linha.get(f"NT_{nome}")
        return (c is not None and pd.notna(c) and c >= 1 and (teto is None or c <= teto)
                and n is not None and pd.notna(n) and n >= MIN_TOKENS)
    if acerto("CMD") or any(acerto(k) for k in linha["_nomes"] if k.startswith(("CRZ_", "SEQ_"))):
        return 1
    return int(sum(acerto(k, TETO_ALT) for k in ("ALT1", "ALT2")) >= 2)


def processar(qs: list[dict], cli: Cliente, nomes_ok=None, ordem=("CMD", "CRZ", "ALT", "BASE", "SEQ"),
              **kw) -> list[dict]:
    plano = [(q, consultas(q, **kw)) for q in qs]
    for prefixo in ordem:
        feitas = 0
        for q, cs in plano:
            for nome, s in cs.items():
                if nome.startswith(prefixo) and (nomes_ok is None or nome in nomes_ok):
                    if cli.so_cache and s not in cli.mem:
                        continue
                    cli.contar(s)
                    feitas += 1
                    if cli.n_api and cli.n_api % 200 == 0 and feitas:
                        print(f"  {prefixo}: {cli.n_api} consultas à API nesta execução", flush=True)
        print(f"fase {prefixo} concluída", flush=True)
    linhas = []
    for q, cs in plano:
        l = {"NU_ANO": int(q["NU_ANO"]), "CO_ITEM": q["CO_ITEM"], "TP_LINGUA": q["TP_LINGUA"],
             "SG_AREA": q["SG_AREA"], "TP_ORIGEM_TEXTO": q["TP_ORIGEM_TEXTO"], "_nomes": list(cs)}
        for nome, s in cs.items():
            if nomes_ok is not None and nome not in nomes_ok:
                continue
            r = cli.mem.get(s)
            if r is None:
                continue
            l[f"QT_{nome}"] = r["count"]
            l[f"NT_{nome}"] = r["n_tokens"]
            l[f"TX_{nome}"] = s
        linhas.append(l)
    return linhas


def montar_tabela(linhas: list[dict]) -> pd.DataFrame:
    for l in linhas:
        l["IN_NO_TREINO"] = marcar(l)
        alts = [l.get(f"QT_ALT{i}") for i in (1, 2)]
        alts = [a for a in alts if a is not None and pd.notna(a)]
        l["QT_ALTERNATIVAS_MAX"] = max(alts) if alts else None
        l["QT_ALTERNATIVAS_ACERTOS"] = sum(a >= 1 for a in alts)
        base = [l.get(f"QT_BASE{i}") for i in (1, 2)]
        base = [a for a in base if a is not None and pd.notna(a)]
        l["QT_TEXTO_BASE_MAX"] = max(base) if base else None
        l["QT_TEXTO_BASE_ACERTOS"] = sum(a >= 1 for a in base)
        l["QT_COMANDO"] = l.get("QT_CMD")
        l.pop("_nomes")
    df = pd.DataFrame(linhas)
    fixas = ["NU_ANO", "CO_ITEM", "TP_LINGUA", "SG_AREA", "TP_ORIGEM_TEXTO", "IN_NO_TREINO", "QT_COMANDO",
             "QT_ALTERNATIVAS_MAX", "QT_ALTERNATIVAS_ACERTOS", "QT_TEXTO_BASE_MAX", "QT_TEXTO_BASE_ACERTOS"]
    resto = sorted(c for c in df.columns if c not in fixas)
    return df[fixas + resto]


CONTROLES_POSITIVOS = [
    # textos que existem na web em português ou inglês; contagem alta/ >0 mostra que o índice casa trechos longos
    "Exame Nacional do Ensino Médio",
    "A Constituição da República Federativa do Brasil",
    "Todos são iguais perante a lei, sem distinção de qualquer natureza, garantindo-se aos brasileiros",
    "Com base na leitura dos textos motivadores",
    "According to the text, the author argues that the main reason for",
    "Neste texto, o autor",
]


def controles(qs: list[dict], cli: Cliente, saida: Path, n: int = 40) -> None:
    """Controles: (a) trechos embaralhados do comando (esperado 0) e (b) trechos reais conhecidos."""
    import random
    rng = random.Random(0)
    linhas = []
    for q in rng.sample(qs, min(n, len(qs))):
        cmd = consultas(q).get("CMD")
        if not cmd:
            continue
        p = cmd.split()
        rng.shuffle(p)
        s = " ".join(p)
        if cli.so_cache and s not in cli.mem:
            continue
        r = cli.contar(s)
        linhas.append({"TIPO": "embaralhado", "NU_ANO": int(q["NU_ANO"]), "CO_ITEM": q["CO_ITEM"], "TX": s,
                       "QT": r["count"], "NT": r["n_tokens"]})
    for s in CONTROLES_POSITIVOS:
        if cli.so_cache and s not in cli.mem:
            continue
        r = cli.contar(s)
        linhas.append({"TIPO": "positivo", "NU_ANO": None, "CO_ITEM": None, "TX": s, "QT": r["count"],
                       "NT": r["n_tokens"]})
    if linhas:
        pd.DataFrame(linhas).to_parquet(saida, index=False)
        t = pd.DataFrame(linhas)
        print(t.groupby("TIPO").QT.agg(["count", "max", lambda x: (x >= 1).sum()]).to_string())


CONSULTAS_PADRAO = ["CMD", "CRZ_S", "CRZ_NL", "ALT1", "ALT2", "BASE1"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--indice", default=INDICE_PADRAO)
    ap.add_argument("--questoes", type=Path, default=RAIZ / "questoes" / "questoes.parquet")
    ap.add_argument("--saida", type=Path, default=AQUI / "saida" / "olmo_infinigram.parquet")
    ap.add_argument("--cache", type=Path, default=AQUI / "saida" / "olmo_infinigram_cache.jsonl")
    ap.add_argument("--anos", type=int, nargs="*")
    ap.add_argument("--consultas", nargs="*", default=CONSULTAS_PADRAO,
                    help="nomes de consulta a executar (SEQ_NL também existe, mas não foi rodada por tempo)")
    ap.add_argument("--so-cache", action="store_true", help="não consulta a API; só monta a tabela com o que já está no cache")
    ap.add_argument("--sem-controles", action="store_true")
    ap.add_argument("--limite", type=int, help="só as primeiras N questões (teste)")
    args = ap.parse_args()
    qs = pd.read_parquet(args.questoes)
    qs = qs[qs.NU_ANO >= 2018]
    if args.anos:
        qs = qs[qs.NU_ANO.isin(args.anos)]
    if args.limite:
        qs = qs.head(args.limite)
    qs = qs.astype(object).where(qs.notna(), None).to_dict("records")
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    cli = Cliente(args.indice, args.cache, args.so_cache)
    df = montar_tabela(processar(qs, cli, nomes_ok=set(args.consultas) if args.consultas else None))
    if not args.sem_controles:
        controles(qs, cli, args.saida.with_name(args.saida.stem + "_controles.parquet"))
    df.to_parquet(args.saida, compression="zstd", index=False)
    print(df.groupby("NU_ANO").IN_NO_TREINO.agg(["mean", "sum", "count"]).round(3).to_string())


if __name__ == "__main__":
    main()
