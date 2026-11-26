"""Reconstrução dos parâmetros dos itens das áreas-edição suspeitas (2018 CN e 2019 MT).

Em 30 das 32 áreas-edição de 2018–2025, o EAP com os a, b, c publicados reproduz
a nota oficial (r = 1,00000; erro médio de 0,03 ponto). Em 2018 Natureza e 2019
Matemática não (ver `escala.SUSPEITAS` e o README): os parâmetros publicados
não são os que o INEP usou. Este módulo reconstrói parâmetros que fazem o EAP
reproduzir a nota oficial.

Método
------
Para cada item (CO_ITEM, compartilhado pelos quatro cadernos de cor regulares),
escolhe a, b, c que minimizam

    Σ_i (θ_EAP(u_i; a, b, c) − θ_INEP_i)²,   θ_INEP = (nota − CENTRO) / ESCALA,

sobre uma amostra de treino de estudantes dos quatro cadernos reunidos. Como o
alvo é o *próprio EAP* do INEP (e não o θ verdadeiro), o encolhimento do EAP já
está embutido no critério: não há o viés de "regredir a resposta no θ_EAP".

- Reparametrização: a = exp(α), c = 0,5·sigmoid(γ), b livre (a > 0, 0 < c < 0,5).
- Gradiente analítico e vetorizado: com pesos posteriores w_iq, dθ_i/dp_j =
  Σ_q w_iq (x_q − θ_i) ∂ℓ_ijq/∂p_j, e o gradiente da perda inteira sai de
  produtos de matrizes (respondentes × pontos) por (respondentes × itens).
  Otimização com L-BFGS-B, em etapas (subamostra, depois a amostra inteira).
- Pontos de partida: (i) os parâmetros publicados; (ii) a melhor permutação dos
  parâmetros publicados entre os itens (`linear_sum_assignment` sobre a
  log-verossimilhança de cada item sob cada conjunto de parâmetros, com
  θ = θ_INEP). Fica o de menor perda de treino ("ajuste livre").
- Etapa híbrida: compara a curva característica de cada item reconstruído com
  as dos conjuntos publicados (distância quadrática média sob N(0,1), atribuição
  um-para-um). Os itens cuja curva coincide (distância < τ) com a de um conjunto
  publicado passam a usar exatamente os valores publicados (que são os valores
  do INEP, sem ruído de estimação); só os demais são reestimados. Como a
  distância de curva não separa conjuntos parecidos e a nota é sensível a isso,
  a atribuição é refinada por trocas de conjuntos que reduzem a perda de
  verdade, e atribuições que a perda recusa são desfeitas (poda). Testam-se
  τ = 0,015, 0,03 e 0,05; fica o que fixa mais itens com perda até 1,5 × a menor.
- Versão final de cada área-edição: o híbrido, se reproduz a nota com erro
  quadrático médio de até 0,1 ponto; senão o ajuste livre.
- Itens anulados / sem parâmetro continuam excluídos (confere-se que, se
  entrassem com parâmetros livres, o ajuste lhes daria uma curva sem efeito).

Validações (feitas ao rodar `python -I tri/recalibrar.py`):
1. estudantes de teste, separados do treino, dos quatro cadernos, antes e depois;
2. checagem do método na área-edição boa 2019 CN com parâmetros estragados de
   três formas (permutação de 10 itens; permutação mais ruído; sem informação
   dos parâmetros publicados): o método devolve os parâmetros verdadeiros ou
   apenas parâmetros que reproduzem a nota?
3. comparação dos parâmetros reconstruídos com os publicados e teste de
   permutação.

Grava tri/parametros_recalibrados.csv e tri/validacao_recalibracao.json.
"""

from __future__ import annotations

import os

# poucos threads de BLAS por processo: os ajustes rodam em paralelo (um por processo)
for _v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "2")

import argparse  # noqa: E402
import csv  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from concurrent.futures import ProcessPoolExecutor  # noqa: E402
from dataclasses import replace  # noqa: E402
from functools import lru_cache  # noqa: E402
from pathlib import Path  # noqa: E402

import duckdb  # noqa: E402
import numpy as np  # noqa: E402
from scipy.optimize import linear_sum_assignment, minimize  # noqa: E402

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import tri  # noqa: E402
from escala import ESCALA, theta_da_nota  # noqa: E402

PONTOS = tri.PONTOS
LOG_PRIOR = -PONTOS ** 2 / 2
C_MAX = 0.5
EPS = 1e-9
TAU = 0.03                 # distância de curva abaixo da qual o item "é" o conjunto publicado
SEMENTE = 1
RESULTADOS = tri.RAIZ / "enem_dados" / "resultados"


# --------------------------------------------------------------------------- dados

def itens_da_area(ano: int, area: str, con) -> dict:
    """Cadernos regulares grandes da área-edição e a lista global de itens (CO_ITEM).

    Devolve: cadernos (lista de Prova), co_item (ordem global), a, b, c publicados
    (NaN onde o item está anulado/sem parâmetro) e `valido`.
    """
    cods = [r[0] for r in con.execute(f"""
        SELECT CO_PROVA FROM read_parquet('{tri.RAIZ}/enem_dados/provas/provas.parquet')
        WHERE NU_ANO = {ano} AND SG_AREA = '{area}' AND TP_APLICACAO = 'regular'
          AND QT_PARTICIPANTES > 100000 ORDER BY CO_PROVA""").fetchall()]
    cadernos = [tri.itens_da_prova(ano, c, con) for c in cods]
    base = cadernos[0]
    co_item = np.array(sorted(base.co_item))
    ref = dict(zip(base.co_item, zip(base.a, base.b, base.c)))
    for p in cadernos:
        assert set(p.co_item) == set(co_item), "cadernos com itens diferentes"
        # os parâmetros são por CO_ITEM: confere que são idênticos entre cadernos
        for i, a, b, c in zip(p.co_item, p.a, p.b, p.c):
            assert np.allclose(ref[i], (a, b, c), equal_nan=True)
    pos = {k: i for i, k in enumerate(base.co_item)}
    ordem = [pos[k] for k in co_item]
    return dict(cadernos=cadernos, co_item=co_item, a=base.a[ordem], b=base.b[ordem],
                c=base.c[ordem], valido=base.valido[ordem])


