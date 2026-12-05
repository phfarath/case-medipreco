"""Estado do servidor do D3: base efetiva (kit + eventos aceitos), Billing Core, rastreador com escopo,
ingestão de lotes, pendências, prévia da fatura e prazos.

Relógio de negócio: por padrão a data da extração do kit (13/11/2026), porque é o "hoje" dos dados
(MEDIPRECO_RELOGIO muda). O relógio de verdade só vale para a validade dos tokens e para os carimbos de quem fez o quê.
"""
from __future__ import annotations

import calendar
import hashlib
import json
import os
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Callable

from billing.acesso import Indice, org_id_do_contrato
from billing.ajustes import ServicoAjustes
from billing.base import BaseVidas, Evento, Pessoa, carregar_base, carregar_notas
from billing.base.detector import pontuar_lotes
from billing.base.repositorio import EXTRACAO
from billing.conciliacao.decomposicao import Conciliacao, conciliar, registrar_no_rastreador
from billing.core import carregar_contratos
from billing.core.contratos import ContratoVersao, carregar_clausulas
from billing.core.motor import Calculo, calcular
from billing.fechamento import Repositorio, ServicoFechamento
from billing.rastreio import Rastreador, Visao

from .auth import Usuario, cadastro_demo
from .ingestao import LinhaValidada, ler_csv, redigir, validar
from .loja import Loja

ORIGEM_UPLOAD = "portal_rh"            # FATO: origem que já existe na base do kit para o portal do RH
Z = Decimal("0.00")


def relogio_padrao() -> datetime:
    v = os.environ.get("MEDIPRECO_RELOGIO")
    return datetime.fromisoformat(v) if v else EXTRACAO


def _mes(comp: str, delta: int = 0) -> str:
    a, m = map(int, comp.split("-"))
    m += delta
    a, m = a + (m - 1) // 12, (m - 1) % 12 + 1
    return f"{a:04d}-{m:02d}"


def prazo(c: ContratoVersao, agora: datetime) -> dict:
    """Competência em aberto e até quando um movimento entra nela sem virar retroativo."""
    hoje = agora.date()
    comp_hoje = f"{hoje:%Y-%m}"
    if c.tipo_regra in ("foto_dia", "prepago_titulares"):
        dia = int(c.p("dia_apuracao"))
        corte = hoje.replace(day=dia)
        if hoje > corte:
            prox = date.fromisoformat(f"{_mes(comp_hoje, 1)}-01")
            corte = prox.replace(day=dia)
        comp = f"{corte:%Y-%m}" if c.tipo_regra == "foto_dia" else _mes(f"{corte:%Y-%m}", 1)
        prm = c.params["dia_apuracao"]
        desc = (f"a contagem da competência {comp} é a foto do dia {dia}"
                + (" do mês anterior (pré-pago)" if c.tipo_regra == "prepago_titulares" else ""))
        status, fonte = prm.status, prm.fonte
        if c.params.get("corte") and c.params["corte"].status == "hipotese":
            status = "hipotese"
            desc += f"; dia {dia} em fim de semana ainda é hipótese ({c.params['corte'].fonte})"
    else:
        ult = calendar.monthrange(hoje.year, hoje.month)[1]
        corte, comp = hoje.replace(day=ult), comp_hoje
        desc = (f"a competência {comp} conta o mês inteiro; movimento informado até a emissão "
                f"({c.emissao.valor}) entra na nota, depois disso vira retroativo")
        status, fonte = "hipotese", f"{c.emissao.fonte}; prazo inferido das notas do kit (D2)"
    return {"competencia": comp, "corte": corte.isoformat(), "dias_restantes": (corte - hoje).days,
            "descricao": desc, "status": status, "fonte": fonte}


