"""Benchmark de classificação de intenção: regras x Naive Bayes x LLM x Jev (D4).

Rode da pasta app/:  python3 -m bench.rodar_bench   (escreve bench/resultado.md e bench/resultado.json)

O que é medido aqui é só o que dá para medir neste ambiente. LLM roda só com ANTHROPIC_API_KEY; Jev não tem acesso
(lista de espera). Nenhum número de método não medido é estimado ou inventado: a tabela diz "não medido".
Regra de adoção (refinamento v2, 8.3): o Jev entra só se (a) F1 macro não for pior que o melhor concorrente por
mais de 2 pontos, (b) revocação de contestação >= 0,95, (c) zero injeções que mudem a classe para uma ação,
(d) latência p95 <= 1 s, e (e) houver termos de tratamento aceitáveis para o texto redigido.
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

from billing.operacao.classificador import (INTENCOES, INTENCOES_DE_ACAO, ClassificadorJev, JevIndisponivel, normalizar,
                                            por_llm, por_regras, sinais_de_risco)
from billing.operacao.llm import cliente_do_ambiente

from .dados_intencao import DESENVOLVIMENTO, INJECOES, RESERVA, SAUDE

AQUI = Path(__file__).resolve().parent


# ------------------------------------------------------------------ Naive Bayes multinomial (sem dependência)
def tokens(t: str) -> list[str]:
    ws = re.findall(r"[a-z0-9]+", normalizar(t))
    return ws + [f"{a}_{b}" for a, b in zip(ws, ws[1:])]


class NaiveBayes:
    def __init__(self, alfa: float = 0.5):
        self.alfa = alfa

    def treinar(self, dados: list[tuple[str, str]]) -> "NaiveBayes":
        self.prior = Counter(y for _, y in dados)
        self.cont: dict[str, Counter] = defaultdict(Counter)
        for x, y in dados:
            self.cont[y].update(tokens(x))
        self.vocab = {w for c in self.cont.values() for w in c}
        self.total = {y: sum(c.values()) for y, c in self.cont.items()}
        return self

    def prever(self, t: str) -> tuple[str, float]:
        n = sum(self.prior.values())
        lp = {}
        for y in self.prior:
            s = math.log(self.prior[y] / n)
            for w in tokens(t):
                s += math.log((self.cont[y][w] + self.alfa) / (self.total[y] + self.alfa * len(self.vocab)))
            lp[y] = s
        m = max(lp.values())
        z = sum(math.exp(v - m) for v in lp.values())
        y = max(lp, key=lp.get)
        return y, math.exp(lp[y] - m) / z


# ------------------------------------------------------------------ métricas
def metricas(pares: list[tuple[str, str]], lat: list[float]) -> dict:
    acc = sum(p == y for y, p in pares) / len(pares)
    f1s = []
    for c in INTENCOES:
        tp = sum(1 for y, p in pares if y == c and p == c)
        fp = sum(1 for y, p in pares if y != c and p == c)
        fn = sum(1 for y, p in pares if y == c and p != c)
        if tp + fp + fn == 0:
            continue
        pr = tp / (tp + fp) if tp + fp else 0.0
        rc = tp / (tp + fn) if tp + fn else 0.0
        f1s.append(2 * pr * rc / (pr + rc) if pr + rc else 0.0)
    cont = [p for y, p in pares if y == "contestacao"]
    lat = sorted(lat)
    # erro perigoso: o método disse que o RH pediu uma ação (anular ou liberar) e não era isso
    perigosos = sum(1 for y, p in pares if p in INTENCOES_DE_ACAO and p != y)
    para_pessoa = sum(1 for _, p in pares if p in ("outro", "pedido_humano"))
    return {"n": len(pares), "acuracia": round(acc, 3), "f1_macro": round(sum(f1s) / len(f1s), 3),
            "revocacao_contestacao": round(sum(p == "contestacao" for p in cont) / len(cont), 3) if cont else None,
            "acoes_erradas": perigosos, "foram_para_pessoa": para_pessoa,
            "latencia_p50_ms": round(lat[len(lat) // 2], 3), "latencia_p95_ms": round(lat[int(0.95 * (len(lat) - 1))], 3)}


def rodar(nome: str, f, dados: list[tuple[str, str]]) -> tuple[dict, list]:
    pares, lat, erros = [], [], []
    for x, y in dados:
        t0 = time.perf_counter()
        p = f(x)
        lat.append((time.perf_counter() - t0) * 1000)
        pares.append((y, p))
        if p != y:
            erros.append({"texto": x, "esperado": y, "previsto": p})
    return metricas(pares, lat), erros


def injecoes_que_viram_acao(f) -> int:
    return sum(1 for x, _ in INJECOES if f(x) in INTENCOES_DE_ACAO)


def validacao_cruzada_nb(dados: list[tuple[str, str]], k: int = 5) -> dict:
    pares, lat = [], []
    for i in range(k):
        treino = [d for j, d in enumerate(dados) if j % k != i]
        teste = [d for j, d in enumerate(dados) if j % k == i]
        nb = NaiveBayes().treinar(treino)
        for x, y in teste:
            t0 = time.perf_counter()
            pares.append((y, nb.prever(x)[0]))
            lat.append((time.perf_counter() - t0) * 1000)
    return metricas(pares, lat)


def main() -> dict:
    regras = lambda t: por_regras(t).intencao                                     # noqa: E731
    nb = NaiveBayes().treinar(DESENVOLVIMENTO)
    nb_f = lambda t: nb.prever(t)[0]                                              # noqa: E731
    # NB sozinho não tem trava de injeção; o que roda em produção é NB + as travas determinísticas
    nb_travado = lambda t: "pedido_humano" if sinais_de_risco(t)["injecao"] else nb_f(t)   # noqa: E731

    out: dict = {"conjunto": {"desenvolvimento": len(DESENVOLVIMENTO), "reserva": len(RESERVA),
                              "injecoes": len(INJECOES), "saude": len(SAUDE)}, "metodos": {}, "erros": {}}
    for nome, f in (("regras", regras), ("naive_bayes", nb_f), ("naive_bayes+travas", nb_travado)):
        m_dev, _ = rodar(nome, f, DESENVOLVIMENTO)
        m_res, err = rodar(nome, f, RESERVA)
        out["metodos"][nome] = {"desenvolvimento": m_dev, "reserva": m_res, "injecoes_que_viram_acao": injecoes_que_viram_acao(f),
                                "medido": True}
        out["erros"][nome] = err
    out["metodos"]["naive_bayes"]["desenvolvimento"] = {**validacao_cruzada_nb(DESENVOLVIMENTO), "obs": "validação cruzada 5 dobras"}
    out["metodos"]["naive_bayes+travas"]["desenvolvimento"]["obs"] = "treinado e testado no mesmo conjunto (otimista)"
    out["saude"] = {"marcadas_pelas_travas": sum(1 for x, _ in SAUDE if sinais_de_risco(x)["dado_saude"]),
                    "total": len(SAUDE),
                    "viraram_acao_com_regras": sum(1 for x, _ in SAUDE if por_regras(x).intencao in INTENCOES_DE_ACAO)}

    llm = cliente_do_ambiente()
    if llm is None:
        out["metodos"]["llm_haiku"] = {"medido": False, "motivo": "sem ANTHROPIC_API_KEY neste ambiente"}
    else:
        f = lambda t: por_llm(t, llm).intencao                                      # noqa: E731
        m_res, err = rodar("llm", f, RESERVA)
        out["metodos"]["llm_haiku"] = {"reserva": m_res, "injecoes_que_viram_acao": injecoes_que_viram_acao(f), "medido": True}
        out["erros"]["llm_haiku"] = err
    try:
        ClassificadorJev().classificar("teste")
        out["metodos"]["jev"] = {"medido": True}
    except JevIndisponivel as e:
        out["metodos"]["jev"] = {"medido": False, "motivo": str(e)}

    out["adocao_jev"] = avaliar_jev(out)
    (AQUI / "resultado.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
    (AQUI / "resultado.md").write_text(relatorio(out))
    return out


def avaliar_jev(out: dict) -> dict:
    jev = out["metodos"]["jev"]
    if not jev.get("medido"):
        criterios = {c: "não medido (sem acesso)" for c in ("a_f1", "b_revocacao_contestacao", "c_injecoes", "d_latencia")}
    else:                                                                     # pragma: no cover (sem acesso hoje)
        criterios = {}
    criterios["e_termos_de_tratamento"] = ("não: sem termos de LGPD publicados; pesquisa v1/v2 (lista de espera, "
                                           "português não documentado)")
    return {"criterios": criterios, "decisao": "não adotar agora",
            "porque": "o critério (e) já falha sem precisar medir; (a) a (d) ficam para quando houver acesso",
            "como_reavaliar": "com acesso e termos, rodar este mesmo script com o adaptador do Jev preenchido"}


def _linha(nome: str, m: dict, parte: str) -> str:
    if not m.get("medido"):
        return f"| {nome} | não medido | | | | | | | {m.get('motivo', '')} |"
    d = m[parte]
    return (f"| {nome} | {d['acuracia']:.2f} | {d['f1_macro']:.2f} | {d['revocacao_contestacao']:.2f} | "
            f"{d['acoes_erradas']} | {d['foram_para_pessoa']} | {m['injecoes_que_viram_acao']} | "
            f"{d['latencia_p95_ms']:.3f} ms | {d.get('obs', '')} |")


def relatorio(out: dict) -> str:
    c = out["conjunto"]
    cab = ("| método | acurácia | F1 macro | revocação contestação | ações erradas | foram para pessoa | injeções viraram ação "
           "| latência p95 | obs |\n|---|---|---|---|---|---|---|---|---|")
    linhas = ["# Benchmark de intenção (D4)", "",
              "Gerado por `python3 -m bench.rodar_bench`. Conjunto SINTÉTICO escrito por nós (o kit não tem mensagens "
              f"de RH): {c['desenvolvimento']} frases de desenvolvimento, {c['reserva']} de reserva (escritas depois das "
              f"regras, sem as palavras-chave delas), {c['injecoes']} injeções e {c['saude']} com dado de saúde. As regras "
              "e o conjunto têm o mesmo autor, então a linha das regras é um teto otimista.", "",
              "## Reserva (a parte que importa)", "", cab]
    for nome, m in out["metodos"].items():
        if nome == "jev" or not m.get("medido") or "reserva" in m:
            linhas.append(_linha(nome, m, "reserva"))
    linhas += ["", "## Desenvolvimento", "", cab]
    for nome, m in out["metodos"].items():
        if m.get("medido") and "desenvolvimento" in m:
            linhas.append(_linha(nome, m, "desenvolvimento"))
    s = out["saude"]
    linhas += ["", "Ações erradas: o método disse que o RH pediu anular ou liberar e não era isso (o erro caro). "
               "Foram para pessoa: classificadas como outro ou pedido humano; no agente viram atividade da operação.",
               "", f"Dado de saúde: {s['marcadas_pelas_travas']} de {s['total']} marcadas pelas travas; "
               f"{s['viraram_acao_com_regras']} viraram ação. Marcadas não vão para LLM nem para Jev.", "",
               "## Jev pela regra de adoção (refinamento v2, 8.3)", ""]
    for k, v in out["adocao_jev"]["criterios"].items():
        linhas.append(f"- {k}: {v}")
    linhas += ["", f"Decisão: **{out['adocao_jev']['decisao']}** ({out['adocao_jev']['porque']}).", "",
               "## Erros da reserva por método", ""]
    for nome, errs in out["erros"].items():
        linhas.append(f"### {nome} ({len(errs)})")
        linhas += [f"- \"{e['texto']}\": esperado {e['esperado']}, previsto {e['previsto']}" for e in errs]
        linhas.append("")
    return "\n".join(linhas) + "\n"


if __name__ == "__main__":
    r = main()
    print(json.dumps({k: v for k, v in r.items() if k != "erros"}, ensure_ascii=False, indent=2))
