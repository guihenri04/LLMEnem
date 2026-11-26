"""Motor de TRI do projeto: modelo de 3 parâmetros com os a, b, c do INEP.

Os parâmetros dos microdados (`enem_dados/itens`) estão na métrica logística sem
o fator 1,7: P(acerto) = c + (1 − c) / (1 + exp(−a(θ − b))). A nota do INEP é
uma transformação linear do θ estimado por EAP com prior N(0, 1); as constantes
da transformação são estimadas por área em `escala.py`.

Funções principais:
- `itens_da_prova`: itens de um caderno, na ordem da string de respostas.
- `corrigir`: string de respostas -> vetor 0/1 (NaN para item sem parâmetro).
- `eap`: θ por EAP, vetorizado para muitos respondentes.
- `lz`, `lz_estrela`: estatísticas de ajuste da pessoa.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import duckdb
import numpy as np

RAIZ = Path(__file__).resolve().parent.parent
ITENS = RAIZ / "enem_dados" / "itens" / "itens.parquet"
PONTOS = np.linspace(-6, 6, 241)          # quadratura do EAP
PRIOR = np.exp(-PONTOS ** 2 / 2)


@dataclass
class Prova:
    ano: int
    co_prova: str
    area: str
    posicao: np.ndarray      # CO_POSICAO de cada item, na ordem
    lingua: np.ndarray       # -1 se não é de língua estrangeira
    co_item: np.ndarray
    gabarito: np.ndarray
    a: np.ndarray
    b: np.ndarray
    c: np.ndarray
    valido: np.ndarray       # tem parâmetro e não foi anulado

    def selecionar(self, lingua: int | None) -> "Prova":
        """Itens que um respondente da língua dada fez (0 inglês, 1 espanhol)."""
        m = (self.lingua == -1) | (self.lingua == (lingua if lingua is not None else 0))
        return Prova(self.ano, self.co_prova, self.area, *(getattr(self, k)[m] for k in
                     ("posicao", "lingua", "co_item", "gabarito", "a", "b", "c", "valido")))


RECALIBRADOS = Path(__file__).resolve().parent / "parametros_recalibrados.csv"
USAR_RECALIBRADOS = False   # True: usa tri/parametros_recalibrados.csv nas áreas-edição que ele cobre


def _recalibrados() -> dict:
    import csv
    with open(RECALIBRADOS) as f:
        return {(int(r["NU_ANO"]), r["CO_ITEM"]): (float(r["NU_PARAM_A"]), float(r["NU_PARAM_B"]), float(r["NU_PARAM_C"]))
                for r in csv.DictReader(f) if r["NU_PARAM_A"]}


def itens_da_prova(ano: int, co_prova: str, con=None) -> Prova:
    con = con or duckdb.connect()
    linhas = con.execute(f"""
        SELECT SG_AREA, CO_POSICAO, coalesce(TP_LINGUA, -1), CO_ITEM, TX_GABARITO,
               NU_PARAM_A, NU_PARAM_B, NU_PARAM_C, coalesce(IN_ITEM_ABAN, 0)
        FROM read_parquet('{ITENS}') WHERE NU_ANO = {ano} AND CO_PROVA = '{co_prova}'
        ORDER BY CO_POSICAO, coalesce(TP_LINGUA, -1)""").fetchall()
    if not linhas:
        raise KeyError(f"caderno {co_prova} de {ano} não existe")
    area = linhas[0][0]
    col = list(zip(*linhas))
    a, b, c = (np.array([np.nan if v is None else v for v in col[i]], float) for i in (5, 6, 7))
    if USAR_RECALIBRADOS:
        rec = _recalibrados()
        for j, item in enumerate(col[3]):
            if (ano, item) in rec:
                a[j], b[j], c[j] = rec[(ano, item)]
    valido = ~np.isnan(a) & ~np.isnan(b) & (np.array(col[8]) == 0)
    return Prova(ano, co_prova, area, np.array(col[1]), np.array(col[2]), np.array(col[3]),
                 np.array(col[4]), a, b, np.nan_to_num(c), valido)


def corrigir(respostas: list[str], linguas: list[int | None], prova: Prova) -> np.ndarray:
    """Matriz respondentes × itens da prova (todos os itens, as duas línguas).

    1 acerto, 0 erro (inclusive branco e dupla marcação), NaN para item que o
    respondente não fez (a outra língua) ou sem parâmetro/anulado.

    A string de respostas de Linguagens vem em dois formatos nos microdados: com
    50 caracteres (inglês nas posições 1–5, espanhol nas 6–10, "9" na língua não
    escolhida) ou com 45 (só a língua escolhida).
    """
    n, k = len(respostas), len(prova.co_item)
    U = np.full((n, k), np.nan)
    estrangeira = prova.lingua >= 0
    idx_comum = np.where(~estrangeira)[0]
    for r, (s, lng) in enumerate(zip(respostas, linguas)):
        if s is None:
            continue
        if estrangeira.any():
            lng = 0 if lng is None else int(lng)
            idx_lng = np.where(prova.lingua == lng)[0]
            if len(s) == len(idx_comum) + 10:          # 50: inglês, espanhol, comuns
                trecho = s[5 * lng: 5 * lng + 5]
                resto = s[10:]
            else:                                       # 45: língua escolhida, comuns
                trecho, resto = s[:5], s[5:]
            ordem = list(zip(idx_lng, trecho)) + list(zip(idx_comum, resto))
        else:
            ordem = list(zip(range(k), s))
        for j, letra in ordem:
            U[r, j] = 1.0 if letra == prova.gabarito[j] else 0.0
    U[:, ~prova.valido] = np.nan
    return U


def prob(theta, a, b, c) -> np.ndarray:
    """P(acerto), com theta em linhas e itens em colunas."""
    theta = np.atleast_1d(theta)[:, None]
    return c[None, :] + (1 - c[None, :]) / (1 + np.exp(-a[None, :] * (theta - b[None, :])))


def eap(U: np.ndarray, prova: Prova) -> tuple[np.ndarray, np.ndarray]:
    """θ por EAP com prior N(0,1) e o desvio padrão a posteriori. NaN em U = item ignorado."""
    a, b, c = prova.a, prova.b, prova.c
    ok = prova.valido
    P = prob(PONTOS, a[ok], b[ok], c[ok])              # pontos × itens
    lP, lQ = np.log(P), np.log1p(-P)
    Uo = U[:, ok]
    feito = ~np.isnan(Uo)
    u = np.where(feito, Uo, 0.0)
    ll = u @ lP.T + (feito & (u == 0)) @ lQ.T          # respondentes × pontos
    post = np.exp(ll - ll.max(1, keepdims=True)) * PRIOR[None, :]
    post /= post.sum(1, keepdims=True)
    th = post @ PONTOS
    dp = np.sqrt(np.maximum(post @ PONTOS ** 2 - th ** 2, 0))
    return th, dp


def _derivadas(theta, a, b, c):
    P = prob(theta, a, b, c)
    L = 1 / (1 + np.exp(-a[None, :] * (theta[:, None] - b[None, :])))   # parte logística
    dP = (1 - c[None, :]) * a[None, :] * L * (1 - L)
    return P, dP


def lz(U: np.ndarray, theta: np.ndarray, prova: Prova) -> np.ndarray:
    """lz de Drasgow, Levine e Williams (1985), com θ dado."""
    ok = prova.valido
    P = prob(theta, prova.a[ok], prova.b[ok], prova.c[ok])
    Uo = U[:, ok]
    feito = ~np.isnan(Uo)
    u = np.where(feito, Uo, 0.0)
    w = np.log(P / (1 - P))
    l0 = np.where(feito, u * np.log(P) + (1 - u) * np.log1p(-P), 0).sum(1)
    E = np.where(feito, P * np.log(P) + (1 - P) * np.log1p(-P), 0).sum(1)
    V = np.where(feito, P * (1 - P) * w ** 2, 0).sum(1)
    return (l0 - E) / np.sqrt(V)


def map_theta(U: np.ndarray, prova: Prova, iteracoes: int = 50) -> np.ndarray:
    """θ por MAP (moda a posteriori, prior N(0,1)), por Newton–Raphson; ponto de partida no EAP."""
    ok = prova.valido
    a, b, c = prova.a[ok], prova.b[ok], prova.c[ok]
    Uo = U[:, ok]
    feito = ~np.isnan(Uo)
    u = np.where(feito, Uo, 0.0)
    th = eap(U, prova)[0]
    for _ in range(iteracoes):
        P, dP = _derivadas(th, a, b, c)
        g = np.where(feito, (u - P) * dP / (P * (1 - P)), 0).sum(1) - th
        info = np.where(feito, dP ** 2 / (P * (1 - P)), 0).sum(1) + 1
        passo = np.clip(g / info, -1, 1)
        th = th + passo
        if np.abs(passo).max() < 1e-6:
            break
    return th


def lz_estrela(U: np.ndarray, prova: Prova) -> tuple[np.ndarray, np.ndarray]:
    num, var, th = lz_estrela_partes(U, prova)
    return num / np.sqrt(var), th


def lz_estrela_partes(U: np.ndarray, prova: Prova) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Numerador e variância do lz* (para somar provas diferentes) e θ_MAP.

    lz* de Snijders (2001) com θ por MAP (prior normal: r0(θ) = −θ).

    Devolve (lz*, θ_MAP). Sob o modelo, lz* é aproximadamente N(0,1); a
    calibração do ponto de corte é conferida por simulação em `simulacao.py`.
    """
    ok = prova.valido
    a, b, c = prova.a[ok], prova.b[ok], prova.c[ok]
    Uo = U[:, ok]
    feito = ~np.isnan(Uo)
    u = np.where(feito, Uo, 0.0)
    th = map_theta(U, prova)
    P, dP = _derivadas(th, a, b, c)
    Q = 1 - P
    w = np.log(P / Q)                                  # pesos do lz
    r = dP / (P * Q)                                   # pesos da equação do estimador
    W = np.where(feito, u - P, 0) * w
    num = W.sum(1) + 0.0
    # correção de Snijders: c_n = Σ dP·w / Σ dP·r ; w̃ = w − c_n·r
    cn = np.where(feito, dP * w, 0).sum(1) / np.where(feito, dP * r, 0).sum(1)
    wt = w - cn[:, None] * r
    num = num - cn * th                                # + c_n·r0(θ), com r0(θ) = −θ: = Σ(u−P)·w̃
    var = np.where(feito, wt ** 2 * P * Q, 0).sum(1)
    return num, var, th
