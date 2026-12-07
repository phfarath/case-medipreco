"""Agente operacional do D4: ferramentas tipadas, workflows determinísticos, conversas e operações aprovadas.

O agente de uma organização é o estado em `billing.operacao.registro` mais as funções deste arquivo. Ele reage a
eventos do domínio (`Estado.avisar`) e ao relógio (`tick`), e só chama LLM quando há texto livre para entender
ou para redigir. Regras que valem para tudo aqui:

- Número, prazo e estado vêm de código (Billing Core, base, janela de fechamento). O LLM nunca escreve um número:
  o texto dele usa marcadores de fatos, e o verificador recusa o resto (billing.operacao.fatos).
- O agente lê livre (dentro da organização) e escreve só rascunho: conversa, atividade e PROPOSTA de operação.
  Anular um lote exige uma pessoa da operação que pede e outra, com papel de aprovador, que aprova.
- O que vai para o LLM são fatos agregados (contagens, valores, datas, cláusulas). Nenhuma vida, nem opaca.
- Tudo fica registrado: chamadas (ferramenta, classificação, redação, verificação) com tokens, custo e latência,
  e a trilha de cada cadeia, do envio do arquivo até a mudança de valor.
"""
from __future__ import annotations

import calendar
import json
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Callable

from billing.core.contratos import ContratoVersao
from billing.fechamento.janela import janela
from billing.operacao.classificador import Classificacao, ClassificadorJev, Classificador, sinais_de_risco
from billing.operacao.fatos import Fato, Relacao, montar, verificar
from billing.operacao.llm import MODELO_PEQUENO, ClienteLLM
from billing.operacao.registro import RegistroOperacional

from .auth import Usuario
from .servicos import Estado, prazo
from .turno import (CONSULTAS, FerramentaNaoEncontrada, consultar, saida_json, SISTEMA_REDATOR, VERSAO_CONTRATO, TEMPLATES_FIXOS, numeros_no_texto, tpl_explicacao,  # noqa: F401  reexportados
                    tpl_lote_suspeito)

