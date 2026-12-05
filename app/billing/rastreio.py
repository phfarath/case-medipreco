"""Navegação pelas referências da memória de cálculo (D2 → D3/D4).

    r = Rastreador(contratos, base, notas)
    r.registrar(calculo)
    r.resolver("linha:3f9a.../L1")      → a linha, os passos, as cláusulas, os parâmetros e quem foi contado
    r.caminho("linha:3f9a.../L1")       → a árvore inteira: cobrança → cláusula → parâmetro → vida → evento → lote

Toda resposta é um dicionário com `ref`, `tipo`, os dados do objeto e `links` (outras referências para seguir).
O Rastreador só lê: não calcula, não grava, não muda nada. É a base das ferramentas do agente (D4), que recebem
a versão `para_agente()`, com referências opacas no lugar de pessoa_id (LGPD: pseudônimo ainda é dado pessoal).
"""
from __future__ import annotations

import hashlib
import hmac
from datetime import datetime
from decimal import Decimal
from typing import Any, Callable

from .base.base_vidas import BaseVidas
from .base.repositorio import EXTRACAO
from . import config
from .acesso import Escopo, Indice
from .core.contratos import ContratoVersao, carregar_clausulas
from .core.memoria import Ref, clausulas_da_fonte, parametros_usados
from .core.motor import Calculo


class RefDesconhecida(LookupError):
    pass


class AcessoNegado(RefDesconhecida):
    """Fora do escopo do leitor. Herda de RefDesconhecida de propósito: para quem pergunta, não existe."""


def _j(x: Any) -> Any:
    if isinstance(x, Decimal):
        return str(x)
    if isinstance(x, datetime):
        return x.isoformat()
    if hasattr(x, "isoformat"):
        return x.isoformat()
    return x