def amostrar(ano: int, area: str, info: dict, n_treino: int, n_teste: int, seed: int, con):
    """Amostra estudantes por caderno e separa treino e teste (sem sobreposição).

    Devolve (treino, teste), cada um (U, θ_INEP, índice do caderno); U com colunas na
    ordem global `info['co_item']`, com todos os itens corrigidos (inclusive o anulado,
    cuja coluna só é usada na checagem do item anulado).
    """
    fonte = f"read_parquet('{RESULTADOS}/ano={ano}/*.parquet')"
    rng = np.random.default_rng(seed)
    k = len(info["cadernos"])
    partes = {"treino": ([], [], []), "teste": ([], [], [])}
    for j, prova in enumerate(info["cadernos"]):
        por_caderno = (n_treino + n_teste) // k
        # USING SAMPLE fora da subconsulta filtrada (senão amostra antes do WHERE)
        r = con.execute(f"""SELECT * FROM (
            SELECT TX_RESPOSTAS_{area}, TP_LINGUA, NU_NOTA_{area} FROM {fonte}
            WHERE CO_PROVA_{area} = '{prova.co_prova}' AND NU_NOTA_{area} > 0
              AND TX_RESPOSTAS_{area} IS NOT NULL)
            USING SAMPLE reservoir({por_caderno} ROWS) REPEATABLE ({seed + j})""").fetchall()
        # corrige também o(s) item(ns) anulado(s): a máscara de válidos é aplicada depois
        U = tri.corrigir([x[0] for x in r], [x[1] for x in r],
                         replace(prova, valido=np.ones_like(prova.valido)))
        ordem = {c: i for i, c in enumerate(prova.co_item)}
        U = U[:, [ordem[c] for c in info["co_item"]]]
        th = theta_da_nota(np.array([x[2] for x in r]), area)
        idx = rng.permutation(len(r))
        n_tr = n_treino // k
        for nome, sel in (("treino", idx[:n_tr]), ("teste", idx[n_tr:])):
            partes[nome][0].append(U[sel])
            partes[nome][1].append(th[sel])
            partes[nome][2].append(np.full(len(sel), j))
    return tuple(tuple(np.concatenate(x) for x in partes[n]) for n in ("treino", "teste"))


@lru_cache(maxsize=4)
def carregar(ano: int, area: str, n_treino: int, n_teste: int):
    """(info, treino, teste, iv): iv = colunas dos itens válidos (com parâmetro, não anulados)."""
    con = duckdb.connect()
    info = itens_da_area(ano, area, con)
    treino, teste = amostrar(ano, area, info, n_treino, n_teste, SEMENTE, con)
    con.close()
    return info, treino, teste, np.where(info["valido"])[0]


# --------------------------------------------------------------------------- modelo

def _sigmoid(x):
    return 1 / (1 + np.exp(-x))


def desempacotar(x: np.ndarray, k: int):
    """x = [α, b, γ] → (a, b, c) com a = exp(α), c = C_MAX·sigmoid(γ)."""
    return np.exp(x[:k]), x[k:2 * k], C_MAX * _sigmoid(x[2 * k:])


def empacotar(a, b, c) -> np.ndarray:
    c = np.clip(c, 1e-4, C_MAX - 1e-4)
    return np.concatenate([np.log(a), b, np.log(c / C_MAX / (1 - c / C_MAX))])


def eap_e_perda(x, U, th_alvo, k, com_grad=True):
    """Perda Σ(θ_EAP − θ_alvo)² e gradiente analítico em x. U: n × k, NaN = ignorado."""
    a, b, c = desempacotar(x, k)
    z = a[None, :] * (PONTOS[:, None] - b[None, :])                 # Q × k
    L = _sigmoid(z)
    P = np.clip(c[None, :] + (1 - c[None, :]) * L, EPS, 1 - EPS)
    lP, lQ = np.log(P), np.log1p(-P)
    feito = ~np.isnan(U)
    U1 = np.where(feito, U, 0.0)
    U0 = feito & (U1 == 0)
    ll = U1 @ lP.T + U0 @ lQ.T + LOG_PRIOR[None, :]                 # n × Q
    w = np.exp(ll - ll.max(1, keepdims=True))
    w /= w.sum(1, keepdims=True)
    th = w @ PONTOS
    res = th - th_alvo
    perda = float(res @ res)
    if not com_grad:
        return perda, th
    # m_iq = 2 r_i w_iq (x_q − θ_i);   grad_p_j = Σ_q dP_jq/dp · [(Mᵀ U1)_qj/P − (Mᵀ U0)_qj/Q]
    M = 2 * res[:, None] * w * (PONTOS[None, :] - th[:, None])
    G = (M.T @ U1) / P - (M.T @ U0.astype(float)) / (1 - P)         # Q × k
    LL = L * (1 - L)
    dPda = (1 - c)[None, :] * LL * (PONTOS[:, None] - b[None, :])
    dPdb = -(1 - c)[None, :] * LL * a[None, :]
    dPdc = 1 - L
    g_alpha = (G * dPda).sum(0) * a
    g_b = (G * dPdb).sum(0)
    g_gamma = (G * dPdc).sum(0) * c * (1 - c / C_MAX)
    return perda, th, np.concatenate([g_alpha, g_b, g_gamma])


