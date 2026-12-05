"""Saída para o agente por lista de campos PERMITIDOS (revisão do D2, ponto 7).

Antes, `para_agente` removia o que se sabia perigoso (pessoa_id, evento_*), e um campo novo passava direto.
Agora é o contrário: cada tipo de objeto tem um schema com os campos que o agente pode ver; o resto é
descartado, inclusive o que ainda não existe. Decisões que valem para todos os tipos:

- CNPJ não sai, em lugar nenhum (nem no contrato, nem na linha, nem nos vínculos de uma vida). O agente
  identifica o cliente pelo nome. Um CNPJ junto de uma referência de pessoa é o que liga o pseudônimo a uma
  empresa, e a LGPD trata pseudônimo como dado pessoal.
- Referências `pessoa:` e `evento:` viram opacas (HMAC do escopo + ref; ver Visao.opaca).
- Nomes de quem pediu ou aprovou (solicitado_por, aprovado_por, proposto_por) não saem: não ajudam a
  explicar uma cobrança e são dado de pessoa.
- Depois de filtrar, uma varredura final confere o texto inteiro: se sobrou `pessoa:` ou `evento:`
  em claro, levanta erro em vez de entregar.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable

FOLHA = None   # campo escalar (ou estrutura sem schema próprio, varrida sem chaves sensíveis)

PASSO = {"id": FOLHA, "texto": FOLHA, "clausulas": FOLHA, "parametros": FOLHA, "quantidade": FOLHA,
         "valor": FOLHA}
PARAMETRO = {"ref": FOLHA, "tipo": FOLHA, "nome": FOLHA, "valor": FOLHA, "status": FOLHA, "fonte": FOLHA,
             "clausulas": FOLHA, "alternativas": FOLHA, "nota": FOLHA, "contrato": FOLHA, "links": FOLHA}
CLAUSULA = {"ref": FOLHA, "tipo": FOLHA, "numero": FOLHA, "titulo": FOLHA, "texto": FOLHA,
            "numero_contrato": FOLHA, "arquivo": FOLHA, "contrato": FOLHA, "links": FOLHA}
VINCULO = {"inicio": FOLHA, "fim": FOLHA, "plano": FOLHA, "evento_inicio": FOLHA, "evento_fim": FOLHA}
EVENTO = {"ref": FOLHA, "tipo": FOLHA, "evento": FOLHA, "pessoa": FOLHA, "tipo_evento": FOLHA, "plano": FOLHA,
          "informado_em": FOLHA, "processado_em": FOLHA, "origem": FOLHA, "lote": FOLHA,
          "lote_anulado_em": FOLHA, "links": FOLHA}
VIDA = {"pessoa": FOLHA, "tipo_pessoa": FOLHA, "peso": FOLHA, "motivo": FOLHA, "vinculos": [VINCULO],
        "eventos": [EVENTO]}

SCHEMAS: dict[str, dict] = {
    "linha": {"ref": FOLHA, "tipo": FOLHA, "calculo": FOLHA, "cliente": FOLHA, "competencia": FOLHA,
              "item": FOLHA, "base_calculo": FOLHA, "quantidade": FOLHA, "valor_unitario": FOLHA, "valor": FOLHA,
              "definitiva": FOLHA, "hipoteses": FOLHA, "passos": [PASSO], "clausulas": FOLHA,
              "parametros": [PARAMETRO],
              "fundamentos": {"total": FOLHA, "soma_pesos": FOLHA, "deslocamento": FOLHA, "itens": [VIDA]},
              "links": FOLHA},
    "calculo": {"ref": FOLHA, "tipo": FOLHA, "contrato": FOLHA, "cliente": FOLHA, "competencia": FOLHA,
                "conhecimento_ate": FOLHA, "total": FOLHA, "definitivo": FOLHA, "hipoteses_usadas": FOLHA,
                "hash_resultado": FOLHA, "hash_memoria": FOLHA, "passos": [{"id": FOLHA, "texto": FOLHA}],
                "links": FOLHA},
    "contrato": {"ref": FOLHA, "tipo": FOLHA, "cliente": FOLHA, "versao": FOLHA, "tipo_regra": FOLHA,
                 "faturamento": FOLHA, "numero_contrato": FOLHA, "arquivo": FOLHA, "links": FOLHA},
    "clausula": CLAUSULA,
    "parametro": PARAMETRO,
    "pessoa": {"ref": FOLHA, "tipo": FOLHA, "tipo_pessoa": FOLHA, "titular": FOLHA, "eventos": [EVENTO],
               "links": FOLHA},
    "evento": EVENTO,
    "lote": {"ref": FOLHA, "tipo": FOLHA, "origem": FOLHA, "cliente": FOLHA, "eventos": FOLHA,
             "primeiro_processamento": FOLHA, "ultimo_processamento": FOLHA, "anulado_hoje": FOLHA,
             "anulacoes": [{"anulacao_id": FOLHA, "motivo": FOLHA, "conhecido_em": FOLHA}], "links": FOLHA},
    "nota": {"ref": FOLHA, "tipo": FOLHA, "nota_id": FOLHA, "cliente": FOLHA, "competencia": FOLHA,
             "data_emissao": FOLHA, "contagem_em": FOLHA, "item": FOLHA, "base_calculo": FOLHA,
             "quantidade": FOLHA, "valor_unitario": FOLHA, "valor_item": FOLHA, "observacao": FOLHA,
             "itens": [{"item": FOLHA, "base_calculo": FOLHA, "quantidade": FOLHA, "valor_unitario": FOLHA,
                        "valor_item": FOLHA}],
             "links": FOLHA},
    # linha conciliada e cada um dos seus componentes compartilham o prefixo componente:
    "componente": {"ref": FOLHA, "tipo": FOLHA, "cliente": FOLHA, "competencia": FOLHA, "nota": FOLHA,
                   "cobrado": FOLHA, "P": FOLHA, "R_corte": FOLHA, "R_emis": FOLHA, "R_hoje": FOLHA,
                   "total_emissao": FOLHA, "total_hoje": FOLHA, "hipoteses": FOLHA, "componentes": FOLHA,
                   "nome": FOLHA, "valor": FOLHA, "faixa": FOLHA, "hipoteses_que_mexem": FOLHA, "objetivo": FOLHA,
                   "de": FOLHA, "para": FOLHA, "links": FOLHA},
    "processo": {"ref": FOLHA, "tipo": FOLHA, "descricao": FOLHA, "contagem_em": FOLHA, "itens": FOLHA,
                 "valor": FOLHA, "links": FOLHA},
    "ajuste": {"ref": FOLHA, "tipo": FOLHA, "id": FOLHA, "cliente": FOLHA, "competencia_origem": FOLHA,
               "competencia_destino": FOLHA, "componente": FOLHA, "motivo": FOLHA, "valor": FOLHA,
               "status": FOLHA, "fechamento_origem": FOLHA, "hipoteses": FOLHA, "nota_destino": FOLHA,
               "links": FOLHA},
    "fechamento": {"ref": FOLHA, "tipo": FOLHA, "id": FOLHA, "cliente": FOLHA, "competencia": FOLHA,
                   "status": FOLHA, "total": FOLHA, "links": FOLHA},
    "caminho": {"tipo": FOLHA,
                "linha": {"ref": FOLHA, "cliente": FOLHA, "competencia": FOLHA, "item": FOLHA,
                          "quantidade": FOLHA, "valor": FOLHA, "definitiva": FOLHA, "hipoteses": FOLHA},
                "passos": [{"texto": FOLHA, "clausulas": [CLAUSULA], "parametros": [PARAMETRO]}],
                "vidas": {"total": FOLHA, "amostra": [VIDA]}},
}

# chaves que nunca saem, nem dentro de uma folha estruturada (valor de parâmetro, itens de processo...)
PROIBIDAS = {"cnpj", "cnpjs", "cnpj_tomador", "tomador", "pessoa_id", "titular_id", "solicitado_por",
             "aprovado_por", "proposto_por", "decisao"}
PREFIXOS_OPACOS = ("pessoa:", "evento:")
IDS_DE_EVENTO = {"evento_inicio", "evento_fim"}       # inteiros que identificam evento também viram opacos


_REF_EM_TEXTO = re.compile(r"\b(?:pessoa|evento):[A-Za-z0-9_.\-]+")
_EM_CLARO = re.compile(r"\b(pessoa|evento):(?!\s)")


class VazamentoNaSaida(RuntimeError):
    pass


def _folha(v: Any, opaca: Callable[[str], str]) -> Any:
    if isinstance(v, str):                 # ref inteira ou citada no meio de um texto livre
        return _REF_EM_TEXTO.sub(lambda m: opaca(m.group(0)), v)
    if isinstance(v, dict):
        return {k: _folha(x, opaca) for k, x in v.items() if k not in PROIBIDAS}
    if isinstance(v, (list, tuple)):
        return [_folha(x, opaca) for x in v]
    return v


def _aplicar(v: Any, schema: Any, opaca: Callable[[str], str]) -> Any:
    if schema is FOLHA:
        return _folha(v, opaca)
    if isinstance(schema, list):
        return [_aplicar(x, schema[0], opaca) for x in (v or [])]
    if isinstance(v, dict):
        return {k: (opaca(f"evento:{v[k]}") if k in IDS_DE_EVENTO and isinstance(v[k], int)
                    else _aplicar(v[k], sub, opaca)) for k, sub in schema.items() if k in v}
    return _folha(v, opaca)            # schema de objeto, valor escalar (ex.: ref em vez do objeto resolvido)


def filtrar(carga: Any, opaca: Callable[[str], str]) -> Any:
    if isinstance(carga, list):
        return [filtrar(x, opaca) for x in carga]
    if not isinstance(carga, dict):
        return _folha(carga, opaca)
    schema = SCHEMAS.get(carga.get("tipo", ""))
    if schema is None:                 # tipo sem schema: só o que identifica o objeto
        schema = {"ref": FOLHA, "tipo": FOLHA}
    out = _aplicar(carga, schema, opaca)
    texto = json.dumps(out, ensure_ascii=False, default=str)
    m = _EM_CLARO.search(texto)
    if m:                              # inclusive no meio de um texto livre (motivo, observação...)
        raise VazamentoNaSaida(f"referência {m.group(1)}: em claro na saída para o agente")
    return out


# ---------------------------------------------------------------- revisão do D3, ponto 12: só agregados
# Pseudônimo opaco ainda é dado pessoal (LGPD, art. 12 e 13): a referência opaca só tira o nome da pessoa, não a
# pessoa. O agente do D4 não precisa de vida nenhuma para explicar uma cobrança: precisa de contagens, valores,
# cláusulas e refs de cálculo. Então a saída para o agente perde as listas de vidas e eventos inteiras, e objetos
# do tipo pessoa ou evento não saem nem como opacos.
_SEM_VIDAS = {"total": FOLHA, "soma_pesos": FOLHA, "deslocamento": FOLHA}
SCHEMAS_AGREGADOS: dict[str, dict] = {
    **{k: v for k, v in SCHEMAS.items() if k not in ("pessoa", "evento")},
    "linha": {**SCHEMAS["linha"], "fundamentos": _SEM_VIDAS},
    "caminho": {**SCHEMAS["caminho"], "vidas": {"total": FOLHA}},
}
_PSEUDONIMO = re.compile(r"\b(?:pessoa|evento|opaca):[A-Za-z0-9_.\-]+|\bP\d{5,}\b")


class TipoNaoAgregado(PermissionError):
    pass


def _sem_pessoa(_: str) -> str:
    return "[pessoa]"


def filtrar_agregado(carga: Any) -> Any:
    """Como `filtrar`, mas sem nenhuma referência a pessoa ou evento, nem opaca. Levanta `TipoNaoAgregado` para
    objetos que só fazem sentido por pessoa (o agente não pede uma vida; pede a contagem)."""
    if isinstance(carga, list):
        return [filtrar_agregado(x) for x in carga]
    if not isinstance(carga, dict):
        return _PSEUDONIMO.sub("[pessoa]", str(carga)) if isinstance(carga, str) else carga
    tipo = carga.get("tipo", "")
    if tipo in ("pessoa", "evento"):
        raise TipoNaoAgregado(f"o agente não recebe objetos do tipo {tipo}: use as ferramentas agregadas")
    schema = SCHEMAS_AGREGADOS.get(tipo) or {"ref": FOLHA, "tipo": FOLHA}
    out = _aplicar(carga, schema, _sem_pessoa)
    out = _limpar(out)
    texto = json.dumps(out, ensure_ascii=False, default=str)
    if _PSEUDONIMO.search(texto) or _EM_CLARO.search(texto):
        raise VazamentoNaSaida("referência de pessoa ou evento na saída agregada para o agente")
    return out


def _limpar(v: Any) -> Any:
    """Tira links e campos que apontam para pessoa/evento (evento_inicio etc. viraram '[pessoa]')."""
    if isinstance(v, dict):
        return {k: _limpar(x) for k, x in v.items()
                if k not in IDS_DE_EVENTO and not (k == "links" and isinstance(x, (list, dict)) and _tem_pessoa(x))}
    if isinstance(v, list):
        return [_limpar(x) for x in v if not (isinstance(x, str) and x == "[pessoa]")]
    if isinstance(v, str):
        return _PSEUDONIMO.sub("[pessoa]", v)
    return v


def _tem_pessoa(x: Any) -> bool:
    return bool(_PSEUDONIMO.search(json.dumps(x, ensure_ascii=False, default=str)) or "[pessoa]" in json.dumps(x))