class Rastreador:
    """Índice das referências. Só registra; ler é sempre por uma Visao com Escopo (`rast.visao(escopo)`)."""

    def __init__(self, contratos: dict[str, ContratoVersao] | list[ContratoVersao], base: BaseVidas,
                 notas: list[dict] | None = None, clausulas: dict[tuple[str, int], dict] | None = None,
                 sal_opaco: bytes | None = None):
        vs = list(contratos.values() if isinstance(contratos, dict) else contratos)
        self.contratos = {(c.contrato_id, c.versao): c for c in vs}
        self.indice = Indice(vs)
        self.base = base
        self.notas = {n["nota_id"]: n for n in (notas or [])}
        self._linhas_nota: dict[str, list[dict]] = {}            # uma nota pode ter várias linhas (Aurora: Base e Plus)
        for n in notas or []:
            self._linhas_nota.setdefault(n["nota_id"], []).append(n)
        self.clausulas = carregar_clausulas() if clausulas is None else clausulas
        self.calculos: dict[str, Calculo] = {}
        self.extras: dict[str, tuple[str | None, Callable[[], dict]]] = {}   # ref -> (org, carga)
        self._eventos = {e.evento_id: e for e in base.eventos}
        self._ev_pessoa: dict[str, list[int]] = {}
        for e in base.eventos:
            self._ev_pessoa.setdefault(e.pessoa_id, []).append(e.evento_id)
        self._lotes = base.lotes()
        self._sal = sal_opaco if sal_opaco is not None else config.sal_opaco()
        self._opacas: dict[tuple[str, str], str] = {}                     # (chave do escopo, opaca) -> ref

    # ---------------- registro ----------------
    def registrar(self, calculo: Calculo) -> str:
        self.calculos[calculo.identidade] = calculo
        return calculo.ref

    def registrar_objeto(self, ref: str, carga: Callable[[], dict] | dict, *, cliente: str | None = None,
                         org_id: str | None = None) -> None:
        """Para fechamentos, ajustes e componentes de conciliação, que vivem fora do motor. Dono obrigatório."""
        org = org_id or self.indice.por_cliente.get(cliente or "")
        if org is None:
            raise ValueError(f"{ref}: objeto registrado sem organização dona")
        self.extras[ref] = (org, carga if callable(carga) else (lambda c=carga: c))

    def visao(self, escopo: Escopo) -> "Visao":
        return Visao(self, escopo)

    # ---------------- dono de cada referência ----------------
    def org_de(self, ref: str) -> set[str]:
        """Organizações donas do objeto. Vazio = ninguém (então ninguém lê)."""
        if ref in self.extras:
            return {self.extras[ref][0]}
        tipo, ident = Ref.separar(ref)
        ix = self.indice
        if tipo in ("contrato", "clausula", "parametro"):
            c, _ = self._contrato(ident)
            return {ix.por_contrato[c.contrato_id]}
        if tipo in ("calculo", "linha"):
            calc = self.calculos.get(ident.partition("/")[0])
            return {ix.por_cliente[calc.cliente]} if calc else set()
        if tipo == "pessoa":
            return {ix.por_cnpj[self._eventos[e].cnpj] for e in self._ev_pessoa.get(ident, [])
                    if self._eventos[e].cnpj in ix.por_cnpj}
        if tipo == "evento":
            e = self._eventos.get(int(ident)) if ident.isdigit() else None
            return {ix.por_cnpj[e.cnpj]} if e and e.cnpj in ix.por_cnpj else set()
        if tipo == "lote":
            l = self._lotes.get(ident)
            return {ix.por_cliente[l.cliente]} if l and l.cliente in ix.por_cliente else set()
        if tipo == "nota":
            n = self.notas.get(ident.partition("#")[0])
            return {ix.por_cliente[n["cliente"]]} if n and n["cliente"] in ix.por_cliente else set()
        return set()

    # ---------------- resolução (interna; de fora, só pela Visao) ----------------
    def _resolver(self, ref: str, escopo: Escopo, limite: int = 50, deslocamento: int = 0) -> dict:
        try:
            donos = self.org_de(ref)
        except (RefDesconhecida, KeyError, ValueError):
            raise RefDesconhecida(ref) from None
        if not any(escopo.permite(o) for o in donos):
            raise AcessoNegado(ref)
        if ref in self.extras:
            return {"ref": ref, "tipo": Ref.separar(ref)[0], **self.extras[ref][1]()}
        tipo, ident = Ref.separar(ref)
        fn = getattr(self, f"_r_{tipo}", None)
        if fn is None:
            raise RefDesconhecida(ref)
        out = fn(ident, limite=limite, deslocamento=deslocamento, escopo=escopo)
        return {"ref": ref, "tipo": tipo, **out}

    def _contrato(self, ident: str) -> tuple[ContratoVersao, str]:
        base, _, resto = ident.partition("@v")
        num = ""
        for i, ch in enumerate(resto):
            if not ch.isdigit():
                num, resto = resto[:i], resto[i:]
                break
        else:
            num, resto = resto, ""
        c = self.contratos.get((base, int(num or 0)))
        if c is None:
            raise RefDesconhecida(f"contrato {base}@v{num}")
        return c, resto

    def _r_contrato(self, ident, **_):
        c, _ = self._contrato(ident)
        cat = self.clausulas.get((c.contrato_id, c.versao), {})
        return {"cliente": c.cliente, "versao": c.versao, "tipo_regra": c.tipo_regra, "cnpjs": c.cnpjs,
                "faturamento": c.faturamento, "numero_contrato": cat.get("numero_contrato"),
                "arquivo": cat.get("arquivo"),
                "links": [Ref.parametro(c.contrato_id, c.versao, n) for n in sorted(c.params)]
                + [Ref.clausula(c.contrato_id, c.versao, n) for n in cat.get("clausulas", {})]}

    def _r_clausula(self, ident, **_):
        c, resto = self._contrato(ident)
        num = resto.lstrip("#")
        cat = self.clausulas.get((c.contrato_id, c.versao))
        if not cat or num not in cat["clausulas"]:
            raise RefDesconhecida(f"cláusula {num} de {c.contrato_id}@v{c.versao}")
        cl = cat["clausulas"][num]
        params = [n for n, p in sorted(c.params.items()) if num in clausulas_da_fonte(p.fonte)]
        return {"numero": num, "titulo": cl["titulo"], "texto": cl["texto"], "numero_contrato": cat["numero_contrato"],
                "arquivo": cat["arquivo"], "contrato": Ref.contrato(c.contrato_id, c.versao),
                "links": [Ref.parametro(c.contrato_id, c.versao, n) for n in params]}

    def _r_parametro(self, ident, **_):
        c, resto = self._contrato(ident)
        nome = resto.lstrip("/")
        if nome not in c.params:
            raise RefDesconhecida(f"parâmetro {nome}")
        p = parametros_usados(c)[nome]
        d = p.model_dump(mode="json")
        d["contrato"] = Ref.contrato(c.contrato_id, c.versao)
        d["links"] = list(p.clausulas)
        return d

    def _r_calculo(self, ident, **_):
        calc = self.calculos.get(ident)
        if calc is None:
            raise RefDesconhecida(f"cálculo {ident}")
        return {"contrato": Ref.contrato(calc.contrato_id, calc.versao), "cliente": calc.cliente,
                "competencia": calc.competencia, "conhecimento_ate": calc.conhecimento_ate.isoformat(),
                "total": str(calc.total), "definitivo": calc.definitivo, "hipoteses_usadas": calc.hipoteses_usadas,
                "hash_resultado": calc.hash_resultado, "hash_memoria": calc.hash_memoria,
                "passos": [{"id": p.id, "texto": p.texto} for p in calc.passos],
                "links": [calc.ref_linha(l) for l in calc.linhas] + [Ref.lote(x) for x in calc.lotes_anulados]}

    def _r_linha(self, ident, limite=50, deslocamento=0, **_):
        h, _, lid = ident.partition("/")
        calc = self.calculos.get(h)
        if calc is None:
            raise RefDesconhecida(f"cálculo {h}")
        try:
            l = next(x for x in calc.linhas if x.id == lid)
        except StopIteration:
            raise RefDesconhecida(f"linha {lid}") from None
        fs = l.fundamentos
        pagina = fs[deslocamento:deslocamento + limite]
        return {"calculo": calc.ref, "cliente": calc.cliente, "competencia": calc.competencia,
                "cnpj_tomador": l.cnpj_tomador, "item": l.item, "base_calculo": l.base_calculo,
                "quantidade": str(l.quantidade), "valor_unitario": _j(l.valor_unitario), "valor": str(l.valor),
                "definitiva": l.definitiva, "hipoteses": l.hipoteses,
                "passos": [p.model_dump(mode="json") for p in calc.passos if l.id in p.linhas],
                "clausulas": l.clausulas,
                "parametros": [calc.parametros[n].model_dump(mode="json") for n in calc.parametros
                               if calc.parametros[n].ref in l.parametros],
                "fundamentos": {"total": len(fs), "soma_pesos": str(sum((f.peso for f in fs), Decimal(0))),
                                "deslocamento": deslocamento,
                                "itens": [{"pessoa": Ref.pessoa(f.pessoa_id), "tipo_pessoa": f.tipo_pessoa,
                                           "peso": str(f.peso), "motivo": f.motivo,
                                           "vinculos": [{k: _j(v) for k, v in vv.model_dump().items()}
                                                        for vv in f.vinculos],
                                           "eventos": [Ref.evento(e) for e in f.eventos]} for f in pagina]},
                "links": l.clausulas + l.parametros + [Ref.pessoa(f.pessoa_id) for f in pagina]}

    def _r_pessoa(self, ident, escopo=None, **_):
        p = self.base.pessoas.get(ident)
        if p is None:
            raise RefDesconhecida(f"pessoa {ident}")
        evs = [e for e in self._ev_pessoa.get(ident, [])
               if escopo.permite(self.indice.por_cnpj.get(self._eventos[e].cnpj))]
        return {"tipo_pessoa": p.tipo, "titular": Ref.pessoa(p.titular_id) if p.titular_id else None,
                "eventos": [self._evento_dict(self._eventos[e]) for e in evs],
                "links": [Ref.evento(e) for e in evs]}

    def _evento_dict(self, e) -> dict:
        return {"evento": Ref.evento(e.evento_id), "pessoa": Ref.pessoa(e.pessoa_id), "cnpj": e.cnpj, "tipo_evento": e.tipo,
                "plano": e.plano, "informado_em": e.informado_em.isoformat(),
                "processado_em": e.processado_em.isoformat(), "origem": e.origem, "lote": Ref.lote(e.lote_id)}

    def _r_evento(self, ident, **_):
        e = self._eventos.get(int(ident))
        if e is None:
            raise RefDesconhecida(f"evento {ident}")
        d = self._evento_dict(e)
        anulado_em = [a.conhecido_em.isoformat() for a in self.base.anulacoes if e.lote_id in a.lotes]
        return {**d, "lote_anulado_em": anulado_em, "links": [d["pessoa"], d["lote"]]}

    def _r_lote(self, ident, **_):
        l = self._lotes.get(ident)
        if l is None:
            raise RefDesconhecida(f"lote {ident}")
        anul = [a for a in self.base.anulacoes if ident in a.lotes]
        return {"origem": l.origem, "cliente": l.cliente, "eventos": l.eventos,
                "primeiro_processamento": l.primeiro_processamento.isoformat(),
                "ultimo_processamento": l.ultimo_processamento.isoformat(),
                "anulado_hoje": ident in self.base.lotes_anulados(EXTRACAO),
                "anulacoes": [{"anulacao_id": a.anulacao_id, "motivo": a.motivo, "conhecido_em": a.conhecido_em.isoformat(),
                               "solicitado_por": a.solicitado_por, "aprovado_por": a.aprovado_por} for a in anul],
                "links": []}

    def _r_nota(self, ident, **_):
        """`nota:NF` ou `nota:NF#chave` (a chave da linha conciliada: Base/Plus, CNPJ com '-' no lugar de '/').
        Nota de uma linha devolve a linha; de várias, os dados da nota e os itens (antes do D3 só a última
        linha aparecia e `nota:NF#Base` não resolvia)."""
        nid, _, chave = ident.partition("#")
        linhas = self._linhas_nota.get(nid, [])
        if chave:
            linhas = [n for n in linhas if n["cnpj_tomador"].replace("/", "-") == chave
                      or (chave in ("Base", "Plus") and chave in n["item"])]
        if not linhas:
            raise RefDesconhecida(f"nota {ident}")
        if len(linhas) == 1:
            return {**linhas[0], "links": []}
        cab = {k: linhas[0][k] for k in ("nota_id", "cliente", "competencia", "data_emissao", "contagem_em",
                                         "observacao") if k in linhas[0]}
        itens = [{k: n.get(k) for k in ("item", "base_calculo", "quantidade", "valor_unitario", "valor_item",
                                        "cnpj_tomador")} for n in linhas]
        return {**cab, "itens": itens, "links": []}