def theta_eap(U, a, b, c):
    return eap_e_perda(empacotar(a, b, c), U, np.zeros(len(U)), len(a), com_grad=False)[1]


def ajustar(U, th_alvo, a0, b0, c0, livre=None, maxiter=400):
    """Minimiza a perda a partir de (a0, b0, c0) com L-BFGS-B.

    `livre`: máscara dos itens que se movem (os demais ficam fixos nos valores iniciais).
    Devolve (a, b, c, perda/n).
    """
    k, n = len(a0), len(U)
    livre = np.ones(k, bool) if livre is None else np.asarray(livre)
    x0 = empacotar(a0, b0, c0)
    idx = np.concatenate([np.where(livre)[0] + i * k for i in range(3)])

    def f(xl):
        x = x0.copy()
        x[idx] = xl
        perda, _, g = eap_e_perda(x, U, th_alvo, k)
        return perda / n, g[idx] / n

    r = minimize(f, x0[idx], jac=True, method="L-BFGS-B",
                 options=dict(maxiter=maxiter, maxfun=maxiter * 2, ftol=1e-14, gtol=1e-9,
                              maxcor=30))
    x = x0.copy()
    x[idx] = r.x
    return (*desempacotar(x, k), float(r.fun))


def ajustar_em_etapas(U, th_alvo, a, b, c, livre=None, iteracoes=(400, 500, 500), n_sub=6000):
    """Subamostra de n_sub respondentes primeiro (rápido), depois a amostra inteira, duas vezes."""
    rng = np.random.default_rng(SEMENTE)
    sub = rng.choice(len(U), min(n_sub, len(U)), replace=False)
    a, b, c, _ = ajustar(U[sub], th_alvo[sub], a, b, c, livre, iteracoes[0])
    perda = np.inf
    for it in iteracoes[1:]:
        a, b, c, nova = ajustar(U, th_alvo, a, b, c, livre, it)
        if nova > 0.995 * perda:          # quase parou de melhorar
            perda = nova
            break
        perda = nova
    return a, b, c, perda


# --------------------------------------------------------------------------- comparações

def melhor_permutacao(U, th_alvo, a, b, c):
    """Atribui os conjuntos (a, b, c) aos itens (colunas de U) que maximizam a log-verossimilhança
    com θ = θ_INEP. Devolve o índice do conjunto escolhido para cada item."""
    feito = ~np.isnan(U)
    U1 = np.where(feito, U, 0.0)
    U0 = (feito & (U1 == 0)).astype(float)
    P = np.clip(tri.prob(th_alvo, a, b, c), EPS, 1 - EPS)
    custo = U1.T @ np.log(P) + U0.T @ np.log1p(-P)     # item j com o conjunto m
    lin, col = linear_sum_assignment(-custo)
    return col[np.argsort(lin)]


_G = np.linspace(-4, 4, 161)
_W = np.exp(-_G ** 2 / 2)
_W /= _W.sum()


def distancia_icc(a1, b1, c1, a2, b2, c2) -> np.ndarray:
    """D[j, m] = raiz da diferença quadrática média entre as curvas do item j (1) e do conjunto m (2),
    com θ ~ N(0,1): é a diferença típica de P(acerto) entre os dois itens."""
    P1, P2 = tri.prob(_G, a1, b1, c1), tri.prob(_G, a2, b2, c2)
    return np.sqrt((((P1[:, :, None] - P2[:, None, :]) ** 2) * _W[:, None, None]).sum(0))


def casar(a, b, c, a_pub, b_pub, c_pub):
    """Atribuição um-para-um dos itens reconstruídos aos conjuntos publicados (menor distância de curva).
    Devolve (índice do conjunto de cada item, distância ao conjunto escolhido, matriz D)."""
    D = distancia_icc(a, b, c, a_pub, b_pub, c_pub)
    lin, col = linear_sum_assignment(D)
    perm = col[np.argsort(lin)]
    return perm, D[np.arange(len(a)), perm], D


def metricas(U, th_alvo, a, b, c, area, cad=None):
    """r e erro (pontos da escala do ENEM) entre a nota recalculada e a oficial."""
    th = theta_eap(U, a, b, c)
    d = np.abs(th - th_alvo) * ESCALA[area]
    m = dict(r=float(np.corrcoef(th, th_alvo)[0, 1]), erro_medio=float(d.mean()),
             erro_p99=float(np.quantile(d, 0.99)), erro_max=float(d.max()),
             frac_acima_1=float((d > 1).mean()))
    if cad is not None:
        m["por_caderno"] = [dict(caderno=int(j), n=int((cad == j).sum()),
                                 r=float(np.corrcoef(th[cad == j], th_alvo[cad == j])[0, 1]),
                                 erro_medio=float(d[cad == j].mean()),
                                 erro_p99=float(np.quantile(d[cad == j], 0.99)))
                            for j in np.unique(cad)]
    return m


def inicio_neutro(U):
    """Ponto de partida sem nenhuma informação dos parâmetros publicados."""
    p = np.clip(np.nanmean(U, 0), 0.05, 0.95)
    c = np.full(U.shape[1], 0.15)
    b = -np.log(np.clip((p - c) / (1 - c), 0.03, 0.97) / (1 - np.clip((p - c) / (1 - c), 0.03, 0.97)))
    return np.ones_like(b), b, c


