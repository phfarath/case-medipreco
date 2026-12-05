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
from .core.contratos import ContratoVersao, carregar_clausulas
from .core.memoria import Ref, clausulas_da_fonte, parametros_usados
from .core.motor import Calculo


class RefDesconhecida(LookupError):
    pass


def _j(x: Any) -> Any:
    if isinstance(x, Decimal):
        return str(x)
    if isinstance(x, datetime):
        return x.isoformat()
    if hasattr(x, "isoformat"):
        return x.isoformat()
    return x


class Rastreador:
    def __init__(self, contratos: dict[str, ContratoVersao] | list[ContratoVersao], base: BaseVidas,
                 notas: list[dict] | None = None, clausulas: dict[tuple[str, int], dict] | None = None,
                 sal_opaco: bytes = b"troque-em-producao"):
        vs = contratos.values() if isinstance(contratos, dict) else contratos
        self.contratos = {(c.contrato_id, c.versao): c for c in vs}
        self.base = base
        self.notas = {n["nota_id"]: n for n in (notas or [])}
        self.clausulas = carregar_clausulas() if clausulas is None else clausulas
        self.calculos: dict[str, Calculo] = {}
        self.extras: dict[str, Callable[[], dict]] = {}     # fechamentos, ajustes, componentes (registrados fora)
        self._eventos = {e.evento_id: e for e in base.eventos}
        self._ev_pessoa: dict[str, list[int]] = {}
        for e in base.eventos:
            self._ev_pessoa.setdefault(e.pessoa_id, []).append(e.evento_id)
        self._sal = sal_opaco
        self._opacas: dict[str, str] = {}

    # ---------------- registro ----------------
    def registrar(self, calculo: Calculo) -> str:
        self.calculos[calculo.hash_resultado[:16]] = calculo
        return calculo.ref

    def registrar_objeto(self, ref: str, carga: Callable[[], dict] | dict) -> None:
        """Para fechamentos, ajustes e componentes de conciliação, que vivem fora do motor."""
        self.extras[ref] = carga if callable(carga) else (lambda c=carga: c)

    # ---------------- resolução ----------------
    def resolver(self, ref: str, limite: int = 50, deslocamento: int = 0) -> dict:
        if ref.startswith("opaca:"):
            ref = self._de_opaca(ref)
        if ref in self.extras:
            return {"ref": ref, "tipo": Ref.separar(ref)[0], **self.extras[ref]()}
        tipo, ident = Ref.separar(ref)
        fn = getattr(self, f"_r_{tipo}", None)
        if fn is None:
            raise RefDesconhecida(ref)
        out = fn(ident, limite=limite, deslocamento=deslocamento)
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

    def _r_pessoa(self, ident, **_):
        p = self.base.pessoas.get(ident)
        if p is None:
            raise RefDesconhecida(f"pessoa {ident}")
        evs = self._ev_pessoa.get(ident, [])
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
        l = self.base.lotes().get(ident)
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
        n = self.notas.get(ident)
        if n is None:
            raise RefDesconhecida(f"nota {ident}")
        return {**n, "links": []}

    # ---------------- caminho completo ----------------
    def caminho(self, ref_linha: str, max_vidas: int = 5) -> dict:
        """Árvore da cobrança até os eventos. Corta as vidas em `max_vidas` (o resto continua paginável)."""
        l = self.resolver(ref_linha, limite=max_vidas)
        return {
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
        if ref not in self._opacas:
            dig = hmac.new(self._sal, ref.encode(), hashlib.sha256).hexdigest()[:16]
            self._opacas[ref] = f"opaca:{dig}"
        return self._opacas[ref]

    def _de_opaca(self, op: str) -> str:
        for k, v in self._opacas.items():
            if v == op:
                return k
        raise RefDesconhecida(op)

    def para_agente(self, carga: Any) -> Any:
        """Troca toda referência de pessoa e de evento por uma opaca (o evento carrega o pessoa_id) e tira o CNPJ
        de vínculos individuais. Agregados, cláusulas, parâmetros e valores passam como estão."""
        if isinstance(carga, dict):
            out = {}
            for k, v in carga.items():
                if k == "pessoa_id":
                    continue
                if k in ("evento_inicio", "evento_fim") and isinstance(v, int):
                    out[k] = self.opaca(Ref.evento(v))
                else:
                    out[k] = self.para_agente(v)
            return out
        if isinstance(carga, list):
            return [self.para_agente(x) for x in carga]
        if isinstance(carga, str) and (carga.startswith("pessoa:") or carga.startswith("evento:")):
            return self.opaca(carga)
        return carga