class Visao:
    """O Rastreador visto por alguém: toda leitura confere o escopo, inclusive as referências opacas."""

    def __init__(self, rast: Rastreador, escopo: Escopo):
        self.rast = rast
        self.escopo = escopo

    # escrita delegada (registrar não expõe dado)
    def registrar(self, calculo: Calculo) -> str:
        return self.rast.registrar(calculo)

    def registrar_objeto(self, ref, carga, **kw) -> None:
        self.rast.registrar_objeto(ref, carga, **kw)

    def resolver(self, ref: str, limite: int = 50, deslocamento: int = 0) -> dict:
        if ref.startswith("opaca:"):
            ref = self._de_opaca(ref)
        return self.rast._resolver(ref, self.escopo, limite, deslocamento)

    # ---------------- caminho completo ----------------
    def caminho(self, ref_linha: str, max_vidas: int = 5) -> dict:
        """Árvore da cobrança até os eventos. Corta as vidas em `max_vidas` (o resto continua paginável)."""
        l = self.resolver(ref_linha, limite=max_vidas)
        return {
            "tipo": "caminho",
            "linha": {k: l[k] for k in ("ref", "cliente", "competencia", "item", "quantidade", "valor", "definitiva",
                                        "hipoteses")},
            "passos": [{"texto": p["texto"],
                        "clausulas": [self.resolver(c) for c in p["clausulas"]],
                        "parametros": [self.resolver(x) for x in p["parametros"]]} for p in l["passos"]],
            "vidas": {"total": l["fundamentos"]["total"],
                      "amostra": [{**f, "eventos": [self.resolver(e) for e in f["eventos"]]}
                                  for f in l["fundamentos"]["itens"]]},
        }

    # ---------------- referências opacas (para o agente) ----------------
    def opaca(self, ref: str) -> str:
        """HMAC do (escopo, ref) com o sal configurado: a mesma pessoa tem opacas diferentes em escopos
        ou sessões diferentes, e uma opaca de um escopo não resolve em outro."""
        chave = self.escopo.chave_opaca
        dig = hmac.new(self.rast._sal, f"{chave}|{ref}".encode(), hashlib.sha256).hexdigest()[:24]
        op = f"opaca:{dig}"
        self.rast._opacas[(chave, op)] = ref
        return op

    def _de_opaca(self, op: str) -> str:
        ref = self.rast._opacas.get((self.escopo.chave_opaca, op))
        if ref is None:
            raise RefDesconhecida(op)
        return ref

    def para_agente(self, carga: Any) -> Any:
        """Saída para o agente por lista de campos permitidos (ver saida_agente.py)."""
        from .saida_agente import filtrar
        return filtrar(carga, self.opaca)