# --------------------------------------------------------------------------- tarefas (processos)

def tarefa_ajuste(spec: dict) -> dict:
    """Um ajuste livre a partir de um ponto de partida. spec: ano, area, n_treino, n_teste,
    inicio ('dado' | 'permutado' | 'neutro'), a, b, c (conjuntos 'dados', nos itens válidos)."""
    info, (U, th, _), _, iv = carregar(spec["ano"], spec["area"], spec["n_treino"], spec["n_teste"])
    U = U[:, iv]
    a, b, c = spec["a"], spec["b"], spec["c"]
    perm = np.arange(len(a))
    if spec["inicio"] == "permutado":
        perm = melhor_permutacao(U, th, a, b, c)
        a, b, c = a[perm], b[perm], c[perm]
    elif spec["inicio"] == "neutro":
        a, b, c = inicio_neutro(U)
    t0 = time.time()
    ar, br, cr, perda = ajustar_em_etapas(U, th, a, b, c, iteracoes=spec["iteracoes"])
    return dict(a=ar, b=br, c=cr, perda=perda, perm=perm, segundos=time.time() - t0)


def busca_trocas(U, th, a, b, c, fixo, perm, ap, bp, cp, passagens=5, n_sub=6000):
    """Refina a atribuição dos conjuntos publicados aos itens fixos pela perda de verdade.

    A distância entre curvas não separa conjuntos parecidos (a nota é muito sensível a isso); a
    perda do EAP separa. Aceita trocas de conjuntos entre dois itens fixos e a substituição do
    conjunto de um item fixo por um conjunto livre (não usado por item fixo) que reduzam a perda
    numa subamostra. Devolve (a, b, c, perm) atualizados.
    """
    k = len(a)
    sub = np.random.default_rng(SEMENTE + 1).choice(len(U), min(n_sub, len(U)), replace=False)
    Us, ts = U[sub], th[sub]
    a, b, c, perm = a.copy(), b.copy(), c.copy(), perm.copy()

    def perda(a_, b_, c_):
        return eap_e_perda(empacotar(a_, b_, c_), Us, ts, k, com_grad=False)[0]

    atual = perda(a, b, c)
    for _ in range(passagens):
        melhorou = False
        idx = np.where(fixo)[0]
        for ii, i in enumerate(idx):
            for j in idx[ii + 1:]:                                   # troca entre dois itens fixos
                if perm[i] == perm[j]:
                    continue
                for v in (a, b, c):
                    v[i], v[j] = v[j], v[i]
                nova = perda(a, b, c)
                if nova < atual * (1 - 1e-3):
                    atual, melhorou = nova, True
                    perm[i], perm[j] = perm[j], perm[i]
                else:
                    for v in (a, b, c):
                        v[i], v[j] = v[j], v[i]
            usados = set(perm[idx])
            for m in range(k):                                       # troca por conjunto não usado
                if m in usados:
                    continue
                guarda = (a[i], b[i], c[i])
                a[i], b[i], c[i] = ap[m], bp[m], cp[m]
                nova = perda(a, b, c)
                if nova < atual * (1 - 1e-3):
                    atual, melhorou = nova, True
                    usados.discard(perm[i])
                    usados.add(m)
                    perm[i] = m
                else:
                    a[i], b[i], c[i] = guarda
        if not melhorou:
            break
    return a, b, c, perm


def podar_fixos(U, th, a, b, c, fixo, perm, a_l, b_l, c_l, iteracoes, n_sub=6000):
    """Desfaz atribuições erradas: um item fixo volta a ser livre (partindo do valor do ajuste livre)
    se, reestimado sozinho, reduz muito a perda. Modifica `fixo` e `perm` no lugar; devolve a, b, c
    com os itens livres reestimados."""
    k = len(a)
    sub = np.random.default_rng(SEMENTE + 2).choice(len(U), min(n_sub, len(U)), replace=False)
    Us, ts = U[sub], th[sub]
    atual = eap_e_perda(empacotar(a, b, c), Us, ts, k, False)[0] / len(Us)
    for _ in range(3):
        mudou = False
        for i in np.where(fixo)[0]:
            a2, b2, c2 = a.copy(), b.copy(), c.copy()
            a2[i], b2[i], c2[i] = a_l[i], b_l[i], c_l[i]
            livre = np.zeros(k, bool)
            livre[i] = True
            a2, b2, c2, nova = ajustar(Us, ts, a2, b2, c2, livre=livre, maxiter=150)
            if nova < 0.7 * atual:
                a, b, c, atual = a2, b2, c2, nova
                fixo[i], perm[i], mudou = False, -1, True
        if not mudou:
            break
    if (~fixo).any():
        a, b, c, _ = ajustar_em_etapas(U, th, a, b, c, livre=~fixo, iteracoes=iteracoes)
    return a, b, c


