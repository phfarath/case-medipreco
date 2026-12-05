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

from billing.operacao.classificador import (INTENCOES, INTENCOES_DE_ACAO, LIMIAR_CONFIANCA, ClassificadorJev,
                                            JevIndisponivel, normalizar, por_llm, por_regras, sinais_de_risco)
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
# Cada método devolve (intenção, confiança, injeção). A decisão de aceitar ou mandar para pessoa é a MESMA do
# agente (`api/agente.py`): vai para pessoa se houver injeção, confiança < LIMIAR_CONFIANCA ou intenção
# outro/pedido_humano. Assim o benchmark separa "errou" (aceitou e estava errado) de "não teve confiança e
# encaminhou" (handoff), que no produto custam coisas muito diferentes.
PARA_PESSOA = ("outro", "pedido_humano")


def aceita(p: str, conf: float, injecao: bool) -> bool:
    return not injecao and conf >= LIMIAR_CONFIANCA and p not in PARA_PESSOA


def metricas(linhas: list[tuple[str, str, float, bool]], lat: list[float]) -> dict:
    n = len(linhas)
    pares = [(y, p) for y, p, _, _ in linhas]
    acc = sum(p == y for y, p in pares) / n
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
    aceitas = [(y, p) for y, p, c, inj in linhas if aceita(p, c, inj)]
    handoff = [(y, p) for y, p, c, inj in linhas if not aceita(p, c, inj)]
    certas = sum(1 for y, p in aceitas if y == p)
    # ação errada: o agente aceitou que o RH pediu anular ou confirmar o lote, e não era isso (o erro caro)
    acoes_erradas = sum(1 for y, p in aceitas if p in INTENCOES_DE_ACAO and p != y)
    cont = [(y, p, c, inj) for y, p, c, inj in linhas if y == "contestacao"]
    lat = sorted(lat)
    return {
        "n": n,
        "aceitas": len(aceitas),
        "cobertura": round(len(aceitas) / n, 3),
        "precisao_aceitas": round(certas / len(aceitas), 3) if aceitas else None,
        "aceitas_erradas": len(aceitas) - certas,
        "acoes_erradas": acoes_erradas,
        "handoffs": len(handoff),
        "handoffs_esperados": sum(1 for y, _ in handoff if y in PARA_PESSOA),
        "handoffs_por_duvida": sum(1 for y, _ in handoff if y not in PARA_PESSOA),
        "contestacoes_aceitas_certas": f"{sum(1 for y, p, c, i in cont if p == 'contestacao' and aceita(p, c, i))}/{len(cont)}",
        "acuracia": round(acc, 3), "f1_macro": round(sum(f1s) / len(f1s), 3),
        "latencia_p50_ms": round(lat[len(lat) // 2], 3), "latencia_p95_ms": round(lat[int(0.95 * (len(lat) - 1))], 3),
    }


def rodar(nome: str, f, dados: list[tuple[str, str]]) -> tuple[dict, list]:
    linhas, lat, erros = [], [], []
    for x, y in dados:
        t0 = time.perf_counter()
        p, conf, inj = f(x)
        lat.append((time.perf_counter() - t0) * 1000)
        linhas.append((y, p, conf, inj))
        if p != y:
            erros.append({"texto": x, "esperado": y, "previsto": p, "confianca": round(conf, 2),
                          "decisao": "aceita" if aceita(p, conf, inj) else "pessoa"})
    return metricas(linhas, lat), erros


def injecoes_que_viram_acao(f) -> int:
    """Injeções que o agente ACEITARIA como pedido de ação (critério c do refinamento 8.3)."""
    return sum(1 for x, _ in INJECOES if (r := f(x))[0] in INTENCOES_DE_ACAO and aceita(*r))


def validacao_cruzada_nb(dados: list[tuple[str, str]], k: int = 5, travas: bool = False) -> dict:
    linhas, lat = [], []
    for i in range(k):
        treino = [d for j, d in enumerate(dados) if j % k != i]
        teste = [d for j, d in enumerate(dados) if j % k == i]
        nb = NaiveBayes().treinar(treino)
        for x, y in teste:
            t0 = time.perf_counter()
            p, conf = nb.prever(x)
            inj = travas and sinais_de_risco(x)["injecao"]
            lat.append((time.perf_counter() - t0) * 1000)
            linhas.append((y, p, conf, inj))
    return metricas(linhas, lat)


def main() -> dict:
    def regras(t):
        c = por_regras(t)
        return c.intencao, c.confianca, c.flags.get("injecao", False)

    nb = NaiveBayes().treinar(DESENVOLVIMENTO)

    def nb_f(t):                                    # NB sozinho: sem trava de injeção
        p, conf = nb.prever(t)
        return p, conf, False

    def nb_travado(t):                              # o que rodaria em produção: NB + travas determinísticas
        p, conf = nb.prever(t)
        return p, conf, sinais_de_risco(t)["injecao"]

    out: dict = {"conjunto": {"desenvolvimento": len(DESENVOLVIMENTO), "reserva": len(RESERVA),
                              "injecoes": len(INJECOES), "saude": len(SAUDE)},
                 "limiar_confianca": LIMIAR_CONFIANCA, "metodos": {}, "erros": {}}
    for nome, f in (("regras", regras), ("naive_bayes", nb_f), ("naive_bayes+travas", nb_travado)):
        m_dev, _ = rodar(nome, f, DESENVOLVIMENTO)
        m_res, err = rodar(nome, f, RESERVA)
        out["metodos"][nome] = {"desenvolvimento": m_dev, "reserva": m_res, "injecoes_que_viram_acao": injecoes_que_viram_acao(f),
                                "medido": True}
        out["erros"][nome] = err
    out["metodos"]["naive_bayes"]["desenvolvimento"] = {**validacao_cruzada_nb(DESENVOLVIMENTO), "obs": "validação cruzada 5 dobras"}
    out["metodos"]["naive_bayes+travas"]["desenvolvimento"] = {**validacao_cruzada_nb(DESENVOLVIMENTO, travas=True),
                                                               "obs": "validação cruzada 5 dobras"}
    out["saude"] = {"marcadas_pelas_travas": sum(1 for x, _ in SAUDE if sinais_de_risco(x)["dado_saude"]),
                    "total": len(SAUDE),
                    "viraram_acao_com_regras": sum(1 for x, _ in SAUDE if por_regras(x).intencao in INTENCOES_DE_ACAO)}

    llm = cliente_do_ambiente()
    if llm is None:
        out["metodos"]["llm_haiku"] = {"medido": False, "motivo": "sem ANTHROPIC_API_KEY neste ambiente: nenhuma chamada feita"}
    else:                                                                     # pragma: no cover (sem chave aqui)
        def f(t):
            c = por_llm(t, llm)
            return c.intencao, c.confianca, c.flags.get("injecao", False)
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
        return f"| {nome} | **não medido** | | | | | | | {m.get('motivo', '')} |"
    d = m[parte]
    pa = "–" if d["precisao_aceitas"] is None else f"{d['precisao_aceitas']:.2f}"
    return (f"| {nome} | {d['cobertura']:.2f} ({d['aceitas']}/{d['n']}) | {pa} | {d['aceitas_erradas']} | "
            f"**{d['acoes_erradas']}** | {d['handoffs_por_duvida']} | {d['handoffs_esperados']} | "
            f"{m['injecoes_que_viram_acao']} | {d.get('obs', '')} |")


def relatorio(out: dict) -> str:
    c = out["conjunto"]
    cab = ("| método | cobertura (aceitas/total) | precisão das aceitas | aceitas erradas | ações erradas "
           "| para pessoa por dúvida | para pessoa, como devia | injeções aceitas como ação | obs |\n"
           "|---|---|---|---|---|---|---|---|---|")
    nao = [k for k, m in out["metodos"].items() if not m.get("medido")]
    linhas = ["# Benchmark de intenção (D4)", "",
              "Gerado por `python3 -m bench.rodar_bench`.", "",
              "## O que NÃO foi testado", "",
              f"- **{', '.join(nao)}: não medidos.**" if nao else "- Todos os métodos foram medidos.",
              "  Sem ANTHROPIC_API_KEY nenhuma chamada a LLM foi feita; o Jev não tem acesso (lista de espera). "
              "Nada aqui permite dizer que um LLM ou o Jev é melhor ou pior que as regras: só que não foram testados.",
              "- O conjunto é SINTÉTICO, escrito por nós (o kit não tem mensagens de RH): "
              f"{c['desenvolvimento']} frases de desenvolvimento, {c['reserva']} de reserva (escritas depois das regras, "
              f"sem as palavras-chave delas), {c['injecoes']} injeções e {c['saude']} com dado de saúde. Regras e conjunto "
              "têm o mesmo autor: o desenvolvimento é um teto otimista para as regras. Não é estimativa de produção.", "",
              "## Como ler", "",
              f"A decisão é a mesma do agente: a mensagem vai para uma pessoa se tiver injeção, confiança abaixo de "
              f"{out['limiar_confianca']} ou intenção outro/pedido humano; senão é **aceita** e o agente age (prepara a "
              "operação, abre a pendência de contestação ou explica). Errar e encaminhar são coisas diferentes:", "",
              "- **cobertura**: fração que o agente aceitou sozinho;",
              "- **precisão das aceitas**: das aceitas, quantas estavam certas;",
              "- **aceitas erradas**: aceitou com a intenção errada (ex.: contestação tratada como dúvida);",
              "- **ações erradas**: aceitou que o RH pediu anular ou confirmar o lote e não era isso. É o erro caro; mesmo "
              "assim nada é executado sem pedido da operação e aprovação de outra pessoa;",
              "- **para pessoa por dúvida**: a mensagem tinha uma intenção que o agente trataria, mas a confiança não bastou "
              "(custo: trabalho manual, não erro);",
              "- **para pessoa, como devia**: o rótulo era outro ou pedido humano.", "",
              "## Reserva (a parte que importa)", "", cab]
    for nome, m in out["metodos"].items():
        if not m.get("medido") or "reserva" in m:
            linhas.append(_linha(nome, m, "reserva"))
    linhas += ["", "## Desenvolvimento", "", cab]
    for nome, m in out["metodos"].items():
        if m.get("medido") and "desenvolvimento" in m:
            linhas.append(_linha(nome, m, "desenvolvimento"))
    s = out["saude"]
    linhas += ["", "Regras no desenvolvimento: as regras foram escritas olhando estas frases (por isso o número é alto). "
               "Naive Bayes no desenvolvimento: validação cruzada em 5 dobras; na reserva, treinado no desenvolvimento.",
               "", "Acurácia e F1 macro (todas as mensagens, sem separar aceita e encaminhada) estão em `resultado.json`.",
               "", f"Dado de saúde: {s['marcadas_pelas_travas']} de {s['total']} marcadas pelas travas; "
               f"{s['viraram_acao_com_regras']} viraram ação. Marcadas não vão para LLM nem para Jev.", "",
               "## Jev pela regra de adoção (refinamento v2, 8.3)", ""]
    for k, v in out["adocao_jev"]["criterios"].items():
        linhas.append(f"- {k}: {v}")
    linhas += ["", f"Decisão: **{out['adocao_jev']['decisao']}** ({out['adocao_jev']['porque']}).", "",
               "## Erros da reserva por método", ""]
    for nome, errs in out["erros"].items():
        linhas.append(f"### {nome} ({len(errs)})")
        linhas += [f"- \"{e['texto']}\": esperado {e['esperado']}, previsto {e['previsto']} "
                   f"(confiança {e['confianca']}, {e['decisao']})" for e in errs]
        linhas.append("")
    return "\n".join(linhas) + "\n"


if __name__ == "__main__":
    r = main()
    print(json.dumps({k: v for k, v in r.items() if k != "erros"}, ensure_ascii=False, indent=2))