class Estado:
    def __init__(self, pasta: str | Path | None = None, base: BaseVidas | None = None,
                 contratos: dict[str, ContratoVersao] | None = None, notas: list[dict] | None = None,
                 conciliacao: Conciliacao | None = None, relogio: Callable[[], datetime] = relogio_padrao,
                 relogio_real: Callable[[], datetime] = datetime.now):
        pasta = Path(pasta) if pasta else None
        if pasta:
            pasta.mkdir(parents=True, exist_ok=True)
        self.loja = Loja(pasta / "workspace.sqlite" if pasta else ":memory:")
        self.repo = Repositorio(pasta / "fechamentos.sqlite" if pasta else ":memory:")
        self.base_kit = base or carregar_base()
        self.contratos = contratos or carregar_contratos()
        self.notas = list(notas if notas is not None else carregar_notas())
        self.clausulas = carregar_clausulas()
        self.por_contrato = {c.contrato_id: c for c in self.contratos.values()}   # self.contratos é por cliente
        self.indice = Indice(list(self.contratos.values()))
        self.orgs = self.indice.orgs
        self.usuarios: dict[str, Usuario] = cadastro_demo(self.orgs)
        self.agora = relogio
        self.agora_real = relogio_real
        self.fech = ServicoFechamento(self.repo, list(self.contratos.values()), relogio=relogio_real)
        self.aj = ServicoAjustes(self.repo, self.contratos, self.fech, notas=self.notas, relogio=relogio_real)
        self._conc = conciliacao
        self._calcs: dict[str, Calculo] = {}
        self._base: tuple[int, BaseVidas] | None = None
        self._rast: tuple[int, Rastreador] | None = None
        self._opacas: dict = {}
        self.planos = {oid: set() for oid in self.orgs}
        for e in self.base_kit.eventos:
            oid = self.indice.por_cnpj.get(e.cnpj)
            if oid:
                self.planos[oid].add(e.plano)
        self._prox_evento = max(e.evento_id for e in self.base_kit.eventos) + 1_000_000

    # ---------------- leitura básica ----------------
    def contratos_da_org(self, org_id: str) -> list[ContratoVersao]:
        return [c for c in self.contratos.values() if org_id_do_contrato(c.contrato_id) == org_id]

    def org_do_cliente(self, cliente: str) -> str:
        return self.indice.por_cliente[cliente]

    @property
    def conciliacao(self) -> Conciliacao:
        if self._conc is None:
            self._conc = conciliar(self.notas, self.contratos, self.base_kit, registrar=self._guardar_calc)
        return self._conc

    def _guardar_calc(self, c: Calculo) -> str:
        self._calcs[c.identidade] = c
        return c.ref

    def base(self) -> BaseVidas:
        """Base efetiva: kit + eventos aceitos pelo portal. Recalculada só quando a loja muda."""
        if self._base and self._base[0] == self.loja.versao:
            return self._base[1]
        evs, pessoas = [], dict(self.base_kit.pessoas)
        for r in self.loja.todos("SELECT * FROM evento_aceito ORDER BY evento_id"):
            evs.append(Evento(r["evento_id"], r["pessoa_id"], r["cnpj"], r["tipo_evento"], r["plano"],
                              datetime.fromisoformat(r["processado_em"]), date.fromisoformat(r["informado_em"]),
                              r["origem"], r["lote_id"]))
            pessoas.setdefault(r["pessoa_id"], Pessoa(r["pessoa_id"], r["tipo_pessoa"], r["titular_id"] or None))
        b = BaseVidas([*self.base_kit.eventos, *evs], pessoas, self.base_kit.cliente_do_cnpj,
                      self.base_kit.anulacoes, self.base_kit.reversoes)
        self._base = (self.loja.versao, b)
        return b

    def rastreador(self) -> Rastreador:
        if not (self._rast and self._rast[0] == self.loja.versao):
            r = Rastreador(list(self.contratos.values()), self.base(), self.notas, self.clausulas)
            r._opacas = self._opacas                       # opacas sobrevivem à troca da base
            registrar_no_rastreador(r, self.conciliacao, self.base_kit, self.contratos)
            self._rast = (self.loja.versao, r)
        r = self._rast[1]
        for c in self._calcs.values():
            r.registrar(c)
        self.aj.registrar_no_rastreador(r)
        for f in self.repo.todos("SELECT id FROM fechamento"):
            fe = self.fech.obter(f["id"])
            d = fe.model_dump(mode="json", exclude={"proposto_por", "aprovado_por"})
            r.registrar_objeto(fe.ref, {**d, "ref": fe.ref, "tipo": "fechamento"}, org_id=org_id_do_contrato(fe.contrato_id))
        return r

    def visao(self, u: Usuario, sessao: str = "") -> Visao:
        return self.rastreador().visao(u.escopo(sessao))

    def calcular(self, c: ContratoVersao, competencia: str, K: datetime, hipoteses=None, detalhar=True) -> Calculo:
        calc = calcular(c, competencia, K, self.base(), hipoteses, detalhar=detalhar)
        if detalhar:
            self._guardar_calc(calc)
        return calc

    def pessoas_da_org(self, org_id: str) -> dict[str, Pessoa]:
        """Só as pessoas que já tiveram evento nos CNPJs da organização. Validar contra a base inteira deixaria
        o RH de um cliente descobrir, pela mensagem de erro, se um pseudônimo existe em outro cliente."""
        cnpjs = set(self.orgs[org_id].cnpjs)
        b = self.base()
        ids = {e.pessoa_id for e in b.eventos if e.cnpj in cnpjs}
        return {p: b.pessoas[p] for p in ids if p in b.pessoas}

    # ---------------- ingestão (W1) ----------------
    def receber_lote(self, u: Usuario, nome: str, conteudo: bytes) -> dict:
        org = self.orgs[u.org_id]
        h = hashlib.sha256(conteudo).hexdigest()
        ex = self.loja.um("SELECT id FROM lote WHERE org_id=? AND arquivo_hash=?", org.org_id, h)
        if ex is not None:                          # mesmo arquivo de novo: devolve o mesmo resumo
            return {**self.resumo_lote(ex["id"]), "repetido": True}
        linhas, ignoradas = ler_csv(conteudo)
        agora = self.agora()
        b = self.base()
        ativos = b.foto(agora, org.cnpjs, aplicar_anulacoes=True)
        val = validar(linhas, set(org.cnpjs), self.planos[org.org_id], ativos, self.pessoas_da_org(org.org_id))
        with self.loja.transacao() as con:
            lid = f"LT-{org.org_id.removeprefix('ORG-')}-{con.execute('SELECT COUNT(*) FROM lote').fetchone()[0] + 1:04d}"
            con.execute("INSERT INTO lote (id, org_id, origem, arquivo_nome, arquivo_hash, recebido_em, recebido_por,"
                        " status, linhas_total) VALUES (?,?,?,?,?,?,?,?,?)",
                        (lid, org.org_id, ORIGEM_UPLOAD, nome[:200], h, agora.isoformat(), u.usuario_id, "validando",
                         len(val)))
            for lv in val:
                self._gravar_linha(con, lid, lv, agora, u)
            ok = sum(1 for x in val if x.ok)
            status = "aceito" if ok == len(val) and val else ("rejeitado" if ok == 0 else "parcialmente_aceito")
            con.execute("UPDATE lote SET status=?, aceitas=?, rejeitadas=? WHERE id=?", (status, ok, len(val) - ok, lid))
        if ok:
            self.loja.versao += 1
            self._pontuar(lid)
        out = self.resumo_lote(lid)
        out["colunas_ignoradas"] = ignoradas
        return out

    def _gravar_linha(self, con, lid: str, lv: LinhaValidada, agora: datetime, u: Usuario, status_ok="aceita") -> None:
        eid = None
        if lv.ok:
            eid = self._novo_evento(con, lid, lv.numero, lv.dados, agora)
        else:
            pid = f"PEN-{con.execute('SELECT COUNT(*) FROM pendencia').fetchone()[0] + 1:05d}"
            con.execute("INSERT INTO pendencia VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, self.orgs[u.org_id].org_id, "cliente", "linha_rejeitada", f"lote:{lid}",
                         f"Linha {lv.numero} do lote {lid} rejeitada", lv.motivo,
                         json.dumps({"lote_id": lid, "numero": lv.numero, "campo": lv.campo}), "aberta",
                         agora.isoformat(), None, None))
        con.execute("INSERT INTO lote_linha VALUES (?,?,?,?,?,?,?)",
                    (lid, lv.numero, json.dumps(redigir(lv.dados), ensure_ascii=False),
                     status_ok if lv.ok else "rejeitada", lv.motivo, lv.campo, eid))

    def _novo_evento(self, con, lid, numero, d, agora) -> int:
        n = con.execute("SELECT COALESCE(MAX(evento_id), 0) FROM evento_aceito").fetchone()[0]
        eid = max(n + 1, self._prox_evento)
        con.execute("INSERT INTO evento_aceito VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (eid, lid, numero, d["pessoa_id"], d["tipo_pessoa"], d["titular_id"] or None, d["cnpj"],
                     d["tipo_evento"], d["plano"], agora.isoformat(), d["data_informada"], ORIGEM_UPLOAD))
        return eid

    def _pontuar(self, lid: str) -> None:
        """Detector do D1 sobre a base efetiva: só sinaliza (DA-2). Lote suspeito vira pendência da operação."""
        sinal = next((s for s in pontuar_lotes(self.base()) if s.lote_id == lid), None)
        if sinal is None:
            return
        with self.loja.transacao() as con:
            con.execute("UPDATE lote SET placar_suspeita=?, motivos_suspeita=? WHERE id=?",
                        (sinal.pontuacao, json.dumps(sinal.motivos, ensure_ascii=False), lid))
            if sinal.suspeito:
                org = con.execute("SELECT org_id FROM lote WHERE id=?", (lid,)).fetchone()[0]
                con.execute("UPDATE lote SET status='suspeito' WHERE id=?", (lid,))
                pid = f"PEN-{con.execute('SELECT COUNT(*) FROM pendencia').fetchone()[0] + 1:05d}"
                con.execute("INSERT INTO pendencia VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (pid, org, "operacao", "lote_suspeito", f"lote:{lid}", f"Lote {lid} parece suspeito",
                             "; ".join(sinal.motivos), "{}", "aberta", self.agora().isoformat(), None, None))

    def resumo_lote(self, lid: str) -> dict:
        l = dict(self.loja.um("SELECT * FROM lote WHERE id=?", lid))
        rej = [dict(r) for r in self.loja.todos(
            "SELECT numero, payload_redigido, motivo_rejeicao, campo FROM lote_linha WHERE lote_id=? AND status='rejeitada' "
            "ORDER BY numero", lid)]
        for r in rej:
            r["linha"] = json.loads(r.pop("payload_redigido"))
            pend = self.loja.um("SELECT id, status FROM pendencia WHERE tipo='linha_rejeitada' AND ref=? AND "
                                "json_extract(campos, '$.numero')=?", f"lote:{lid}", r["numero"])
            r["pendencia"] = dict(pend) if pend else None
        l["motivos_suspeita"] = json.loads(l["motivos_suspeita"])
        for r in rej:
            r["motivo"] = r.pop("motivo_rejeicao")
        l["mensagem"] = (f"Recebi {l['linhas_total']} linhas, {l['aceitas']} aceitas, {l['rejeitadas']} rejeitadas")
        l["rejeicoes"] = rej
        l.pop("arquivo_hash", None)
        return l

    def corrigir(self, u: Usuario, pendencia_id: str, dados: dict[str, str]) -> dict:
        p = self.loja.um("SELECT * FROM pendencia WHERE id=?", pendencia_id)
        if p is None or p["org_id"] != u.org_id or p["tipo"] != "linha_rejeitada":
            raise LookupError(pendencia_id)
        if p["status"] != "aberta":
            raise ValueError("pendência já resolvida")
        campos = json.loads(p["campos"])
        org = self.orgs[u.org_id]
        b = self.base()
        agora = self.agora()
        d = {k: (dados.get(k) or "").strip() for k in ("pessoa_id", "tipo_pessoa", "titular_id", "cnpj",
                                                       "tipo_evento", "plano", "data_informada")}
        [lv] = validar([d], set(org.cnpjs), self.planos[org.org_id], b.foto(agora, org.cnpjs, aplicar_anulacoes=True),
                       self.pessoas_da_org(org.org_id))
        if not lv.ok:
            return {"ok": False, "motivo": lv.motivo, "campo": lv.campo}
        with self.loja.transacao() as con:
            atual = con.execute("SELECT status FROM pendencia WHERE id=?", (pendencia_id,)).fetchone()[0]
            if atual != "aberta":
                raise ValueError("pendência já resolvida")
            eid = self._novo_evento(con, campos["lote_id"], campos["numero"], d, agora)
            con.execute("UPDATE lote_linha SET status='corrigida', payload_redigido=?, evento_id=? WHERE lote_id=? "
                        "AND numero=?", (json.dumps(redigir(d), ensure_ascii=False), eid, campos["lote_id"],
                                         campos["numero"]))
            con.execute("UPDATE lote SET corrigidas = corrigidas + 1 WHERE id=?", (campos["lote_id"],))
            con.execute("UPDATE pendencia SET status='resolvida', resolvida_em=?, resolvida_por=? WHERE id=?",
                        (agora.isoformat(), u.usuario_id, pendencia_id))
        self.loja.versao += 1
        return {"ok": True, "evento": f"evento:{eid}", "lote": self.resumo_lote(campos["lote_id"])}

    def pendencias(self, u: Usuario, status: str = "aberta") -> list[dict]:
        para = ("operacao",) if u.interno else ("cliente",)
        orgs = sorted(u.atende)
        q = (f"SELECT * FROM pendencia WHERE status=? AND para IN ({','.join('?' * len(para))}) "
             f"AND org_id IN ({','.join('?' * len(orgs))}) ORDER BY criada_em, id")
        out = []
        for r in self.loja.todos(q, status, *para, *orgs):
            d = dict(r)
            d["campos"] = json.loads(d["campos"])
            out.append(d)
        return out

    # ---------------- prévia da fatura ----------------
    def previa(self, u: Usuario, org_id: str, competencia: str | None = None) -> list[dict]:
        agora = self.agora()
        out = []
        pend = [p for p in self.pendencias(u) if p["org_id"] == org_id] if not u.interno else \
            [p for p in self.loja.todos("SELECT * FROM pendencia WHERE status='aberta' AND org_id=?", org_id)]
        suspeitos = [dict(r) for r in self.loja.todos(
            "SELECT id, placar_suspeita, motivos_suspeita FROM lote WHERE org_id=? AND status='suspeito'", org_id)]
        for c in self.contratos_da_org(org_id):
            pz = prazo(c, agora)
            comp = competencia or pz["competencia"]
            calc = self.calcular(c, comp, agora)
            hip = []
            for nome, prm in sorted(c.params.items()):
                if prm.status != "hipotese":
                    continue
                for alt in prm.alternativas or []:
                    if alt == prm.valor:
                        continue
                    t = self.calcular(c, comp, agora, {nome: alt}, detalhar=False).total
                    hip.append({"parametro": nome, "valor_usado": prm.valor, "alternativa": alt, "fonte": prm.fonte,
                                "total_com_alternativa": str(t), "impacto": str(t - calc.total),
                                "ref": f"parametro:{c.contrato_id}@v{c.versao}/{nome}"})
            fechado = self.repo.um("SELECT id, total FROM fechamento WHERE contrato_id=? AND competencia=? AND "
                                   "status='aprovado'", c.contrato_id, comp)
            out.append({
                "contrato_id": c.contrato_id, "cliente": c.cliente, "competencia": comp, "prazo": pz,
                "situacao": "fechada" if fechado else "projecao",
                "apurado_ate_hoje": {"total": str(calc.total), "conhecimento_ate": agora.isoformat(),
                                     "ref": calc.ref, "definitivo": calc.definitivo,
                                     "linhas": [{"ref": calc.ref_linha(l), "item": l.item, "quantidade": str(l.quantidade),
                                                 "valor": str(l.valor), "definitiva": l.definitiva}
                                                for l in calc.linhas]},
                "fechamento": dict(fechado) if fechado else None,
                "o_que_pode_mudar": {
                    "hipoteses": hip,
                    "pendencias_abertas": len(pend),
                    "lotes_suspeitos": [{"lote": f"lote:{s['id']}", "placar": s["placar_suspeita"],
                                         "motivos": json.loads(s["motivos_suspeita"])} for s in suspeitos],
                    "dias_ate_o_corte": pz["dias_restantes"],
                    "movimentos": "entradas e saídas informadas até o corte entram nesta competência; "
                                  "depois dele viram ajuste na próxima nota",
                },
            })
        return out

    # ---------------- notas e divergências ----------------
    def notas_da_org(self, org_id: str) -> list[dict]:
        cli = {c.cliente for c in self.contratos_da_org(org_id)}
        ajustes = [a for c in self.contratos_da_org(org_id)
                   for a in self.aj.listar(c.contrato_id, status=("proposto", "aprovado", "aplicado", "rejeitado"))]
        out = []
        for n in self.notas:
            if n["cliente"] not in cli:
                continue
            out.append({**{k: n[k] for k in ("nota_id", "competencia", "data_emissao", "item", "quantidade",
                                             "valor_unitario", "valor_item", "observacao")},
                        "ref": f"nota:{n['nota_id']}",
                        "ajustes_aplicados": [_aj(a) for a in ajustes if a.nota_destino == n["nota_id"]],
                        "ajustes_da_competencia": [_aj(a) for a in ajustes if a.competencia_origem == n["competencia"]]})
        return out

    def divergencias(self, org_id: str) -> list[dict]:
        out = []
        for l in self.conciliacao.linhas:
            if self.indice.por_cliente.get(l.nota.cliente) != org_id:
                continue
            out.append({"ref": l.ref, "nota": l.nota.ref, "nota_id": l.nota.nota_id, "competencia": l.nota.competencia, "linha": l.nota.chave,
                        "cobrado": str(l.C), "valor_pela_regra_hoje": str(l.R_hoje), "diferenca_hoje": str(l.total_hoje),
                        "componentes": [{"nome": k, "valor": str(v.valor), "objetivo": v.objetivo,
                                         "quem_resolve": v.quem_resolve, "ref": l.ref_componente(k)}
                                        for k, v in l.componentes.items()]})
        return out


def _aj(a) -> dict:
    return {"ref": a.ref, "componente": a.componente, "valor": str(a.valor), "status": a.status, "motivo": a.motivo,
            "competencia_origem": a.competencia_origem, "nota_destino": a.nota_destino}