def tarefa_hibrido(spec: dict) -> dict:
    """Itens que coincidem com um conjunto publicado (dist < τ) recebem os valores publicados;
    os demais são reestimados com os primeiros fixos.

    Duas rodadas: (τ) casa pela distância de curva e refina por trocas na perda; reestima os itens
    livres; (2τ) tenta casar os livres com os conjuntos que sobraram e repete.
    """
    info, (U, th, _), _, iv = carregar(spec["ano"], spec["area"], spec["n_treino"], spec["n_teste"])
    U = U[:, iv]
    a, b, c = (spec[k].copy() for k in "abc")                      # reconstruídos (ajuste livre)
    a_l, b_l, c_l = a.copy(), b.copy(), c.copy()
    ap, bp, cp = spec["ap"], spec["bp"], spec["cp"]                # conjuntos dados
    k = len(a)
    t0 = time.time()
    fixo = np.zeros(k, bool)
    perm = np.full(k, -1)
    for tau in (spec["tau"], 2 * spec["tau"]):
        livres = np.where(~fixo)[0]
        usados = set(perm[fixo])
        sobra = np.array([m for m in range(k) if m not in usados])
        if len(livres) == 0 or len(sobra) == 0:
            break
        D = distancia_icc(a[livres], b[livres], c[livres], ap[sobra], bp[sobra], cp[sobra])
        lin, col = linear_sum_assignment(D)
        novos = [(livres[l], sobra[m]) for l, m in zip(lin, col) if D[l, m] < tau]
        for i, m in novos:
            a[i], b[i], c[i], fixo[i], perm[i] = ap[m], bp[m], cp[m], True, m
        a, b, c, perm = busca_trocas(U, th, a, b, c, fixo, perm, ap, bp, cp)
        if (~fixo).any():
            a, b, c, _ = ajustar_em_etapas(U, th, a, b, c, livre=~fixo, iteracoes=spec["iteracoes"])
    a, b, c = podar_fixos(U, th, a, b, c, fixo, perm, a_l, b_l, c_l, spec["iteracoes"])
    perda = eap_e_perda(empacotar(a, b, c), U, th, k, False)[0] / len(U)
    if (~fixo).any():
        # acabamento: os itens livres também partem dos valores do ajuste livre (os itens de b alto
        # são mal determinados e o ponto de partida importa); fica o de menor perda
        a2, b2, c2 = a.copy(), b.copy(), c.copy()
        a2[~fixo], b2[~fixo], c2[~fixo] = a_l[~fixo], b_l[~fixo], c_l[~fixo]
        a2, b2, c2, p2 = ajustar_em_etapas(U, th, a2, b2, c2, livre=~fixo,
                                           iteracoes=tuple(3 * i // 2 for i in spec["iteracoes"]))
        if p2 < perda:
            a, b, c, perda = a2, b2, c2, p2
    return dict(a=a, b=b, c=c, perda=perda, fixo=fixo, perm=perm, segundos=time.time() - t0)


def tarefa_anulado(spec: dict) -> dict:
    """Refaz o ajuste livre com o item anulado incluído (parâmetros livres, partida neutra): se ele
    entrasse na nota, o ajuste lhe daria uma curva informativa e a perda cairia."""
    info, (U, th, _), _, iv = carregar(spec["ano"], spec["area"], spec["n_treino"], spec["n_teste"])
    k = U.shape[1]
    a, b, c = (np.full(k, v) for v in (1.5, 2.0, 0.15))
    a[iv], b[iv], c[iv] = spec["a"], spec["b"], spec["c"]
    ar, br, cr, perda = ajustar_em_etapas(U, th, a, b, c, iteracoes=spec["iteracoes"])
    inv = np.where(~info["valido"])[0]
    P = tri.prob(np.array([-2.0, 2.0]), ar[inv], br[inv], cr[inv])
    return dict(perda=perda, itens=[int(i) for i in inv], a=ar[inv], b=br[inv], c=cr[inv],
                variacao_P=(P[1] - P[0]).tolist())


def _executar(fn, specs: list[dict], processos: int) -> list:
    import multiprocessing as mp
    with ProcessPoolExecutor(max_workers=processos, mp_context=mp.get_context("spawn")) as ex:
        return list(ex.map(fn, specs))


# --------------------------------------------------------------------------- cenários

def estragar(a, b, c, seed, n_perm=10, ruido=False):
    """Estraga parâmetros: permuta os conjuntos entre n_perm itens (e, se `ruido`, perturba todos:
    a·exp(N(0, 0,25)), b + N(0, 0,3), c·exp(N(0, 0,3))). Devolve (a, b, c, índices permutados)."""
    rng = np.random.default_rng(seed)
    a, b, c = a.copy(), b.copy(), c.copy()
    sel = np.sort(rng.choice(len(a), n_perm, replace=False))
    p = rng.permutation(sel)
    while np.any(p == sel):
        p = rng.permutation(sel)
    a[sel], b[sel], c[sel] = a[p], b[p], c[p]
    if ruido:
        a = a * np.exp(rng.normal(0, 0.25, len(a)))
        b = b + rng.normal(0, 0.3, len(b))
        c = np.clip(c * np.exp(rng.normal(0, 0.3, len(c))), 0.01, 0.45)
    return a, b, c, sel


def resumo_distancias(d: np.ndarray) -> dict:
    return dict(media=float(d.mean()), mediana=float(np.median(d)), maximo=float(d.max()),
                n_acima_tau=int((d > TAU).sum()), n_itens=int(len(d)))


def rmse(x, y):
    return float(np.sqrt(np.mean((x - y) ** 2)))


def analisar(nome, cen, fits, hib, anulado, n_treino, n_teste):
    """Monta as métricas de um cenário."""
    ano, area = cen["ano"], cen["area"]
    info, treino, teste, iv = carregar(ano, area, n_treino, n_teste)
    Ut, tht, ct = treino[0][:, iv], treino[1], treino[2]
    Ue, the, ce = teste[0][:, iv], teste[1], teste[2]
    ad, bd, cd = cen["a"], cen["b"], cen["c"]
    # ajuste livre: o início com menor perda de treino
    ini = min(fits, key=lambda n: fits[n]["perda"])
    lv = fits[ini]
    versoes = {"dado": (ad, bd, cd), "livre": (lv["a"], lv["b"], lv["c"]),
               "hibrido": (hib["a"], hib["b"], hib["c"])}
    out = dict(cenario=nome, ano=ano, area=area, inicio_escolhido=ini,
               perdas_treino={n: f["perda"] for n, f in fits.items()},
               perda_hibrido=hib["perda"], segundos={n: f["segundos"] for n, f in fits.items()},
               n_itens=int(len(ad)), n_fixos_publicados=int(hib["fixo"].sum()))
    out["teste"] = {v: metricas(Ue, the, *p, area, ce) for v, p in versoes.items()}
    out["treino"] = {v: metricas(Ut, tht, *p, area) for v, p in versoes.items()}
    # início por início, no teste
    out["teste_por_inicio"] = {n: metricas(Ue, the, f["a"], f["b"], f["c"], area)
                               for n, f in fits.items()}
    # distâncias de curva: mesma posição e melhor conjunto publicado (permutação)
    for v in ("livre", "hibrido"):
        p = versoes[v]
        D = distancia_icc(*p, ad, bd, cd)
        perm, dist, _ = casar(*p, ad, bd, cd)
        out[f"dist_{v}_mesmo_item"] = resumo_distancias(np.diag(D))
        out[f"dist_{v}_melhor_conjunto"] = resumo_distancias(dist)
        out[f"n_reatribuidos_{v}"] = int(((perm != np.arange(len(perm))) & (dist < TAU)).sum())
        out[f"n_sem_correspondencia_{v}"] = int((dist >= TAU).sum())
        out[f"permutacao_pura_{v}"] = metricas(Ue, the, ad[perm], bd[perm], cd[perm], area)
    out["perm_inicial_nao_identidade"] = int((fits[ini]["perm"] != np.arange(len(ad))).sum())
    if "a_verd" in cen:                                       # checagem: parâmetros verdadeiros
        av, bv, cv = cen["a_verd"], cen["b_verd"], cen["c_verd"]
        out["permutados"] = [int(i) for i in cen.get("permutados", [])]
        out["recuperacao"] = {}
        for v, p in {"dado": (ad, bd, cd), **{k: versoes[k] for k in ("livre", "hibrido")}}.items():
            dv = np.diag(distancia_icc(*p, av, bv, cv))
            r = resumo_distancias(dv)
            r.update(rmse_a=rmse(p[0], av), rmse_b=rmse(p[1], bv), rmse_c=rmse(p[2], cv))
            if len(cen.get("permutados", [])):
                s = np.array(cen["permutados"])
                r["media_dist_itens_permutados"] = float(dv[s].mean())
                r["n_permutados_recuperados"] = int((dv[s] < TAU).sum())
            out["recuperacao"][v] = r
        out["teste_verdadeiro"] = metricas(Ue, the, av, bv, cv, area, ce)
        # respondentes simulados com os parâmetros verdadeiros (θ de −2,5 a 3,5, fora da amostra
        # de treino): quanto o θ muda ao trocar os parâmetros verdadeiros pelos reconstruídos
        rng = np.random.default_rng(5)
        P = tri.prob(rng.uniform(-2.5, 3.5, 3000), av, bv, cv)
        Us = (rng.random(P.shape) < P).astype(float)
        th_v = theta_eap(Us, av, bv, cv)
        out["simulado_theta"] = {}
        for v, p in versoes.items():
            d = np.abs(theta_eap(Us, *p) - th_v) * ESCALA[area]
            out["simulado_theta"][v] = dict(erro_medio=float(d.mean()), erro_p99=float(np.quantile(d, 0.99)))
    else:                                                     # real: quanto mudou e quais mudaram mais
        D = distancia_icc(*versoes["livre"], ad, bd, cd)
        dm = np.diag(D)
        perm, dist, _ = casar(*versoes["livre"], ad, bd, cd)
        top = np.argsort(-dm)[:10]
        out["mais_alterados"] = [dict(
            item=int(j), co_item=str(info["co_item"][iv][j]), dist_publicado=float(dm[j]),
            publicado=[float(ad[j]), float(bd[j]), float(cd[j])],
            livre=[float(lv["a"][j]), float(lv["b"][j]), float(lv["c"][j])],
            hibrido=[float(hib["a"][j]), float(hib["b"][j]), float(hib["c"][j])],
            melhor_conjunto_co_item=str(info["co_item"][iv][perm[j]]),
            dist_melhor_conjunto=float(dist[j])) for j in top]
    if anulado is not None:
        out["item_anulado"] = dict(
            perda_44=lv["perda"], perda_45=anulado["perda"], a=[float(x) for x in anulado["a"]],
            b=[float(x) for x in anulado["b"]], c=[float(x) for x in anulado["c"]],
            variacao_P_entre_menos2_e_2=anulado["variacao_P"])
    return out


def escrever_csv(caminho: Path, reais: dict, n_treino, n_teste):
    cols = ["NU_ANO", "SG_AREA", "CO_ITEM", "NU_PARAM_A", "NU_PARAM_B", "NU_PARAM_C",
            "ORIGEM", "NU_PARAM_A_PUBLICADO", "NU_PARAM_B_PUBLICADO", "NU_PARAM_C_PUBLICADO",
            "DIST_CURVA_PUBLICADO", "CO_ITEM_PARAM_PUBLICADO_MAIS_PROXIMO",
            "DIST_CURVA_MAIS_PROXIMO", "NU_PARAM_A_LIVRE", "NU_PARAM_B_LIVRE", "NU_PARAM_C_LIVRE",
            "VARIACAO_P_ENTRE_MENOS2_E_2"]
    f6 = lambda x: "" if x is None or not np.isfinite(x) else f"{x:.5f}"  # noqa: E731
    with open(caminho, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for (ano, area), r in reais.items():
            info, _, _, iv = carregar(ano, area, n_treino, n_teste)
            cen, res = r["cenario"], r["saida"]
            fits = res["fits"]
            lv, hib, usar = fits["livre"], fits["hibrido"], res["versao_final"]
            fin = hib if usar == "hibrido" else lv
            perm, dist, _ = casar(fin["a"], fin["b"], fin["c"], cen["a"], cen["b"], cen["c"])
            dmesmo = np.diag(distancia_icc(fin["a"], fin["b"], fin["c"], cen["a"], cen["b"], cen["c"]))
            pos = {int(c): j for j, c in enumerate(info["co_item"][iv])}
            Pf = tri.prob(np.array([-2.0, 2.0]), fin["a"], fin["b"], fin["c"])
            var_p = Pf[1] - Pf[0]                          # perto de 0: o item quase não pesa na nota
            for j_global, co in enumerate(info["co_item"]):
                j = pos.get(int(co))
                if j is None:                               # item anulado: sem parâmetro
                    w.writerow([ano, area, co, "", "", "", "anulado"] + [""] * 10)
                    continue
                if dmesmo[j] < TAU and (usar == "livre" or not hib["fixo"][j]):
                    origem = "estimado (curva igual à publicada)"
                elif usar == "hibrido" and hib["fixo"][j]:
                    origem = ("publicado do próprio item" if perm[j] == j
                              else "publicado de outro item (reatribuído)")
                else:
                    origem = "estimado"
                w.writerow([ano, area, co, f6(fin["a"][j]), f6(fin["b"][j]), f6(fin["c"][j]),
                            origem, f6(cen["a"][j]), f6(cen["b"][j]), f6(cen["c"][j]),
                            f6(dmesmo[j]), info["co_item"][iv][perm[j]], f6(dist[j]),
                            f6(lv["a"][j]), f6(lv["b"][j]), f6(lv["c"][j]), f6(var_p[j])])


# --------------------------------------------------------------------------- principal

def fmt_tab(res: dict) -> str:
    """Linhas Markdown resumindo antes/depois no teste, por cenário."""
    linhas = ["| Cenário | Parâmetros | r | Erro médio | Erro p99 | Erro máx. | > 1 ponto |",
              "|---|---|---|---|---|---|---|"]
    for nome, r in res.items():
        for v, rot in (("dado", "antes (publicados/estragados)"), ("livre", "ajuste livre"),
                       ("hibrido", "híbrido")):
            m = r["teste"][v]
            linhas.append(f"| {nome} | {rot} | {m['r']:.5f} | {m['erro_medio']:.3f} | "
                          f"{m['erro_p99']:.3f} | {m['erro_max']:.2f} | {100 * m['frac_acima_1']:.2f}% |")
    return "\n".join(linhas)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--n-treino", type=int, default=20000)
    ap.add_argument("--n-teste", type=int, default=12000)
    ap.add_argument("--processos", type=int, default=12)
    ap.add_argument("--taus", type=float, nargs="+", default=[0.015, 0.03, 0.05],
                    help="tolerâncias de distância de curva testadas na etapa híbrida (fica a de menor perda)")
    ap.add_argument("--rapido", action="store_true", help="poucas iterações (só para testar o código)")
    ap.add_argument("--saida-json", type=Path, default=AQUI / "validacao_recalibracao.json")
    ap.add_argument("--saida-csv", type=Path, default=AQUI / "parametros_recalibrados.csv")
    args = ap.parse_args()
    its = (60, 60, 60) if args.rapido else (400, 500, 500)
    nt, ne = args.n_treino, args.n_teste

    # ---- cenários: dois reais (suspeitos) e três checagens em 2019 CN (área-edição boa)
    cenarios = {}
    for ano, area in ((2019, "MT"), (2018, "CN")):
        info, _, _, iv = carregar(ano, area, nt, ne)
        cenarios[f"real_{ano}_{area}"] = dict(ano=ano, area=area, a=info["a"][iv], b=info["b"][iv],
                                              c=info["c"][iv], real=True)
    info, _, _, iv = carregar(2019, "CN", nt, ne)
    av, bv, cv = info["a"][iv], info["b"][iv], info["c"][iv]
    a1, b1, c1, s1 = estragar(av, bv, cv, 11, 10, ruido=False)
    a2, b2, c2, s2 = estragar(av, bv, cv, 12, 10, ruido=True)
    base = dict(ano=2019, area="CN", a_verd=av, b_verd=bv, c_verd=cv)
    cenarios["chk_perm10"] = dict(a=a1, b=b1, c=c1, permutados=s1, **base)
    cenarios["chk_perm10_ruido"] = dict(a=a2, b=b2, c=c2, permutados=s2, **base)
    cenarios["chk_neutro"] = dict(a=av, b=bv, c=cv, **base)   # só para casar com os conjuntos reais

    # ---- fase 1: ajustes livres em paralelo
    specs, chaves = [], []
    for nome, cen in cenarios.items():
        inicios = ("neutro",) if nome == "chk_neutro" else ("dado", "permutado")
        for ini in inicios:
            specs.append(dict(ano=cen["ano"], area=cen["area"], n_treino=nt, n_teste=ne, inicio=ini,
                              a=cen["a"], b=cen["b"], c=cen["c"], iteracoes=its))
            chaves.append((nome, ini))
    t0 = time.time()
    print(f"fase 1: {len(specs)} ajustes livres em paralelo", flush=True)
    saidas = _executar(tarefa_ajuste, specs, args.processos)
    fits = {n: {} for n in cenarios}
    for (nome, ini), s in zip(chaves, saidas):
        fits[nome][ini] = s
        print(f"  {nome:18s} início {ini:10s} perda/n = {s['perda']:.3e}  ({s['segundos']:.0f} s)",
              flush=True)

    # ---- fase 2: híbrido (todos) e item anulado (2019 MT)
    specs2, chaves2 = [], []
    for nome, cen in cenarios.items():
        melhor = min(fits[nome], key=lambda n: fits[nome][n]["perda"])
        f = fits[nome][melhor]
        for tau in args.taus:
            specs2.append(dict(ano=cen["ano"], area=cen["area"], n_treino=nt, n_teste=ne, a=f["a"],
                               b=f["b"], c=f["c"], ap=cen["a"], bp=cen["b"], cp=cen["c"], tau=tau,
                               iteracoes=its))
            chaves2.append((nome, tau))
    print(f"fase 2: etapa híbrida ({len(specs2)} tarefas) e item anulado", flush=True)
    r_mt = fits["real_2019_MT"]
    spec_anul = dict(ano=2019, area="MT", n_treino=nt, n_teste=ne, iteracoes=its,
                     **{k: r_mt[min(r_mt, key=lambda n: r_mt[n]["perda"])][k] for k in "abc"})
    import multiprocessing as mp
    with ProcessPoolExecutor(max_workers=args.processos, mp_context=mp.get_context("spawn")) as ex:
        fut_anul = ex.submit(tarefa_anulado, spec_anul)
        saidas2 = list(ex.map(tarefa_hibrido, specs2))
        anulado = fut_anul.result()
    hibs, perdas_tau = {}, {n: {} for n in cenarios}
    for (nome, tau), h in zip(chaves2, saidas2):
        perdas_tau[nome][tau] = h["perda"]
        print(f"  {nome:18s} tau={tau:.3f}: fixos nos publicados {int(h['fixo'].sum())}/{len(h['fixo'])}  "
              f"perda/n = {h['perda']:.3e}", flush=True)
    for nome in cenarios:
        # entre as tolerâncias com perda até 1,5 × a menor, a que fixa mais itens nos valores publicados
        menor = min(perdas_tau[nome].values())
        cand = [(-int(h["fixo"].sum()), h["perda"], tau) for (n, tau), h in zip(chaves2, saidas2)
                if n == nome and h["perda"] <= 1.5 * menor]
        tau_ok = min(cand)[2]
        h = next(h for (n, tau), h in zip(chaves2, saidas2) if n == nome and tau == tau_ok)
        hibs[nome] = dict(h, tau=tau_ok)
    print(f"tempo total dos ajustes: {(time.time() - t0) / 60:.1f} min", flush=True)

    # ---- métricas
    res = {}
    for nome, cen in cenarios.items():
        res[nome] = analisar(nome, cen, fits[nome], hibs[nome],
                             anulado if nome == "real_2019_MT" else None, nt, ne)
        res[nome]["tau_hibrido"] = hibs[nome]["tau"]
        res[nome]["perda_hibrido_por_tau"] = {str(t): v for t, v in perdas_tau[nome].items()}
    # versão final dos reais: híbrido (valores publicados nos itens identificados) se ele reproduz
    # a nota com erro quadrático médio de no máximo 0,1 ponto; senão, o ajuste livre
    reais = {}
    for nome in ("real_2019_MT", "real_2018_CN"):
        r = res[nome]
        melhor = r["inicio_escolhido"]
        usar = "hibrido" if np.sqrt(r["perda_hibrido"]) * ESCALA[cenarios[nome]["area"]] <= 0.1 else "livre"
        r["versao_final"] = usar
        cen = cenarios[nome]
        reais[(cen["ano"], cen["area"])] = dict(cenario=cen, saida=dict(
            fits=dict(livre=fits[nome][melhor], hibrido=hibs[nome]), versao_final=usar))
    escrever_csv(args.saida_csv, reais, nt, ne)
    with open(args.saida_json, "w") as f:
        json.dump(res, f, indent=1, ensure_ascii=False)
    print("\n" + fmt_tab(res))
    for nome, r in res.items():
        print(f"\n== {nome} (início escolhido: {r['inicio_escolhido']}; híbrido: "
              f"{r['n_fixos_publicados']}/{r['n_itens']} itens com valores publicados)")
        for ini, m in r["teste_por_inicio"].items():
            print(f"   teste, ajuste livre a partir de '{ini}': r={m['r']:.6f} erro médio={m['erro_medio']:.3f}")
        for v in ("livre", "hibrido"):
            print(f"   {v}: dist. curva ao mesmo item publicado: {r[f'dist_{v}_mesmo_item']}")
            print(f"   {v}: dist. ao conjunto publicado mais próximo (permutação): {r[f'dist_{v}_melhor_conjunto']}")
            print(f"   {v}: reatribuídos={r[f'n_reatribuidos_{v}']}  sem correspondência={r[f'n_sem_correspondencia_{v}']}"
                  f"  permutação pura: erro médio={r[f'permutacao_pura_{v}']['erro_medio']:.3f}")
        if "recuperacao" in r:
            for v, x in r["recuperacao"].items():
                print(f"   recuperação ({v}): {x}")
        if "mais_alterados" in r:
            for x in r["mais_alterados"]:
                print("   ", x)
        if "item_anulado" in r:
            print("   item anulado:", r["item_anulado"])
    print(f"\ngravado: {args.saida_csv}\n         {args.saida_json}")


if __name__ == "__main__":
    main()
