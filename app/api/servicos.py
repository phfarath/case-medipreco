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
from threading import Lock
from typing import Callable

from billing.acesso import Indice, org_id_do_contrato
from billing.ajustes import ServicoAjustes
from billing.base import BaseVidas, Evento, Pessoa, carregar_base, carregar_notas
from billing.base.detector_chegada import AvaliacaoChegada, Impacto, avaliar_chegada, historico_ate
from billing.base.repositorio import EXTRACAO
from billing.conciliacao.decomposicao import Conciliacao, conciliar, registrar_no_rastreador
from billing.core import carregar_contratos
from billing.core.contratos import ContratoVersao, carregar_clausulas
from billing.core.motor import Calculo, calcular
from billing import config
from billing.faturamento import BancoSimulado, CobradorSimulado, EmissorSimulado, ServicoFaturamento
from billing.fechamento import Repositorio, ServicoFechamento
from billing.rastreio import Rastreador, Visao

from .auth import Usuario, cadastro_demo
from .ingestao import LinhaDoTempo, LinhaValidada, ler_csv, redigir, validar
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
        self.fech = ServicoFechamento(self.repo, list(self.contratos.values()), relogio=relogio_real,
                                      bloqueios=self.bloqueios_de_fechamento)
        self.aj = ServicoAjustes(self.repo, self.contratos, self.fech, notas=self.notas, relogio=relogio_real)
        # Revisão do D3, ponto 2: emissão, cobrança e banco por adaptador. Em produção não existe simulado.
        self.fat = None if config.ambiente() == "producao" else ServicoFaturamento(
            self.repo, self.fech, EmissorSimulado(), CobradorSimulado(), BancoSimulado(), relogio=relogio_real)
        self._conc = conciliacao
        self._inicializacao_conciliacao = Lock()
        self._calcs: dict[str, Calculo] = {}
        self._bases: dict[bool, tuple[int, BaseVidas]] = {}
        self.ouvintes: list[Callable[[str, dict], None]] = []   # D4: a operação escuta eventos do domínio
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
        # Várias pessoas podem abrir o histórico enquanto a primeira conciliação ainda está em curso.
        with self._inicializacao_conciliacao:
            if self._conc is None:
                self._conc = conciliar(self.notas, self.contratos, self.base_kit, registrar=self._guardar_calc)
            return self._conc

    def _guardar_calc(self, c: Calculo) -> str:
        self._calcs[c.identidade] = c
        return c.ref

    def base(self, incluir_quarentena: bool = False, excluir_lotes: frozenset[str] = frozenset()) -> BaseVidas:
        """Base efetiva: kit + eventos aceitos pelo portal. Recalculada só quando a loja muda.

        Revisão do D3, ponto 4: por padrão é a base CONFIRMADA, sem os lotes em quarentena (status 'suspeito')
        nem os anulados. `incluir_quarentena=True` dá a base da PROJEÇÃO: o que a fatura seria se os lotes em
        quarentena estiverem certos. Fechamento, ajuste e conciliação usam só a confirmada.
        """
        chave = incluir_quarentena
        if not excluir_lotes and chave in self._bases and self._bases[chave][0] == self.loja.versao:
            return self._bases[chave][1]
        fora = {"anulado"} if incluir_quarentena else {"anulado", "suspeito"}
        evs, pessoas = [], dict(self.base_kit.pessoas)
        for r in self.loja.todos("SELECT e.* , l.status AS lote_status FROM evento_aceito e JOIN lote l ON l.id = e.lote_id "
                                 "ORDER BY e.evento_id"):
            if r["lote_status"] in fora or r["lote_id"] in excluir_lotes:
                continue
            evs.append(Evento(r["evento_id"], r["pessoa_id"], r["cnpj"], r["tipo_evento"], r["plano"],
                              datetime.fromisoformat(r["processado_em"]), date.fromisoformat(r["informado_em"]),
                              r["origem"], r["lote_id"]))
            pessoas.setdefault(r["pessoa_id"], Pessoa(r["pessoa_id"], r["tipo_pessoa"], r["titular_id"] or None))
        b = BaseVidas([*self.base_kit.eventos, *evs], pessoas, self.base_kit.cliente_do_cnpj,
                      self.base_kit.anulacoes, self.base_kit.reversoes)
        if not excluir_lotes:
            self._bases[chave] = (self.loja.versao, b)
        return b

    BLOQUEIAM_FECHAMENTO = ("lote_suspeito", "contestacao")

    def bloqueios_de_fechamento(self, contrato_id: str, competencia: str) -> list[str]:
        """Revisão do D3, ponto 5. DECISÃO: lote em quarentena e contestação aberta da organização bloqueiam o
        fechamento de todos os contratos dela; linha rejeitada não bloqueia (é do RH e pode nunca voltar)."""
        org = org_id_do_contrato(contrato_id)
        q = ",".join("?" * len(self.BLOQUEIAM_FECHAMENTO))
        return [f"{r['id']} ({r['tipo']}: {r['titulo']})" for r in self.loja.todos(
            f"SELECT id, tipo, titulo FROM pendencia WHERE org_id=? AND status='aberta' AND tipo IN ({q}) ORDER BY id",
            org, *self.BLOQUEIAM_FECHAMENTO)]

    def lotes_em_quarentena(self, org_id: str) -> list[dict]:
        return [dict(r) for r in self.loja.todos(
            "SELECT id, recebido_em, placar_suspeita, motivos_suspeita, aceitas FROM lote "
            "WHERE org_id=? AND status='suspeito' ORDER BY recebido_em, id", org_id)]

    def avisar(self, tipo: str, dados: dict) -> None:
        for f in list(self.ouvintes):
            f(tipo, dados)

    def rastreador(self) -> Rastreador:
        if not (self._rast and self._rast[0] == self.loja.versao):
            r = Rastreador(list(self.contratos.values()), self.base(), self.notas, self.clausulas)
            r._opacas = self._opacas                       # opacas sobrevivem à troca da base
            registrar_no_rastreador(r, self.conciliacao, self.base_kit, self.contratos)
            self._rast = (self.loja.versao, r)
        r = self._rast[1]
        # Outra consulta pode registrar uma prévia durante a montagem desta visão.
        for c in tuple(self._calcs.values()):
            r.registrar(c)
        self.aj.registrar_no_rastreador(r)
        for f in self.repo.todos("SELECT id FROM fechamento"):
            fe = self.fech.obter(f["id"])
            d = fe.model_dump(mode="json", exclude={"proposto_por", "aprovado_por"})
            r.registrar_objeto(fe.ref, {**d, "ref": fe.ref, "tipo": "fechamento"}, org_id=org_id_do_contrato(fe.contrato_id))
        return r

    def visao(self, u: Usuario, sessao: str = "") -> Visao:
        return self.rastreador().visao(u.escopo(sessao))

    def calcular(self, c: ContratoVersao, competencia: str, K: datetime, hipoteses=None, detalhar=True,
                 base: BaseVidas | None = None) -> Calculo:
        calc = calcular(c, competencia, K, base or self.base(), hipoteses, detalhar=detalhar)
        if detalhar:
            self._guardar_calc(calc)
        return calc

    def pessoas_da_org(self, org_id: str) -> dict[str, Pessoa]:
        """Só as pessoas que já tiveram evento nos CNPJs da organização. Validar contra a base inteira deixaria
        o RH de um cliente descobrir, pela mensagem de erro, se um pseudônimo existe em outro cliente."""
        cnpjs = set(self.orgs[org_id].cnpjs)
        b = self.base(incluir_quarentena=True)
        ids = {e.pessoa_id for e in b.eventos if e.cnpj in cnpjs}
        return {p: b.pessoas[p] for p in ids if p in b.pessoas}

    # ---------------- ingestão (W1) ----------------
    def linha_do_tempo(self, org_id: str) -> LinhaDoTempo:
        """Histórico por data informada, com anulações e incluindo lotes em quarentena (para não deixar o RH
        mandar de novo o que já está em análise)."""
        cnpjs = self.orgs[org_id].cnpjs
        return LinhaDoTempo(self.base(incluir_quarentena=True).eventos_conhecidos(self.agora(), cnpjs,
                                                                                  aplicar_anulacoes=True))

    def inicio_aberta(self, org_id: str) -> date | None:
        comps = [prazo(c, self.agora())["competencia"] for c in self.contratos_da_org(org_id)]
        return date.fromisoformat(f"{min(comps)}-01") if comps else None

    def receber_lote(self, u: Usuario, nome: str, conteudo: bytes) -> dict:
        org = self.orgs[u.org_id]
        h = hashlib.sha256(conteudo).hexdigest()
        ex = self.loja.um("SELECT id FROM lote WHERE org_id=? AND arquivo_hash=?", org.org_id, h)
        if ex is not None:                          # mesmo arquivo de novo: devolve o mesmo resumo
            return {**self.resumo_lote(ex["id"]), "repetido": True}
        linhas, ignoradas = ler_csv(conteudo)
        agora = self.agora()
        val = validar(linhas, set(org.cnpjs), self.planos[org.org_id], self.linha_do_tempo(org.org_id),
                      self.pessoas_da_org(org.org_id), agora.date(), self.inicio_aberta(org.org_id))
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
            self.avisar("lote_recebido", {"lote_id": lid, "org_id": org.org_id})
            self._pontuar(lid)
        out = self.resumo_lote(lid)
        out["colunas_ignoradas"] = ignoradas
        out["avisos"] = [{"numero": x.numero, "aviso": x.aviso} for x in val if x.aviso]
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

    def _quantidade(self, calc: Calculo) -> int:
        return int(sum(l.quantidade for l in calc.linhas))

    def _impacto(self, org_id: str, lid: str) -> Impacto | None:
        """Quanto o lote mexe na competência em aberto, pelo motor. O maior impacto entre os contratos da org."""
        agora = self.agora()
        sem = self.base(incluir_quarentena=True, excluir_lotes=frozenset({lid}))
        com = self.base(incluir_quarentena=True)
        melhor = None
        for c in self.contratos_da_org(org_id):
            comp = prazo(c, agora)["competencia"]
            a = self.calcular(c, comp, agora, detalhar=False, base=sem)
            d = self.calcular(c, comp, agora, detalhar=False, base=com)
            qa, qd = self._quantidade(a), self._quantidade(d)
            cruza = False
            if "faixas" in c.params:
                lims = [f["ate"] for f in c.p("faixas") if f["ate"] is not None]
                cruza = sum(qa > x for x in lims) != sum(qd > x for x in lims)
            imp = Impacto(qa, qd, str(a.total), str(d.total), cruza)
            if melhor is None or (imp.cruza_faixa, imp.variacao) > (melhor.cruza_faixa, melhor.variacao):
                melhor = imp
        return melhor

    def avaliar_lote(self, lid: str) -> AvaliacaoChegada | None:
        """Detector na chegada (revisão do D3, ponto 3): só o histórico anterior ao lote, mais o impacto no motor."""
        proj = self.base(incluir_quarentena=True)
        evs = [e for e in proj.eventos if e.lote_id == lid]
        if not evs:
            return None
        org = self.loja.um("SELECT org_id FROM lote WHERE id=?", lid)["org_id"]
        cliente = proj.cliente_do_cnpj[evs[0].cnpj]
        recebido = min(e.processado_em for e in evs)
        hist = historico_ate(proj, cliente, recebido, excluir_lote=lid)
        return avaliar_chegada(lid, cliente, evs, recebido, hist, self._impacto(org, lid))

    def _pontuar(self, lid: str) -> None:
        """Lote suspeito vai para QUARENTENA (status 'suspeito'): sai da prévia confirmada, entra só na projeção,
        e vira pendência bloqueante da operação. Nada é anulado aqui (DA-2): anular pede o RH e duas pessoas."""
        av = self.avaliar_lote(lid)
        if av is None:
            return
        with self.loja.transacao() as con:
            con.execute("UPDATE lote SET placar_suspeita=?, motivos_suspeita=? WHERE id=?",
                        (av.placar, json.dumps(av.motivos, ensure_ascii=False), lid))
            if av.suspeito:
                org = con.execute("SELECT org_id FROM lote WHERE id=?", (lid,)).fetchone()[0]
                con.execute("UPDATE lote SET status='suspeito' WHERE id=?", (lid,))
                pid = f"PEN-{con.execute('SELECT COUNT(*) FROM pendencia').fetchone()[0] + 1:05d}"
                con.execute("INSERT INTO pendencia VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (pid, org, "operacao", "lote_suspeito", f"lote:{lid}", f"Lote {lid} em quarentena",
                             "; ".join(av.motivos), json.dumps({"lote_id": lid, "sinais": av.sinais}), "aberta",
                             self.agora().isoformat(), None, None))
        if av.suspeito:
            self.loja.versao += 1
            self.avisar("lote_em_quarentena", {"lote_id": lid, "org_id": org, "motivos": av.motivos})

    def liberar_quarentena(self, u: Usuario, lid: str, motivo: str) -> dict:
        """A operação libera o lote depois de o RH confirmar que ele está certo. O lote passa a contar na base
        confirmada. Quem libera fica registrado; não precisa de segunda pessoa porque nada é apagado."""
        if "operacao" not in u.papeis:
            raise PermissionError("só a operação libera quarentena")
        with self.loja.transacao() as con:
            l = con.execute("SELECT status FROM lote WHERE id=?", (lid,)).fetchone()
            if l is None or l[0] != "suspeito":
                raise ValueError("lote não está em quarentena")
            con.execute("UPDATE lote SET status='confirmado' WHERE id=?", (lid,))
            con.execute("UPDATE pendencia SET status='resolvida', resolvida_em=?, resolvida_por=? WHERE ref=? AND "
                        "tipo='lote_suspeito' AND status='aberta'", (self.agora().isoformat(), u.usuario_id, f"lote:{lid}"))
        self.loja.versao += 1
        self.avisar("lote_liberado", {"lote_id": lid, "por": u.usuario_id, "motivo": motivo})
        return self.resumo_lote(lid)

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
        agora = self.agora()
        d = {k: (dados.get(k) or "").strip() for k in ("pessoa_id", "tipo_pessoa", "titular_id", "cnpj",
                                                       "tipo_evento", "plano", "data_informada")}
        [lv] = validar([d], set(org.cnpjs), self.planos[org.org_id], self.linha_do_tempo(org.org_id),
                       self.pessoas_da_org(org.org_id), agora.date(), self.inicio_aberta(org.org_id))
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
        suspeitos = self.lotes_em_quarentena(org_id)
        proj = self.base(incluir_quarentena=True) if suspeitos else None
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
            projecao = None
            if proj is not None:
                cp = self.calcular(c, comp, agora, detalhar=False, base=proj)
                projecao = {"total": str(cp.total), "diferenca": str(cp.total - calc.total),
                            "quantidade": self._quantidade(cp), "lotes": [f"lote:{s['id']}" for s in suspeitos],
                            "explicacao": "quanto a competência ficaria se os lotes em quarentena estiverem certos; "
                                          "não entra em fechamento até a operação liberar"}
            out.append({
                "contrato_id": c.contrato_id, "cliente": c.cliente, "competencia": comp, "prazo": pz,
                "situacao": "fechada" if fechado else "projecao",
                "apurado_ate_hoje": {"total": str(calc.total), "conhecimento_ate": agora.isoformat(),
                                     "ref": calc.ref, "definitivo": calc.definitivo,
                                     "linhas": [{"ref": calc.ref_linha(l), "item": l.item, "base_calculo": l.base_calculo,
                                                 "quantidade": str(l.quantidade),
                                                 "valor": str(l.valor), "definitiva": l.definitiva}
                                                for l in calc.linhas]},
                "fechamento": dict(fechado) if fechado else None,
                "projecao_com_quarentena": projecao,
                "o_que_pode_mudar": {
                    "hipoteses": hip,
                    "pendencias_abertas": len(pend),
                    "lotes_suspeitos": [{"id": s["id"], "lote": f"lote:{s['id']}", "placar": s["placar_suspeita"],
                                         "eventos": s["aceitas"], "motivos": json.loads(s["motivos_suspeita"])}
                                        for s in suspeitos],
                    "dias_ate_o_corte": pz["dias_restantes"],
                    "movimentos": "entradas e saídas informadas até o corte entram nesta competência; "
                                  "depois dele viram ajuste na próxima nota",
                },
            })
        return out

    # ---------------- faturamento: nota, cobrança, pagamento (revisão do D3, ponto 2) ----------------
    def _exige_fat(self) -> ServicoFaturamento:
        if self.fat is None:
            raise LookupError("faturamento sem adaptador real configurado")
        return self.fat

    def emitir_faturas(self, u: Usuario, fechamento_id: str) -> list[dict]:
        out = self._exige_fat().emitir(fechamento_id, u.usuario_id)
        for fa in out:
            self.avisar("fatura_emitida", {"fatura_id": fa["id"], "org_id": org_id_do_contrato(fa["contrato_id"])})
        return out

    def simular_pagamento(self, u: Usuario, fatura_id: str, cenario: str) -> dict:
        fa = self._exige_fat().simular_pagamento(fatura_id, cenario)
        org = org_id_do_contrato(fa["contrato_id"])
        if fa["situacao"] in ("parcial", "a_maior"):
            with self.loja.transacao() as con:
                aberta = con.execute("SELECT id FROM pendencia WHERE ref=? AND tipo='recebimento_divergente' AND "
                                     "status='aberta'", (fa["ref"],)).fetchone()
                if aberta is None:
                    pid = f"PEN-{con.execute('SELECT COUNT(*) FROM pendencia').fetchone()[0] + 1:05d}"
                    o_que = ("recebido menos que o cobrado" if fa["situacao"] == "parcial"
                             else "recebido mais que o cobrado: devolver ou compensar é decisão humana")
                    con.execute("INSERT INTO pendencia VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                                (pid, org, "operacao", "recebimento_divergente", fa["ref"],
                                 f"Recebimento divergente em {fa['nota_numero']}",
                                 f"{o_que}; cobrado {fa['valor']}, recebido {fa['recebido']}",
                                 json.dumps({"fatura_id": fatura_id}), "aberta", self.agora().isoformat(), None, None))
        self.avisar("pagamento_conciliado", {"fatura_id": fatura_id, "org_id": org, "situacao": fa["situacao"]})
        return fa

    def faturas_da_org(self, org_id: str) -> list[dict]:
        if self.fat is None:
            return []
        return self.fat.todas({c.contrato_id for c in self.contratos_da_org(org_id)})

    # ---------------- notas e divergências ----------------
    def notas_da_org(self, org_id: str) -> list[dict]:
        cli = {c.cliente for c in self.contratos_da_org(org_id)}
        ajustes = [a for c in self.contratos_da_org(org_id)
                   for a in self.aj.listar(c.contrato_id, status=("proposto", "aprovado", "aplicado", "rejeitado"))]
        out = []
        for n in self.notas:
            if n["cliente"] not in cli:
                continue
            out.append({**{k: n[k] for k in ("nota_id", "competencia", "data_emissao", "tomador", "item", "base_calculo", "quantidade",
                                             "valor_unitario", "valor_item", "observacao")},
                        "ref": f"nota:{n['nota_id']}",
                        "ajustes_aplicados": [_aj(a) for a in ajustes if a.nota_destino == n["nota_id"]],
                        "ajustes_da_competencia": [_aj(a) for a in ajustes if a.competencia_origem == n["competencia"]]})
        return out

    def quantidades_conciliadas(self, linha) -> dict | None:
        nota = linha.nota
        itens = [n for n in nota.itens_nota if n["item"].startswith("Mensalidade")]
        if len(itens) != 1 or itens[0]["base_calculo"] not in ("titulares", "vidas"):
            return None
        calc = self.calcular(self.contratos[nota.cliente], nota.competencia, nota.contagem_em,
                             detalhar=False, base=self.base_kit)
        corte = calc.linha(nota.cnpj_tomador, nota.item_motor)
        if corte.base_calculo != itens[0]["base_calculo"]:
            return None
        return {"unidade": corte.base_calculo, "cobradas": int(itens[0]["quantidade"]),
                "no_corte": int(corte.quantidade), "unitario": itens[0]["valor_unitario"]}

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