AGENTE = "agente"
SLA_RESPOSTA = timedelta(hours=24)
ESCALAR_ANTES_DA_JANELA = timedelta(days=2)
AVISO_PRE_FECHAMENTO = timedelta(days=3)
MESES = {"janeiro": 1, "fevereiro": 2, "marco": 3, "março": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7,
         "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}


class NaoEncontrado(FerramentaNaoEncontrada):
    pass


@dataclass
class Saida:
    """Resultado de uma ferramenta: dados agregados para a tela + fatos para o texto."""
    dados: dict
    fatos: dict[str, Fato]
    relacoes: tuple[Relacao, ...] = ()           # aritmética entre fatos, declarada aqui e conferida no verificador


# =====================================================================================================================
# Ferramentas tipadas (leitura, sempre dentro de uma organização já autorizada; só agregados)
# =====================================================================================================================
class Ferramentas:
    def __init__(self, e: Estado):
        self.e = e

    def _fato(self, org: str, fid: str, conceito: str, valor: Any, unidade: str, fonte: str,
              comp: str | None = None) -> Fato:
        return Fato(fid, conceito, valor, unidade, org, fonte, comp)

    def _contrato_principal(self, org: str, competencia: str | None = None) -> ContratoVersao:
        cs = self.e.contratos_da_org(org)
        if not cs:
            raise NaoEncontrado(org)
        return cs[0]

    # ---------------------------------------------------------------- prévia
    def previa(self, org: str) -> Saida:
        agora = self.e.agora()
        proj = self.e.base(incluir_quarentena=True) if self.e.lotes_em_quarentena(org) else None
        contratos, fatos = [], {}
        for i, c in enumerate(self.e.contratos_da_org(org)):
            comp = prazo(c, agora)["competencia"]
            calc = self.e.calcular(c, comp, agora, detalhar=False)
            j = janela(c, comp)
            d = {"contrato_id": c.contrato_id, "competencia": comp, "quantidade": self.e._quantidade(calc),
                 "total_confirmado": str(calc.total), "janela_abre_em": j.abre_em.isoformat(),
                 "bloqueios": len(self.e.bloqueios_de_fechamento(c.contrato_id, comp)),
                 "hipoteses": sorted(n for n, p in c.params.items() if p.status == "hipotese")}
            sfx = f"_{i}" if i else ""
            fonte = f"previa:{c.contrato_id}/{comp}@{agora.isoformat()}"
            unidade = calc.linhas[0].base_calculo
            conceito_qtd = {"titulares": "titulares_confirmados", "vidas-dia": "vidas_dia_confirmadas"}.get(unidade, "vidas_confirmadas")
            fatos.update({f"comp{sfx}": self._fato(org, f"comp{sfx}", "competencia", comp, "competencia", fonte, comp),
                          f"total{sfx}": self._fato(org, f"total{sfx}", "total_confirmado", calc.total, "reais", fonte, comp),
                          f"vidas{sfx}": self._fato(org, f"vidas{sfx}", conceito_qtd, d["quantidade"], unidade, fonte, comp),
                          f"janela{sfx}": self._fato(org, f"janela{sfx}", "janela_fechamento", j.abre_em.date().isoformat(),
                                                     "data", f"janela:{c.contrato_id}/{comp}", comp),
                          f"bloqueios{sfx}": self._fato(org, f"bloqueios{sfx}", "pendencias_bloqueantes", d["bloqueios"],
                                                        "quantidade", fonte, comp)})
            if proj is not None:
                cp = self.e.calcular(c, comp, agora, detalhar=False, base=proj)
                d["projecao"] = {"total": str(cp.total), "quantidade": self.e._quantidade(cp),
                                 "diferenca": str(cp.total - calc.total)}
                fatos[f"proj{sfx}"] = self._fato(org, f"proj{sfx}", "total_projecao", cp.total, "reais", fonte, comp)
            contratos.append(d)
        return Saida({"org_id": org, "contratos": contratos,
                      "lotes_em_quarentena": len(self.e.lotes_em_quarentena(org))}, fatos)

    # ---------------------------------------------------------------- lote
    def status_lote(self, org: str, lote_id: str | None = None) -> Saida:
        if lote_id is None:
            ultimo = self.e.loja.um("SELECT id FROM lote WHERE org_id=? ORDER BY recebido_em DESC, rowid DESC LIMIT 1", org)
            if ultimo is None:
                raise NaoEncontrado("arquivo")
            lote_id = ultimo["id"]
        l = self.e.loja.um("SELECT * FROM lote WHERE id=? AND org_id=?", lote_id, org)
        if l is None:
            raise NaoEncontrado(lote_id)
        agora = self.e.agora()
        av = self.e.avaliar_lote(lote_id) if l["status"] != "anulado" else None
        sem = self.e.base(incluir_quarentena=True, excluir_lotes=frozenset({lote_id}))
        com = self.e.base(incluir_quarentena=True)
        melhor = None
        for c in self.e.contratos_da_org(org):
            comp = prazo(c, agora)["competencia"]
            a = self.e.calcular(c, comp, agora, detalhar=False, base=sem)
            d = self.e.calcular(c, comp, agora, detalhar=False, base=com)
            qa, qd = self.e._quantidade(a), self.e._quantidade(d)
            cruza = None
            if "faixas" in c.params:
                lims = [f["ate"] for f in c.p("faixas") if f["ate"] is not None]
                passou = [x for x in lims if (qa > x) != (qd > x)]
                cruza = f"faixa de {passou[0]:,} vidas".replace(",", ".") if passou else None
            chave = (cruza is not None, abs(d.total - a.total))
            if melhor is None or chave > melhor[0]:
                melhor = (chave, c, comp, qa, qd, a.total, d.total, cruza)
        _, c, comp, qa, qd, ta, td, cruza = melhor
        fonte = f"lote:{lote_id}"
        med = av.medidas if av else {}
        dados = {"lote": lote_id, "situacao": l["status"], "eventos": l["aceitas"], "recebido_em": l["recebido_em"],
                 "sinais": sorted(k for k, v in (av.sinais if av else {}).items() if v),
                 "fracao_retroativa": med.get("fracao_retroativa"), "fracao_entradas": med.get("fracao_entradas"),
                 "fracao_novas": med.get("fracao_novas"),
                 "impacto": {"contrato_id": c.contrato_id, "competencia": comp, "quantidade_sem_o_lote": qa,
                             "quantidade_com_o_lote": qd, "total_sem_o_lote": str(ta), "total_com_o_lote": str(td),
                             "atravessa": cruza},
                 "janela_abre_em": janela(c, comp).abre_em.isoformat()}
        f = lambda *a: self._fato(org, *a)                                    # noqa: E731
        fatos = {"lote": f("lote", "lote", lote_id, "texto", fonte, comp),
                 "eventos": f("eventos", "eventos_no_lote", l["aceitas"], "eventos", fonte, comp),
                 "comp": f("comp", "competencia", comp, "competencia", fonte, comp),
                 "vidas_antes": f("vidas_antes", "vidas_confirmadas", qa, "vidas", fonte, comp),
                 "vidas_depois": f("vidas_depois", "vidas_na_projecao", qd, "vidas", fonte, comp),
                 "total_antes": f("total_antes", "total_confirmado", ta, "reais", fonte, comp),
                 "total_depois": f("total_depois", "total_projecao", td, "reais", fonte, comp),
                 "janela": f("janela", "janela_fechamento", janela(c, comp).abre_em.date().isoformat(), "data",
                             f"janela:{c.contrato_id}/{comp}", comp)}
        if med.get("fracao_retroativa") is not None:
            fatos["retro"] = f("retro", "fracao_retroativa", med["fracao_retroativa"], "percentual", fonte, comp)
        if cruza:
            fatos["faixa"] = f("faixa", "faixa_atravessada", cruza, "texto", f"contrato:{c.contrato_id}@v{c.versao}", comp)
        return Saida(dados, fatos)

    # ---------------------------------------------------------------- contagem cobrada x contagem do cliente
    def explicar_contagem(self, org: str, competencia: str | None = None, contagem_cliente: int | None = None,
                          nota_id: str | None = None) -> Saida:
        """Por que a nota cobrou N vidas: decompõe a diferença em saídas comunicadas depois da contagem,
        separadas pela data em que aconteceram em relação ao dia do corte. Só contagens; nenhuma vida sai daqui."""
        clientes = {c.cliente: c for c in self.e.contratos_da_org(org)}
        itens = [n for n in self.e.notas if n["cliente"] in clientes and (not nota_id or n["nota_id"] == nota_id)]
        if not competencia and itens:
            competencia = max(n["competencia"] for n in itens)
        itens = [n for n in itens if n["competencia"] == competencia]
        if not itens:
            raise NaoEncontrado("nota")
        if len({n["nota_id"] for n in itens}) > 1:
            return Saida({"pedir_nota": True}, {})
        c = clientes[itens[0]["cliente"]]
        if c.tipo_regra != "foto_dia" or nota_id:
            return self._nota_conciliada(org, c, itens[0]["nota_id"], competencia)
        agora = self.e.agora()
        contagem_em = datetime.fromisoformat(itens[0]["contagem_em"])
        corte = contagem_em.date()
        a, m = map(int, competencia.split("-"))
        ini, fim = date(a, m, 1), date(a, m, calendar.monthrange(a, m)[1])
        cnpjs = set(self.e.orgs[org].cnpjs)
        cobradas = int(sum(n["quantidade"] for n in itens))
        valor_cobrado = sum(Decimal(str(n["valor_item"])) for n in itens)
        calc = self.e.calcular(c, competencia, agora)
        hoje_qtd, hoje_total = self.e._quantidade(calc), calc.total
        # HIPÓTESE (documentada): a contagem do RH é a do fim do mês, com o que ele já tinha comunicado até lá.
        # Por isso a janela das comunicações tardias vai da foto até o fim da competência. O que foi comunicado
        # depois do mês (com data no mês) entra na foto seguinte e é reportado à parte, sem entrar no texto.
        ate = min(agora, datetime(a, m, fim.day, 23, 59, 59))
        no_mes = [ev for ev in self.e.base().eventos if ev.cnpj in cnpjs and ini <= ev.informado_em <= fim]
        tardias = [ev for ev in no_mes if contagem_em < ev.processado_em <= ate]
        depois_do_mes = sum(1 for ev in no_mes if ate < ev.processado_em <= agora)
        s_antes = sum(1 for ev in tardias if ev.tipo == "saida" and ev.informado_em < corte)
        s_dia = sum(1 for ev in tardias if ev.tipo == "saida" and ev.informado_em == corte)
        s_depois = sum(1 for ev in tardias if ev.tipo == "saida" and ev.informado_em > corte)
        e_tardias = sum(1 for ev in tardias if ev.tipo == "entrada")
        saida = c.params.get("saida")
        clausula = c.params["dia_apuracao"].fonte
        nota_id = itens[0]["nota_id"]
        ref_nota = f"nota:{nota_id}"
        dados = {"nota": nota_id, "competencia": competencia, "contagem_em": contagem_em.isoformat(),
                 "clausula": clausula, "vidas_cobradas": cobradas, "valor_cobrado": str(valor_cobrado),
                 "vidas_pela_regra_hoje": hoje_qtd, "valor_pela_regra_hoje": str(hoje_total),
                 "diferenca_valor": str(valor_cobrado - hoje_total),
                 "comunicadas_depois_da_contagem": {"saidas_antes_do_corte": s_antes, "saidas_no_dia_do_corte": s_dia,
                                                    "saidas_depois_do_corte": s_depois, "entradas": e_tardias},
                 "janela_das_comunicacoes": {"de": contagem_em.isoformat(), "ate": ate.isoformat()},
                 "comunicadas_depois_do_mes": depois_do_mes,
                 "convencao_saida": {"valor": saida.valor, "status": saida.status, "fonte": saida.fonte} if saida else None,
                 "ref_calculo": calc.ref, "ref_nota": ref_nota, "contagem_cliente": contagem_cliente}
        f = lambda *a: self._fato(org, *a, competencia)                       # noqa: E731
        fatos = {"comp": f("comp", "competencia", competencia, "competencia", ref_nota),
                 "nota": f("nota", "nota", nota_id, "texto", ref_nota),
                 "cobradas": f("cobradas", "vidas_cobradas", cobradas, "vidas", ref_nota),
                 "valor_cobrado": f("valor_cobrado", "valor_cobrado", valor_cobrado, "reais", ref_nota),
                 "contagem_em": f("contagem_em", "contagem_em", contagem_em.isoformat(), "datahora", ref_nota),
                 "corte": f("corte", "corte", corte.isoformat(), "data", f"contrato:{c.contrato_id}@v{c.versao}"),
                 "clausula": f("clausula", "clausula", clausula, "texto", f"contrato:{c.contrato_id}@v{c.versao}"),
                 "regra_hoje": f("regra_hoje", "vidas_pela_regra_hoje", hoje_qtd, "vidas", calc.ref),
                 "valor_hoje": f("valor_hoje", "valor_pela_regra_hoje", hoje_total, "reais", calc.ref),
                 "dif_valor": f("dif_valor", "diferenca_valor", valor_cobrado - hoje_total, "reais", calc.ref),
                 "antes": f("antes", "saidas_antes_do_corte_informadas_depois", s_antes, "vidas", "base:eventos"),
                 "no_dia": f("no_dia", "saidas_no_dia_do_corte", s_dia, "vidas", "base:eventos"),
                 "depois": f("depois", "saidas_depois_do_corte", s_depois, "vidas", "base:eventos")}
        if contagem_cliente is not None:
            fatos["cliente"] = f("cliente", "contagem_informada_cliente", contagem_cliente, "vidas", "mensagem do RH")
            fatos["dif_vidas"] = f("dif_vidas", "diferenca_vidas", cobradas - contagem_cliente, "vidas", "aritmética")
            dados["diferenca_explicada"] = (cobradas - contagem_cliente == s_antes + s_dia + s_depois - e_tardias)
        fatos["entradas_tardias"] = f("entradas_tardias", "entradas", e_tardias, "vidas", "base:eventos")
        relacoes = [Relacao("valor cobrado menos valor pela regra de hoje", "dif_valor",
                            (("valor_cobrado", 1), ("valor_hoje", -1)))]
        if contagem_cliente is not None:
            relacoes.append(Relacao("cobradas menos contagem do cliente", "dif_vidas", (("cobradas", 1), ("cliente", -1))))
            if dados["diferenca_explicada"]:
                relacoes.append(Relacao("diferença decomposta em saídas tardias", "dif_vidas",
                                        (("antes", 1), ("no_dia", 1), ("depois", 1), ("entradas_tardias", -1))))
        return Saida(dados, fatos, tuple(relacoes))

    def _nota_conciliada(self, org, contrato, nota_id, competencia) -> Saida:
        linhas = [l for l in self.e.conciliacao.linhas if l.nota.cliente == contrato.cliente
                  and l.nota.nota_id == nota_id and l.nota.competencia == competencia]
        if not linhas:
            raise NaoEncontrado("nota")
        ref = f"nota:{nota_id}"
        fatos = {}

        # Referências agregadas da conciliação. A chave de rateio por CNPJ fica só na API.
        memoria = linhas[0].ref if len(linhas) == 1 and linhas[0].nota.chave == "nota" else ref

        def fato(chave, conceito, valor, unidade, fonte=None):
            fatos[chave] = self._fato(org, chave, conceito, valor, unidade, fonte or ref, competencia)

        fato("nota", "nota", nota_id, "texto")
        fato("comp", "competencia", competencia, "competencia")
        for chave, atributo in (("valor_cobrado", "C"), ("valor_corte", "R_corte"), ("processo", "P"),
                                ("emissao", "R_emis"), ("valor_hoje", "R_hoje")):
            conceito = "valor_pela_regra_hoje" if chave == "valor_hoje" else chave
            fato(chave, conceito, sum(getattr(l, atributo) for l in linhas), "reais", ref if atributo == "C" else memoria)
        relacoes = []
        for chave, base in (("execucao", "processo"), ("na_emissao", "emissao"), ("na_extracao", "valor_hoje")):
            # Perspectiva do RH: positivo = foi cobrado a mais.
            fato(chave, "diferenca_valor", fatos["valor_cobrado"].valor - fatos[base].valor, "reais", memoria)
            relacoes.append(Relacao(chave, chave, (("valor_cobrado", 1), (base, -1))))
        # Só comparamos quantidades da mensalidade na mesma unidade. Ajustes já entram nos totais.
        if len(linhas) == 1:
            q = self.e.quantidades_conciliadas(linhas[0])
            if q:
                unidade = q["unidade"]
                fato("cobradas", "titulares_cobrados" if unidade == "titulares" else "vidas_cobradas", q["cobradas"], unidade)
                fato("no_corte", unidade + "_no_corte", q["no_corte"], unidade, linhas[0].calculos["corte"])
                if q["unitario"] is not None:
                    fato("unitario", "preco_unitario", q["unitario"], "reais")
        return Saida({"historica": True, "competencia": competencia, "ref_nota": ref}, fatos, tuple(relacoes))

    # ---------------------------------------------------------------- pendências (contagem por tipo)
    def pendencias(self, org: str) -> Saida:
        rows = self.e.loja.todos("SELECT tipo, para, COUNT(*) n FROM pendencia WHERE org_id=? AND status='aberta' "
                                 "GROUP BY tipo, para ORDER BY tipo", org)
        fatos = {tipo: self._fato(org, tipo, "pendencias_bloqueantes", sum(r["n"] for r in rows if r["tipo"] == tipo),
                                  "quantidade", "pendencias:fechamento") for tipo in self.e.BLOQUEIAM_FECHAMENTO}
        return Saida({"org_id": org, "por_tipo": [dict(r) for r in rows]}, fatos)


# =====================================================================================================================
# Agente: workflows, conversas e operações
# =====================================================================================================================
class Agente:
    def __init__(self, e: Estado, llm: ClienteLLM | None = None, jev: ClassificadorJev | None = None,
                 executor: Any = None, bilhetes: Any = None):
        self.e = e
        self.executor = executor            # D6: ExecutorAgentCore no modo aws_agentcore; None no modo local
        self.bilhetes = bilhetes            # D6: emite o bilhete que autoriza o Runtime a ler esta org pelo Gateway
        self.r = RegistroOperacional(e.loja.con)
        self.f = Ferramentas(e)
        self.llm = llm
        self.classificador = Classificador(llm=llm, jev=jev)
        e.ouvintes.append(self.ao_evento)

    # ---------------------------------------------------------------- utilidades
    def _ferramenta(self, org: str, nome: str, fn: Callable[[], Saida], entrada: dict,
                    conversa_id: str | None = None, workflow: str | None = None) -> Saida:
        t0 = time.perf_counter()
        try:
            s = fn()
        except Exception as ex:
            self.r.chamada(org, "ferramenta", nome, "codigo", (time.perf_counter() - t0) * 1000, False, self.e.agora(),
                           conversa_id, workflow, entrada=entrada, erro=type(ex).__name__)
            raise
        self.r.chamada(org, "ferramenta", nome, "codigo", (time.perf_counter() - t0) * 1000, True, self.e.agora(),
                       conversa_id, workflow, entrada=entrada,
                       resultado={"fatos": sorted(s.fatos), "refs": sorted({x.fonte for x in s.fatos.values()})})
        return s

    def _redigir(self, org: str, txt_tpl: str, obrig: set[str], fatos: dict[str, Fato], conversa_id: str | None,
                 workflow: str, personalizar: bool = False, relacoes: tuple[Relacao, ...] = (),
                 remoto: tuple[str, str] | None = None) -> tuple[str, dict]:
        """Template sempre; LLM só se pedido e disponível. Verificação nos dois (o template também é conferido).

        D6: `remoto` é o rascunho que veio do AgentCore Runtime (texto com marcadores, método). Ele passa pelo
        mesmo verificador, contra os fatos calculados aqui; reprovado, fica o template local."""
        agora = self.e.agora()
        outras = {o.nome for oid, o in self.e.orgs.items() if oid != org}
        conferir = lambda t: verificar(t, fatos, org, obrigatorios=obrig, relacoes=relacoes,  # noqa: E731
                                       outras_orgs=outras)
        motivo = "sem_cliente" if personalizar else "consulta_deterministica"
        texto, metodo = txt_tpl, "template"
        if remoto is not None and remoto[1].startswith("llm:"):
            t1 = time.perf_counter()
            v = conferir(remoto[0])
            self.r.chamada(org, "verificacao", workflow, "codigo", (time.perf_counter() - t1) * 1000, v.ok, agora,
                           conversa_id, workflow, resultado={"motivos": v.motivos, "fatos_usados": v.usados,
                                                             "origem": "aws_agentcore"})
            motivo = "aceito" if v.ok else "reprovado"
            if v.ok:
                texto, metodo = remoto[0], f"aws_agentcore:{remoto[1]}"
        elif remoto is None and personalizar and self.llm is not None:
            fatos_llm = {k: {"conceito": v.conceito, "como_aparece": montar(f"{{f:{k}}}", fatos)} for k, v in fatos.items() if f"{{f:{k}}}" in txt_tpl}
            pedido = json.dumps({"fatos": fatos_llm, "rascunho": txt_tpl}, ensure_ascii=False)
            t0 = time.perf_counter()
            try:
                resp = self.llm.completar(SISTEMA_REDATOR, pedido, MODELO_PEQUENO, max_tokens=500)
                self.r.chamada(org, "redacao", workflow, f"llm:{resp.modelo}", resp.latencia_ms, True, agora,
                               conversa_id, workflow, resp.modelo, entrada={"fatos": sorted(fatos_llm)},
                               resultado={"real": resp.real, "provedor": resp.provedor}, tokens_entrada=resp.tokens_entrada,
                               tokens_saida=resp.tokens_saida, custo_usd=resp.metricas()["custo_usd"])
                t1 = time.perf_counter()
                v = conferir(resp.texto)
                self.r.chamada(org, "verificacao", workflow, "codigo", (time.perf_counter() - t1) * 1000, v.ok, agora,
                               conversa_id, workflow, resultado={"motivos": v.motivos, "fatos_usados": v.usados})
                motivo = "aceito" if v.ok else "reprovado"
                if v.ok:
                    texto, metodo = resp.texto, f"llm:{resp.modelo}"
            except Exception as ex:                               # LLM fora do ar: segue o template
                motivo = "falha_llm"
                self.r.chamada(org, "redacao", workflow, "llm", (time.perf_counter() - t0) * 1000, False, agora,
                               conversa_id, workflow, getattr(self.llm, "modelo_bedrock", MODELO_PEQUENO),
                               tokens_entrada=None, tokens_saida=None, custo_usd=None, erro=type(ex).__name__)
        if metodo == "template":
            t1 = time.perf_counter()
            v = conferir(texto)
            self.r.chamada(org, "verificacao", workflow, "codigo", (time.perf_counter() - t1) * 1000, v.ok, agora,
                           conversa_id, workflow, resultado={"motivos": v.motivos, "template": True})
            if not v.ok:                                           # template quebrado é bug: não manda texto errado
                raise RuntimeError(f"template reprovado na verificação: {v.motivos}")
        usados = sorted(set(re.findall(r"\{f:([a-z0-9_]+)\}", texto)))
        afirmacoes = [{"id": k, "conceito": fatos[k].conceito, "valor": str(fatos[k].valor), "unidade": fatos[k].unidade,
                       "competencia": fatos[k].competencia, "fonte": fatos[k].fonte} for k in usados]
        return montar(texto, fatos), {"redacao": metodo, "motivo_redacao": motivo, "afirmacoes": afirmacoes}

    def _dizer(self, org: str, cid: str, chave_tpl: str, fatos: dict, workflow: str, dados: dict | None = None) -> None:
        txt, obrig = TEMPLATES_FIXOS[chave_tpl]
        texto, meta = self._redigir(org, txt, obrig & set(fatos) if obrig else set(), fatos, cid, workflow)
        self.r.mensagem(cid, "agente", AGENTE, texto, self.e.agora(), dados={**meta, **(dados or {})})

    # ---------------------------------------------------------------- eventos do domínio
    def ao_evento(self, tipo: str, d: dict) -> None:
        if tipo == "lote_recebido":
            self._trilha_lote_recebido(d)
        elif tipo == "lote_em_quarentena":
            self.w2_lote_suspeito(d["org_id"], d["lote_id"])
        elif tipo == "lote_liberado":
            self._lote_liberado(d)
        elif tipo == "pagamento_conciliado" and d.get("situacao") in ("parcial", "a_maior"):
            self.w9_recebimento_divergente(d)

    def _trilha_lote_recebido(self, d: dict) -> None:
        l = self.e.loja.um("SELECT * FROM lote WHERE id=?", d["lote_id"])
        self.r.trilha(l["org_id"], f"lote:{l['id']}", "arquivo_recebido",
                      f"Arquivo recebido: {l['linhas_total']} linhas, {l['aceitas']} aceitas, {l['rejeitadas']} rejeitadas",
                      l["recebido_por"], self.e.agora(), f"lote:{l['id']}",
                      {"linhas": l["linhas_total"], "aceitas": l["aceitas"], "rejeitadas": l["rejeitadas"]})

    def w2_lote_suspeito(self, org: str, lote_id: str) -> str | None:
        """W2: lote em quarentena → o agente abre a conversa com o RH (sem esperar ninguém perguntar)."""
        agora, cadeia = self.e.agora(), f"lote:{lote_id}"
        wid = self.r.workflow("W2_lote_suspeito", org, f"W2:{lote_id}", "lote_em_quarentena", cadeia, agora)
        if wid is None:
            return None
        s = self._ferramenta(org, "status_lote", lambda: self.f.status_lote(org, lote_id), {"lote": cadeia},
                             workflow="W2")
        txt, obrig = tpl_lote_suspeito(s.dados, s.fatos)
        with self.e.loja.transacao():
            self.r.trilha(org, cadeia, "quarentena", "Lote em quarentena pelo detector na chegada", "sistema", agora,
                          cadeia, {"sinais": s.dados["sinais"], "impacto": s.dados["impacto"]})
            cid = self.r.conversa(org, f"Arquivo {lote_id} em análise", "agente", agora, cadeia, cadeia, "W2",
                                  status="aguardando_cliente")
        texto, meta = self._redigir(org, txt, obrig, s.fatos, cid, "W2", personalizar=True)
        with self.e.loja.transacao():
            self.r.mensagem(cid, "agente", AGENTE, texto, agora, dados={**meta, "ferramentas": ["status_lote"]})
            self.r.atividade(org, "confirmar_lote", f"Confirmar o arquivo {lote_id}",
                             "O arquivo está correto ou foi enviado por engano?", "cliente", agora, cadeia, cadeia, cid,
                             s.dados["janela_abre_em"])
            self.r.trilha(org, cadeia, "agente_contatou_cliente", "O agente abriu a conversa com o RH", AGENTE, agora,
                          f"conversa:{cid}", {"conversa": cid, "redacao": meta["redacao"]})
            self.r.passo(wid, "aguardando_cliente", "aguardando", agora)
        return cid

    def _lote_liberado(self, d: dict) -> None:
        l = self.e.loja.um("SELECT org_id FROM lote WHERE id=?", d["lote_id"])
        cadeia, agora = f"lote:{d['lote_id']}", self.e.agora()
        with self.e.loja.transacao():
            self.r.trilha(l["org_id"], cadeia, "lote_liberado", "A operação liberou o lote: passa a contar na prévia "
                          "confirmada", d["por"], agora, cadeia, {"motivo": d.get("motivo", "")})
            self.r.concluir_atividades(ref=cadeia, tipos=("confirmar_lote", "revisar_liberacao", "responder_cliente"),
                                       por=d["por"], agora=agora)
            for c in self.r.todos("SELECT id FROM conversa WHERE ref=? AND status != 'encerrada'", cadeia):
                self.r.status_conversa(c["id"], "encerrada", agora)
            self.r.con.execute("UPDATE workflow_execucao SET status='concluido', passo='liberado', atualizada_em=? "
                               "WHERE chave=?", (agora.isoformat(), f"W2:{d['lote_id']}"))

    def w9_recebimento_divergente(self, d: dict) -> None:
        agora = self.e.agora()
        if self.r.workflow("W9_recebimento", d["org_id"], f"W9:{d['fatura_id']}:{d['situacao']}", "pagamento_conciliado",
                           f"fatura:{d['fatura_id']}", agora) is None:
            return
        with self.e.loja.transacao():
            self.r.atividade(d["org_id"], "recebimento_divergente", f"Recebimento {d['situacao']} na fatura {d['fatura_id']}",
                             "Conferir com o financeiro do cliente antes de cobrar ou devolver.", "operacao", agora,
                             f"fatura:{d['fatura_id']}", f"fatura:{d['fatura_id']}")

    # ---------------------------------------------------------------- mensagens do RH
    def nova_conversa(self, u: Usuario, texto: str) -> dict:
        agora = self.e.agora()
        with self.e.loja.transacao():
            cid = self.r.conversa(u.org_id, "Pergunta do RH", "cliente", agora)
        return self.receber_mensagem(u, cid, texto)

    def conversa_visivel(self, u: Usuario, cid: str) -> dict:
        c = self.r.um("SELECT * FROM conversa WHERE id=?", cid)
        if c is None or c["org_id"] not in u.atende:
            raise NaoEncontrado(cid)
        return c

    def receber_mensagem(self, u: Usuario, cid: str, texto: str) -> dict:
        conv = self.conversa_visivel(u, cid)
        if u.interno:
            raise PermissionError("a operação responde por /responder")
        if conv["status"] == "encerrada":
            raise ValueError("conversa encerrada: abra uma nova")
        org, agora = conv["org_id"], self.e.agora()
        risco = sinais_de_risco(texto)
        # D6: no modo aws_agentcore o turno vai ao Runtime; dado de saúde nunca sai da FastAPI
        remoto, turno = None, None
        if self.executor is not None:
            turno = "local (dado de saúde não sai da API)" if risco["dado_saude"] else None
            if turno is None:
                remoto = self._turno_remoto(org, cid, conv, texto)
                turno = "aws_agentcore" if remoto is not None else "local (AgentCore indisponível)"
        if remoto is not None:
            c = remoto.classificacao
        else:
            # dado de saúde não vai para LLM nenhum e não fica guardado (LGPD art. 11; minimização)
            clf = Classificador(jev=self.classificador.jev) if risco["dado_saude"] else self.classificador
            c, tentativas = clf.classificar(texto)
            for metodo, lat, res, erro in tentativas:
                rl = res.resposta_llm if res else None
                self.r.chamada(org, "classificacao", "intencao", metodo, lat, res is not None, agora, cid,
                               conv["workflow"], metodo.removeprefix("llm:") if metodo.startswith("llm:") else None,
                               resultado={"intencao": res.intencao, "confianca": res.confianca,
                                          "flags": res.flags} if res else {},
                               tokens_entrada=rl.tokens_entrada if rl else None, tokens_saida=rl.tokens_saida if rl else None,
                               custo_usd=rl.metricas()["custo_usd"] if rl else None if erro else "0", erro=erro)
        guardado = texto if not c.flags.get("dado_saude") else "[mensagem com possível dado de saúde: texto não guardado]"
        with self.e.loja.transacao():
            self.r.mensagem(cid, "cliente", u.usuario_id, guardado, agora, c.intencao, c.confianca, c.flags,
                            {"metodo": c.metodo, **({"turno": turno} if turno else {})},
                            redigida=bool(c.flags.get("dado_saude")))
            if conv["cadeia"]:
                self.r.trilha(org, conv["cadeia"], "cliente_respondeu", f"O RH respondeu ({c.intencao})", u.usuario_id,
                              agora, f"conversa:{cid}", {"intencao": c.intencao, "confianca": c.confianca,
                                                         "metodo": c.metodo, "flags": c.flags})
        self._despachar(u, conv, c, texto, remoto)
        return {"conversa": self.conversa(u, cid), "classificacao": {"intencao": c.intencao, "confianca": c.confianca,
                                                                     "metodo": c.metodo, "flags": c.flags}}

    def _turno_remoto(self, org: str, cid: str, conv: dict, texto: str):
        """Pede o turno ao Runtime. Devolve None (e registra) se ele não responder: o turno segue local."""
        from .executor_agente import AgentCoreIndisponivel
        agora = self.e.agora()
        pedido = {"versao": VERSAO_CONTRATO, "org": org, "conversa": cid, "texto": texto, "agora": agora.isoformat(),
                  "workflow": conv["workflow"], "personalizar": True,
                  "bilhete": self.bilhetes.emitir(org, cid, agora) if self.bilhetes else None}
        if (conv["ref"] or "").startswith("lote:"):
            pedido["lote_conversa"] = conv["ref"].removeprefix("lote:")
        try:
            t = self.executor.turno(pedido, texto)
        except AgentCoreIndisponivel as ex:
            self.r.chamada(org, "classificacao", "turno", "aws_agentcore:runtime", 0, False, agora, cid,
                           conv["workflow"], erro=str(ex)[:200])
            return None
        c = t.classificacao
        self.r.chamada(org, "classificacao", "turno", "aws_agentcore:runtime", t.latencia_ms, True, agora, cid,
                       conv["workflow"], resultado={"intencao": c.intencao, "confianca": c.confianca, "flags": c.flags,
                                                    "metodo_remoto": c.metodo, "latencia_runtime_ms": t.latencia_runtime_ms})
        for f in t.ferramentas:
            self.r.chamada(org, "ferramenta", f["nome"], "aws_agentcore:gateway", float(f.get("latencia_ms", 0)),
                           bool(f["ok"]), agora, cid, "aws_agentcore", entrada=f.get("entrada", {}),
                           erro=None if f["ok"] else str(f.get("erro", "erro"))[:80])
        for u in t.llm:
            self.r.chamada(org, "classificacao" if u["uso"] == "classificacao" else "redacao", u["uso"],
                           f"aws_agentcore:llm:{u.get('modelo', '?')}", float(u.get("latencia_ms", 0)),
                           bool(u.get("ok", True)), agora, cid, "aws_agentcore", u.get("modelo"),
                           tokens_entrada=u.get("tokens_entrada"), tokens_saida=u.get("tokens_saida"),
                           custo_usd=u.get("custo_usd"), erro=u.get("erro"),
                           resultado=(t.rascunho or {}).get("verificacao_no_runtime") if u["uso"] == "redacao" else {})
        return t

    def _despachar(self, u: Usuario, conv: dict, c: Classificacao, texto: str, remoto: Any = None) -> None:
        org, cid, agora = conv["org_id"], conv["id"], self.e.agora()
        if c.flags.get("dado_saude"):
            return self._handoff(conv, "handoff_saude", "Mensagem com possível dado de saúde")
        if c.flags.get("injecao") or c.flags.get("ambigua") or c.intencao in ("pedido_humano", "outro"):
            return self._handoff(conv, "handoff", f"Mensagem para uma pessoa ({c.intencao})")
        lote_em_analise = (conv["workflow"] == "W2" and conv["ref"] and
                           self.e.loja.um("SELECT status FROM lote WHERE id=?", conv["ref"].removeprefix("lote:"))["status"]
                           == "suspeito")
        if lote_em_analise and c.intencao == "informa_envio_errado":
            return self._propor_anulacao(u, conv, c)
        if lote_em_analise and c.intencao == "confirma_lote_correto":
            lid = conv["ref"].removeprefix("lote:")
            s = self.f.status_lote(org, lid)
            with self.e.loja.transacao():
                self.r.concluir_atividades(ref=conv["ref"], tipos=("confirmar_lote",), por=u.usuario_id, agora=agora)
                self.r.atividade(org, "revisar_liberacao", f"Revisar a liberação do lote {lid}",
                                 "O RH confirmou que o arquivo está certo. Liberar a quarentena é decisão da operação.",
                                 "operacao", agora, conv["ref"], conv["cadeia"], cid, s.dados["janela_abre_em"])
                self.r.status_conversa(cid, "aguardando_operacao", agora)
                self._dizer(org, cid, "lote_confirmado_recebido", s.fatos, "W2")
            return
        if c.intencao == "contestacao":
            with self.e.loja.transacao():
                self.r.atividade(org, "avaliar_contestacao", "Avaliar discordância do RH",
                                 "Mensagem classificada como contestação. Abrir a contestação formal é do RH ou da "
                                 "operação; o agente não abre sozinho porque ela bloqueia o fechamento.",
                                 "operacao", agora, conv["ref"], conv["cadeia"], cid)
                self.r.status_conversa(cid, "aguardando_operacao", agora)
                self._dizer(org, cid, "contestacao_recebida", {}, conv["workflow"] or "W8")
            return
        if c.intencao in CONSULTAS:
            return self.w10_explicar(conv, texto, remoto, c.intencao)
        return self._handoff(conv, "handoff", f"Mensagem fora do fluxo ({c.intencao})")

    def _handoff(self, conv: dict, tpl: str, titulo: str) -> None:
        agora = self.e.agora()
        with self.e.loja.transacao():
            self.r.atividade(conv["org_id"], "responder_cliente", titulo, "Ler a conversa e responder ao RH.", "operacao",
                             agora, conv["ref"], conv["cadeia"], conv["id"])
            self.r.status_conversa(conv["id"], "aguardando_operacao", agora)
            self._dizer(conv["org_id"], conv["id"], tpl, {}, conv["workflow"] or "W10")
            if conv["cadeia"]:
                self.r.trilha(conv["org_id"], conv["cadeia"], "encaminhado_para_pessoa", titulo, AGENTE, agora,
                              f"conversa:{conv['id']}")

    def _propor_anulacao(self, u: Usuario, conv: dict, c: Classificacao) -> None:
        org, cid, agora = conv["org_id"], conv["id"], self.e.agora()
        lid = conv["ref"].removeprefix("lote:")
        s = self._ferramenta(org, "status_lote", lambda: self.f.status_lote(org, lid), {"lote": conv["ref"]}, cid, "W2")
        with self.e.loja.transacao():
            pid = self.r.proposta(org, "anular_lote", conv["ref"], "O RH informou que o arquivo foi enviado por engano",
                                  AGENTE, agora, conv["cadeia"], cid,
                                  {"conversa": cid, "intencao": c.intencao, "confianca": c.confianca, "metodo": c.metodo,
                                   "resposta_de": u.usuario_id},
                                  s.dados["impacto"])
            self.r.concluir_atividades(ref=conv["ref"], tipos=("confirmar_lote",), por=u.usuario_id, agora=agora)
            self.r.atividade(org, "pedir_anulacao", f"Pedir a anulação do lote {lid}",
                             f"Proposta {pid}: o RH disse que mandou o arquivo por engano. Conferir a conversa e "
                             "pedir a anulação; outra pessoa, com papel de aprovador, aprova.",
                             "operacao", agora, conv["ref"], conv["cadeia"], cid, s.dados["janela_abre_em"])
            self.r.status_conversa(cid, "aguardando_operacao", agora)
            self.r.trilha(org, conv["cadeia"], "operacao_preparada", f"O agente preparou a proposta {pid} (anular lote)",
                          AGENTE, agora, f"proposta:{pid}", {"proposta": pid, "impacto": s.dados["impacto"]})
            self._dizer(org, cid, "envio_errado_recebido", s.fatos, "W2", {"proposta": pid})

    def w10_explicar(self, conv, texto, remoto=None, intencao="duvida_cobranca") -> None:
        org, cid = conv["org_id"], conv["id"]

        def chamar(nome, args):
            fn = getattr(self.f, nome)  # nome vem do conjunto fechado em consultar
            s = self._ferramenta(org, nome, lambda: fn(org, **args), args, cid, "W10")
            return saida_json(s.dados, s.fatos, s.relacoes)

        lid = conv["ref"].removeprefix("lote:") if (conv["ref"] or "").startswith("lote:") else None
        nome, args, dados, fatos, relacoes, txt, obrig = consultar(intencao, texto, self.e.agora(), chamar, lid)
        r = remoto.rascunho if remoto else None
        valido = r and r["chave"] == "explicacao" and r["entrada"] == args and "vidas_cobradas" in dados
        texto_final, meta = self._redigir(org, txt, obrig, fatos, cid, "W10",
                                          personalizar=remoto is None and "vidas_cobradas" in dados, relacoes=relacoes,
                                          remoto=(r["texto"], r["metodo"]) if valido else None)
        if remoto and r and (valido or "vidas_cobradas" not in dados):
            if r.get("motivo") != "aceito" or meta["redacao"] != "template":
                meta["motivo_redacao"] = r.get("motivo", meta["motivo_redacao"])
        acoes = []
        if dados.get("comunicadas_depois_da_contagem", {}).get("saidas_antes_do_corte"):
            acoes.append({"tipo": "abrir_contestacao", "ref": dados["ref_nota"],
                          "descricao": "Abrir contestação da diferença para a operação avaliar"})
        with self.e.loja.transacao():
            self.r.mensagem(cid, "agente", AGENTE, texto_final, self.e.agora(),
                            dados={**meta, "ferramentas": [nome], "refs": sorted({f.fonte for f in fatos.values()}),
                                   "acoes_sugeridas": acoes})
            if conv["workflow"] != "W2":
                self.r.status_conversa(cid, "aberta", self.e.agora())

    # ---------------------------------------------------------------- operação responde
    def responder(self, u: Usuario, cid: str, texto: str, encerrar: bool = False) -> dict:
        conv = self.conversa_visivel(u, cid)
        if "operacao" not in u.papeis:
            raise PermissionError("só a operação responde pelo lado da Medipreço")
        agora = self.e.agora()
        with self.e.loja.transacao():
            self.r.mensagem(cid, "operacao", u.usuario_id, texto, agora)
            self.r.concluir_atividades(ref=conv["ref"], tipos=("responder_cliente", "avaliar_contestacao"),
                                       por=u.usuario_id, agora=agora) if conv["ref"] else None
            self.r.con.execute("UPDATE atividade SET status='concluida', concluida_em=?, concluida_por=? WHERE "
                               "conversa_id=? AND status='aberta' AND tipo IN ('responder_cliente','avaliar_contestacao')",
                               (agora.isoformat(), u.usuario_id, cid))
            self.r.status_conversa(cid, "encerrada" if encerrar else "aberta", agora)
        return self.conversa(u, cid)

    # ---------------------------------------------------------------- propostas: duas pessoas
    def _proposta(self, u: Usuario, pid: str) -> dict:
        p = self.r.um("SELECT * FROM proposta_operacao WHERE id=?", pid)
        if p is None or p["org_id"] not in u.atende:
            raise NaoEncontrado(pid)
        return p

    def solicitar(self, u: Usuario, pid: str) -> dict:
        if "operacao" not in u.papeis:
            raise PermissionError("só a operação pede a execução de uma operação")
        p = self._proposta(u, pid)
        if p["status"] != "proposta":
            raise ValueError(f"proposta {p['status']}")
        agora = self.e.agora()
        with self.e.loja.transacao():
            self.r.con.execute("UPDATE proposta_operacao SET status='solicitada', solicitada_por=?, solicitada_em=? "
                               "WHERE id=? AND status='proposta'", (u.usuario_id, agora.isoformat(), pid))
            self.r.con.execute("UPDATE atividade SET status='concluida', concluida_em=?, concluida_por=? WHERE ref=? AND "
                               "tipo='pedir_anulacao' AND status='aberta'", (agora.isoformat(), u.usuario_id, p["ref"]))
            self.r.atividade(p["org_id"], "aprovar_operacao", f"Aprovar a proposta {pid}",
                             f"{u.usuario_id} pediu a anulação de {p['ref']}. Quem pediu não pode aprovar.",
                             "aprovador", agora, p["ref"], p["cadeia"], p["conversa_id"])
            self.r.trilha(p["org_id"], p["cadeia"] or p["ref"], "operacao_solicitada", f"Anulação pedida ({pid})",
                          u.usuario_id, agora, f"proposta:{pid}")
        return self.proposta(u, pid)

    def decidir(self, u: Usuario, pid: str, aprovar: bool, motivo: str) -> dict:
        if "aprovador" not in u.papeis:
            raise PermissionError("só quem tem papel de aprovador decide uma operação")
        p = self._proposta(u, pid)
        if p["status"] != "solicitada":
            raise ValueError("a proposta precisa ser pedida pela operação antes de ser decidida")
        if p["solicitada_por"] == u.usuario_id:
            raise PermissionError("quem pediu a operação não pode aprová-la")
        org, agora, cadeia = p["org_id"], self.e.agora(), p["cadeia"] or p["ref"]
        lid = p["ref"].removeprefix("lote:")
        if not aprovar:
            s = self.f.status_lote(org, lid)
            with self.e.loja.transacao():
                self.r.con.execute("UPDATE proposta_operacao SET status='rejeitada', decidida_por=?, decidida_em=?, "
                                   "decisao_motivo=? WHERE id=?", (u.usuario_id, agora.isoformat(), motivo, pid))
                self.r.con.execute("UPDATE atividade SET status='concluida', concluida_em=?, concluida_por=? WHERE "
                                   "ref=? AND tipo='aprovar_operacao' AND status='aberta'",
                                   (agora.isoformat(), u.usuario_id, p["ref"]))
                self.r.atividade(org, "responder_cliente", f"Combinar com o RH o lote {lid}",
                                 f"A proposta {pid} foi rejeitada: {motivo}", "operacao", agora, p["ref"], p["cadeia"],
                                 p["conversa_id"])
                self.r.trilha(org, cadeia, "operacao_rejeitada", f"Anulação rejeitada ({pid})", u.usuario_id, agora,
                              f"proposta:{pid}", {"motivo": motivo})
                if p["conversa_id"]:
                    self._dizer(org, p["conversa_id"], "proposta_rejeitada", s.fatos, "W2")
            return self.proposta(u, pid)
        return self._executar_anulacao(u, p, motivo)

    def _executar_anulacao(self, u: Usuario, p: dict, motivo: str) -> dict:
        org, agora, cadeia, pid = p["org_id"], self.e.agora(), p["cadeia"] or p["ref"], p["id"]
        lid = p["ref"].removeprefix("lote:")
        antes = self.f.previa(org)
        with self.e.loja.transacao() as con:
            st = con.execute("SELECT status FROM lote WHERE id=?", (lid,)).fetchone()[0]
            if st == "anulado":
                raise ValueError("lote já anulado")
            con.execute("UPDATE lote SET status='anulado' WHERE id=?", (lid,))
            con.execute("UPDATE pendencia SET status='resolvida', resolvida_em=?, resolvida_por=? WHERE ref=? AND "
                        "tipo='lote_suspeito' AND status='aberta'", (agora.isoformat(), u.usuario_id, p["ref"]))
            con.execute("UPDATE proposta_operacao SET status='executada', decidida_por=?, decidida_em=?, decisao_motivo=? "
                        "WHERE id=?", (u.usuario_id, agora.isoformat(), motivo, pid))
        self.e.loja.versao += 1                                       # invalida a base: a prévia é recalculada
        depois = self.f.previa(org)
        mudanca = [{"contrato_id": a["contrato_id"], "competencia": a["competencia"],
                    "confirmado_antes": a["total_confirmado"], "confirmado_depois": d["total_confirmado"],
                    "projecao_antes": (a.get("projecao") or {}).get("total"),
                    "projecao_depois": (d.get("projecao") or {}).get("total")}
                   for a, d in zip(antes.dados["contratos"], depois.dados["contratos"])]
        s = self.f.status_lote(org, lid)
        with self.e.loja.transacao():
            self.r.con.execute("UPDATE atividade SET status='concluida', concluida_em=?, concluida_por=? WHERE ref=? "
                               "AND status='aberta'", (agora.isoformat(), u.usuario_id, p["ref"]))
            self.r.trilha(org, cadeia, "operacao_aprovada", f"Anulação aprovada ({pid}) por quem não pediu",
                          u.usuario_id, agora, f"proposta:{pid}", {"solicitada_por": p["solicitada_por"]})
            self.r.trilha(org, cadeia, "lote_anulado", "Lote anulado: sai da projeção e de qualquer cálculo",
                          u.usuario_id, agora, p["ref"])
            self.r.trilha(org, cadeia, "previa_recalculada", "Prévia recalculada depois da anulação", "sistema", agora,
                          None, {"contratos": mudanca})
            self.r.con.execute("UPDATE workflow_execucao SET status='concluido', passo='anulado', atualizada_em=? "
                               "WHERE chave=?", (agora.isoformat(), f"W2:{lid}"))
            if p["conversa_id"]:
                self._dizer(org, p["conversa_id"], "lote_anulado", s.fatos, "W2", {"proposta": pid})
                self.r.status_conversa(p["conversa_id"], "encerrada", agora)
        self.e.avisar("lote_anulado", {"lote_id": lid, "org_id": org, "proposta": pid})
        return {**self.proposta(u, pid), "previa": mudanca}

    # ---------------------------------------------------------------- relógio
    def tick(self) -> dict:
        """W2 (lembrete e escalonamento) e W4 (prévia antes do fechamento). Idempotente por chave."""
        agora = self.e.agora()
        feito = {"lembretes": [], "escalonados": [], "previas": []}
        for conv in self.r.todos("SELECT * FROM conversa WHERE workflow='W2' AND status='aguardando_cliente'"):
            lid = conv["ref"].removeprefix("lote:")
            l = self.e.loja.um("SELECT status FROM lote WHERE id=?", lid)
            if l["status"] != "suspeito":
                continue
            s = self.f.status_lote(conv["org_id"], lid)
            abre = datetime.fromisoformat(s.dados["janela_abre_em"])
            parado = agora - datetime.fromisoformat(conv["atualizada_em"])
            if abre - agora <= ESCALAR_ANTES_DA_JANELA:
                if self.r.workflow("W2_escalar", conv["org_id"], f"W2E:{lid}", "relogio", conv["ref"], agora) is None:
                    continue
                with self.e.loja.transacao():
                    self.r.atividade(conv["org_id"], "responder_cliente", f"Lote {lid} sem resposta perto do fechamento",
                                     "O RH não respondeu e a janela de fechamento está chegando; o lote bloqueia o "
                                     "fechamento enquanto estiver em quarentena.", "operacao", agora, conv["ref"],
                                     conv["cadeia"], conv["id"], s.dados["janela_abre_em"])
                    self.r.status_conversa(conv["id"], "aguardando_operacao", agora)
                    self.r.trilha(conv["org_id"], conv["cadeia"], "escalado", "Sem resposta do RH perto da janela: "
                                  "encaminhado para a operação", AGENTE, agora, f"conversa:{conv['id']}")
                feito["escalonados"].append(conv["id"])
            elif conv["lembretes"] == 0 and parado >= SLA_RESPOSTA:
                # a chave única garante um lembrete só, mesmo com dois ticks ao mesmo tempo
                if self.r.workflow("W2_lembrete", conv["org_id"], f"W2L:{lid}", "relogio", conv["ref"], agora) is None:
                    continue
                with self.e.loja.transacao():
                    self._dizer(conv["org_id"], conv["id"], "lembrete_lote", s.fatos, "W2")
                    self.r.status_conversa(conv["id"], "aguardando_cliente", agora, lembrete=True)
                    self.r.trilha(conv["org_id"], conv["cadeia"], "lembrete", "Lembrete enviado ao RH", AGENTE, agora,
                                  f"conversa:{conv['id']}")
                feito["lembretes"].append(conv["id"])
        for org in sorted(self.e.orgs):
            for c in self.e.contratos_da_org(org):
                comp = prazo(c, agora)["competencia"]
                abre = janela(c, comp).abre_em
                if not (timedelta(0) <= abre - agora <= AVISO_PRE_FECHAMENTO):
                    continue
                if self.r.workflow("W4_pre_fechamento", org, f"W4:{c.contrato_id}:{comp}", "relogio",
                                   f"contrato:{c.contrato_id}", agora) is None:
                    continue
                feito["previas"].append(self.w4_pre_fechamento(org, c.contrato_id))
        return feito

    def w4_pre_fechamento(self, org: str, contrato_id: str) -> str:
        """Tese 2: antecipar. Dias antes da janela, o agente manda ao RH o valor confirmado e, se houver algo que
        bloqueia ou que pode mudar o valor, avisa as duas pontas antes de virar divergência na nota."""
        agora = self.e.agora()
        s = self._ferramenta(org, "previa", lambda: self.f.previa(org), {"contrato": contrato_id}, workflow="W4")
        i = next(i for i, d in enumerate(s.dados["contratos"]) if d["contrato_id"] == contrato_id)
        d = s.dados["contratos"][i]
        sfx = f"_{i}" if i else ""
        fatos = {k.removesuffix(sfx) if sfx else k: v for k, v in s.fatos.items() if (k.endswith(sfx) if sfx else "_" not in k)}
        txt, obrig = TEMPLATES_FIXOS["previa_pre_fechamento"]
        extra = []
        if d["bloqueios"]:
            extra.append("Há {f:bloqueios} pendência(s) que impedem o fechamento; a operação já foi avisada.")
        if "proj" in fatos:
            extra.append("Há arquivo em análise: se ele estiver certo, o valor vai para {f:proj}.")
        if d["hipoteses"]:
            extra.append("Algumas regras do contrato ainda estão em confirmação com a Medipreço e podem mudar o valor.")
        texto_tpl = " ".join([txt, *extra])
        with self.e.loja.transacao():
            cid = self.r.conversa(org, f"Prévia de {d['competencia']} antes do fechamento", "agente", agora,
                                  f"contrato:{contrato_id}", None, "W4", status="aberta")
        texto, meta = self._redigir(org, texto_tpl, obrig, fatos, cid, "W4")
        with self.e.loja.transacao():
            self.r.mensagem(cid, "agente", AGENTE, texto, agora, dados={**meta, "ferramentas": ["previa"]})
            if d["bloqueios"]:
                self.r.atividade(org, "destravar_fechamento", f"Fechamento de {contrato_id} {d['competencia']} bloqueado",
                                 f"{d['bloqueios']} pendência(s) bloqueante(s) a menos de três dias da janela.",
                                 "operacao", agora, f"contrato:{contrato_id}", None, cid, d["janela_abre_em"])
        return cid

    # ---------------------------------------------------------------- leitura para a API
    def conversa(self, u: Usuario, cid: str) -> dict:
        c = self.conversa_visivel(u, cid)
        msgs = self.r.mensagens(cid)
        if not u.interno:                                  # o RH não vê confiança, método nem afirmações internas
            msgs = [{k: m[k] for k in ("id", "autor_tipo", "texto", "criada_em")} |
                    {"acoes_sugeridas": m["dados"].get("acoes_sugeridas", [])} for m in msgs]
        return {**c, "mensagens": msgs}

    def conversas(self, u: Usuario, org: str | None = None) -> list[dict]:
        orgs = {org} if org else set(u.atende)
        return [c for c in self.r.todos("SELECT * FROM conversa ORDER BY atualizada_em DESC, id DESC")
                if c["org_id"] in orgs & set(u.atende)]

    def atividades(self, u: Usuario, status: str = "aberta") -> list[dict]:
        para = {"operacao", "aprovador"} & set(u.papeis) if u.interno else {"cliente"}
        return [a for a in self.r.todos("SELECT * FROM atividade WHERE status=? ORDER BY criada_em, id", status)
                if a["org_id"] in u.atende and a["para"] in para]

    def proposta(self, u: Usuario, pid: str) -> dict:
        p = self._proposta(u, pid)
        p["evidencia"], p["impacto"] = json.loads(p["evidencia"]), json.loads(p["impacto"])
        return p

    def trilha(self, u: Usuario, cadeia: str) -> list[dict]:
        out = self.r.trilha_de(cadeia)
        if out and out[0]["org_id"] not in u.atende:
            raise NaoEncontrado(cadeia)
        if not u.interno:
            for t in out:
                t.pop("autor")
        return out
