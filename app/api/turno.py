"""Turno de conversa do agente, sem estado (D6).

Este módulo é o que roda nos dois lugares:
- na FastAPI, modo `local` (padrão): os templates e a extração de competência e números que o `Agente` usa;
- no contêiner do AgentCore Runtime, modo `aws_agentcore`: `executar_turno` classifica a mensagem, escolhe as
  ferramentas pela intenção (em código, nunca pelo LLM), chama as ferramentas pelo Gateway e devolve um RASCUNHO
  com marcadores `{f:id}`.

Ele não importa nada do Billing Core nem do banco: só vocabulário de fatos, classificador e LLM opcional. Quem
decide a ação e confere o texto que vale é a FastAPI (`api/agente.py`), com os fatos que ela mesma recalcula.
Antes do D6 os templates moravam em `api/agente.py`; foram movidos sem mudança de texto (`api.agente` reexporta).
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Callable

from billing.operacao.classificador import Classificador, normalizar, sinais_de_risco
from billing.operacao.fatos import MARCADOR, Fato, Relacao, montar, verificar
from billing.operacao.llm import MODELO_PEQUENO, ClienteLLM

MESES = {"janeiro": 1, "fevereiro": 2, "marco": 3, "março": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7,
         "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}
VERSAO_CONTRATO = 1                 # versão do formato pedido/resposta entre FastAPI e Runtime

# =====================================================================================================================
# Templates (o texto padrão; o LLM, quando houver, só reescreve o tom com os mesmos marcadores)
# =====================================================================================================================
def tpl_lote_suspeito(d: dict, fatos: dict) -> tuple[str, set[str]]:
    sin = set(d["sinais"])
    porque = []
    if "retroatividade" in sin and "retro" in fatos:
        porque.append("{f:retro} dos movimentos têm data de mais de dois meses atrás")
    if "composicao" in sin:
        porque.append("quase todos são entradas de pessoas que nunca apareceram na base de vocês")
    if "tamanho" in sin:
        porque.append("o arquivo é bem maior do que os que vocês costumam mandar")
    impacto = ("Se ele estiver certo, {f:comp} passa de {f:vidas_antes} para {f:vidas_depois} e de "
               "{f:total_antes} para {f:total_depois}")
    if "faixa" in fatos:
        impacto += ", atravessando a {f:faixa} da tabela de preço"
    txt = (f"Olá! Recebemos o arquivo {{f:lote}} com {{f:eventos}} e ele ficou em análise antes de entrar na prévia: "
           f"{'; '.join(porque) or 'ele foge do padrão dos envios anteriores'}.\n\n{impacto}.\n\n"
           "Enquanto não confirmarmos, ele não entra no valor confirmado. O arquivo está correto, ou foi enviado por "
           "engano? A prévia fecha em {f:janela}.")
    return txt, {"lote", "vidas_antes", "vidas_depois", "total_antes", "total_depois"}


def tpl_explicacao(d: dict, fatos: dict) -> tuple[str, set[str]]:
    partes = ["A nota {f:nota} de {f:comp} cobrou {f:cobradas}, contadas em {f:contagem_em}, que é a foto do dia "
              "de apuração do contrato ({f:clausula})."]
    if "cliente" in fatos:
        if d.get("diferenca_explicada"):
            partes.append("A sua contagem de {f:cliente} é posterior a essa foto, e a diferença de {f:dif_vidas} são "
                          "saídas que chegaram para nós depois da contagem:")
        else:
            partes.append("A sua contagem de {f:cliente} não bate só com as saídas comunicadas depois da foto; "
                          "vou pedir para a operação olhar com você. O que conseguimos explicar:")
    else:
        partes.append("Depois da foto chegaram saídas que mudam a contagem:")
    itens = []
    if d["comunicadas_depois_da_contagem"]["saidas_antes_do_corte"]:
        itens.append("- {f:antes} saíram antes de {f:corte}, mas foram comunicadas depois da contagem. Com o que se "
                     "sabe hoje, a contagem correta seria {f:regra_hoje} ({f:valor_hoje} em vez de {f:valor_cobrado}).")
    if d["comunicadas_depois_da_contagem"]["saidas_no_dia_do_corte"]:
        itens.append("- {f:no_dia} saíram no próprio dia {f:corte}. O contrato não diz se quem sai no dia conta; "
                     "hoje contamos como ativas, e essa convenção ainda está em aberto com a Medipreço.")
    if d["comunicadas_depois_da_contagem"]["saidas_depois_do_corte"]:
        itens.append("- {f:depois} saíram depois de {f:corte} e foram cobradas corretamente pelo contrato.")
    txt = "\n".join([" ".join(partes), *itens])
    if d["comunicadas_depois_da_contagem"]["saidas_antes_do_corte"]:
        txt += ("\n\nA diferença de {f:dif_valor} é um ajuste possível, que a operação avalia. Se quiser, abra uma "
                "contestação por aqui e eu encaminho com essa memória de cálculo.")
    return txt, {"cobradas", "contagem_em", "regra_hoje", "valor_cobrado"}


TEMPLATES_FIXOS = {
    "envio_errado_recebido": ("Obrigado por avisar. Preparei o pedido para desconsiderar o arquivo {f:lote}; ele "
                              "precisa ser aprovado por duas pessoas da Medipreço. Até lá ele continua fora do valor "
                              "confirmado, que hoje é {f:total_antes}.", {"lote"}),
    "lote_confirmado_recebido": ("Obrigado pela confirmação. A operação da Medipreço vai revisar e liberar o arquivo "
                                 "{f:lote}; quando isso acontecer, o valor confirmado passa a considerar esses "
                                 "movimentos.", {"lote"}),
    "lote_anulado": ("Depois da aprovação de duas pessoas da Medipreço, o arquivo {f:lote} foi desconsiderado. O "
                     "valor confirmado de {f:comp} continua {f:total_antes}, e a projeção que considerava o arquivo "
                     "deixou de existir.", {"lote", "total_antes"}),
    "previa_atual": ("Hoje o valor confirmado de {f:comp} é {f:total}, com {f:vidas}. O fechamento abre em {f:janela}. "
                     "Se a dúvida for sobre outra coisa, uma pessoa da operação pode ajudar por aqui.",
                     {"comp", "total"}),
    "proposta_rejeitada": ("A Medipreço revisou o pedido sobre o arquivo {f:lote} e uma pessoa da operação vai falar "
                           "com você para combinar o próximo passo.", {"lote"}),
    "lembrete_lote": ("Passando para lembrar: o arquivo {f:lote} continua em análise e fora do valor confirmado. "
                      "Ele está correto, ou foi enviado por engano? A prévia fecha em {f:janela}.", {"lote", "janela"}),
    "handoff": ("Recebi sua mensagem e encaminhei para uma pessoa da operação da Medipreço, que responde por aqui.",
                set()),
    "handoff_saude": ("Recebi sua mensagem e encaminhei para uma pessoa da operação da Medipreço. Por cuidado com "
                      "dados de saúde, não guardei o trecho que parecia falar disso; se precisar, ela pede de novo.",
                      set()),
    "contestacao_recebida": ("Recebi sua discordância e encaminhei para a operação da Medipreço, com a memória de "
                             "cálculo da competência. Ela responde por aqui.", set()),
    "previa_pre_fechamento": ("Faltam poucos dias para fechar {f:comp}: o fechamento abre em {f:janela}. Hoje o valor "
                              "confirmado é {f:total}, com {f:vidas}.", {"comp", "janela", "total"}),
}

SISTEMA_REDATOR = (
    "Você reescreve, em português do Brasil e em tom cordial e direto, uma mensagem da Medipreço para o RH de uma "
    "empresa cliente. Regras: use somente os marcadores {f:id} já presentes para qualquer número, data, valor, "
    "mês, nota ou lote; não escreva algarismos nem nomes de meses fora deles; não prometa estorno, desconto, "
    "anulação, correção ou aprovação; não cite pessoas nem outras empresas. A unidade já vem dentro do marcador: "
    "não escreva vidas, reais, R$ ou % junto dele. Mantenha cada marcador descrito com o mesmo sentido do rascunho "
    "(quem contou, se é cobrado, confirmado, projeção ou contagem pela regra de hoje; saída antes, no dia ou depois "
    "do corte) e não ligue números por diferença além do que o rascunho já liga. Responda só com o texto reescrito.")


# =====================================================================================================================
# Texto da mensagem: competência e números citados
# =====================================================================================================================
def competencia_no_texto(texto: str, agora: datetime) -> str | None:
    n = normalizar(texto)
    m = re.search(r"\b(0?[1-9]|1[0-2])/(20\d\d)\b", n)
    if m:
        return f"{m.group(2)}-{int(m.group(1)):02d}"
    iso = re.search(r"\b(20\d\d)-(0[1-9]|1[0-2])\b", n)
    if iso:
        return iso.group()
    if re.search(r"\b(mes|competencia) (passad[oa]|anterior)\b", n):
        anterior = agora.replace(day=1) - timedelta(days=1)
        return anterior.strftime("%Y-%m")
    for nome, mes in MESES.items():
        if m := re.search(rf"\b{nome}\b(?:\s+(?:de\s+)?(20\d\d))?", n):
            a = agora.year if mes <= agora.month else agora.year - 1
            return f"{m.group(1) or a}-{mes:02d}"
    return None


def numeros_no_texto(texto: str) -> list[int]:
    """Contagens citadas pelo RH (ex.: "718", "1.200"); anos não contam."""
    texto = re.sub(r"\bnf[ -]?\d+\b|\b\d{1,4}[-/]\d{1,4}\b", "", texto, flags=re.I)
    return [int(x.replace(".", "")) for x in re.findall(r"\b\d{1,3}(?:\.\d{3})+\b|\b\d{2,6}\b", texto)
            if not re.fullmatch(r"20\d\d", x)]


# =====================================================================================================================
# Fatos em JSON (o que trafega pelo Gateway e volta do Runtime)
# =====================================================================================================================
def fato_json(f: Fato) -> dict:
    v = f.valor
    return {"id": f.id, "conceito": f.conceito, "valor": str(v) if isinstance(v, Decimal) else v,
            "tipo_valor": "decimal" if isinstance(v, Decimal) else type(v).__name__, "unidade": f.unidade,
            "org_id": f.org_id, "fonte": f.fonte, "competencia": f.competencia}


def fato_de_json(d: dict) -> Fato:
    v = d["valor"]
    v = Decimal(v) if d.get("tipo_valor") == "decimal" else v
    return Fato(d["id"], d["conceito"], v, d["unidade"], d["org_id"], d["fonte"], d.get("competencia"))


def relacao_json(r: Relacao) -> dict:
    return {"nome": r.nome, "resultado": r.resultado, "termos": [[t, s] for t, s in r.termos]}


def relacao_de_json(d: dict) -> Relacao:
    return Relacao(d["nome"], d["resultado"], tuple((t, int(s)) for t, s in d["termos"]))


def saida_json(dados: dict, fatos: dict[str, Fato], relacoes: tuple[Relacao, ...] = ()) -> dict:
    return {"dados": json.loads(json.dumps(dados, default=str, ensure_ascii=False)),
            "fatos": [fato_json(f) for f in fatos.values()], "relacoes": [relacao_json(r) for r in relacoes]}


# =====================================================================================================================
# O turno no Runtime
# =====================================================================================================================
class FerramentaNaoEncontrada(LookupError):
    """A ferramenta respondeu 404 (ex.: competência sem nota). O turno segue pelo caminho alternativo."""


Ferramenta = Callable[[str, dict], dict]     # (nome, argumentos sem bilhete) -> {"dados", "fatos", "relacoes"}


CONSULTAS = {"consultar_previa": "previa", "consultar_pendencias": "pendencias",
             "consultar_arquivo": "status_lote", "duvida_cobranca": "explicar_contagem"}


def consultar(intencao, texto, agora, chamar, lote_conversa=None):
    """Mesma seleção no Runtime e na reconferência local. Os argumentos vêm da pergunta e da conversa."""
    nome = CONSULTAS[intencao]
    args = {}
    comp = competencia_no_texto(texto, agora)
    nota = re.search(r"\bnf[ -]?(\d+)\b", texto, re.I)
    previa = None
    if nome == "previa" and comp and not nota:
        previa = chamar("previa", {})
        if previa["dados"]["contratos"][0]["competencia"] != comp:
            nome = "explicar_contagem"
    if nome == "previa" and nota:
        nome = "explicar_contagem"
    if nome == "explicar_contagem":
        if nota:
            args["nota_id"] = "NF-" + nota.group(1)
        if comp:
            args["competencia"] = comp
    if nome == "status_lote":
        lote = re.search(r"\bLT-[\w-]+", texto, re.I)
        lid = lote.group().upper() if lote else lote_conversa
        if lid:
            args["lote_id"] = lid
    try:
        s = previa if nome == "previa" and previa is not None else chamar(nome, args)
    except FerramentaNaoEncontrada:
        txt = ("Não encontrei essa nota na sua empresa. Confira o número e a competência." if nome == "explicar_contagem"
               else "Não encontrei arquivo para essa consulta na sua empresa.")
        return nome, args, {}, {}, (), txt, set()
    d = s["dados"]
    if nome == "explicar_contagem" and "vidas_cobradas" in d:
        cliente = next((n for n in numeros_no_texto(texto) if n != d["vidas_cobradas"]), None)
        args = {**args, "competencia": d["competencia"], "contagem_cliente": cliente}
        if cliente is not None:
            s = chamar(nome, args)
            d = s["dados"]
    fatos = {f["id"]: fato_de_json(f) for f in s["fatos"]}
    relacoes = tuple(relacao_de_json(r) for r in s.get("relacoes", []))
    if nome == "previa":
        txt, obrig = TEMPLATES_FIXOS["previa_atual"]
        if "proj" in fatos:
            txt += " Com o arquivo em análise, a projeção é {f:proj}."
    elif nome == "pendencias":
        txt = ("O fechamento está livre de pendências bloqueantes." if not any(f.valor for f in fatos.values())
               else "Pendências que impedem o fechamento. Lotes em quarentena: {f:lote_suspeito}. "
                    "Contestações abertas: {f:contestacao}.")
        obrig = set(MARCADOR.findall(txt))
    elif nome == "status_lote":
        status = {"suspeito": "em análise, fora do valor confirmado", "aceito": "aceito", "anulado": "desconsiderado",
                  "rejeitado": "rejeitado", "parcialmente_aceito": "parcialmente aceito", "confirmado": "confirmado e incluído na prévia",
                  "recebido": "recebido", "validando": "em validação"}
        txt = ("O arquivo " if args else "O último arquivo recebido, ") + "{f:lote}, está " + status[d["situacao"]] + "."
        obrig = {"lote"}
    elif d.get("pedir_nota"):
        txt, obrig = "Há mais de uma nota nessa competência. Qual é o número da NF?", set()
    elif d.get("historica"):
        txt = "Nota {f:nota}, de {f:comp}. Valor cobrado: {f:valor_cobrado}. Apuração no corte: {f:valor_corte}."
        if "no_corte" in fatos:
            txt += " A mensalidade incluiu {f:cobradas}. No corte do contrato eram {f:no_corte}."
            if "unitario" in fatos:
                txt += " Preço por unidade: {f:unitario}."
        for k, rotulo in (("execucao", "Erro de execução"), ("na_emissao", "Saldo na emissão"),
                          ("na_extracao", "Saldo com os dados da extração")):
            valor = fatos[k].valor
            txt += " " + rotulo + ": {f:" + k + "}" + (" (a mais na nota)." if valor > 0 else
                                                        " (a menos na nota)." if valor < 0 else ".")
        if fatos["execucao"].valor != 0:
            txt += " O erro de execução compara a nota com a reprodução da contagem original. Os outros saldos incorporam as informações disponíveis em cada data."
        obrig = set(MARCADOR.findall(txt))
    else:
        txt, obrig = tpl_explicacao(d, fatos)
    return nome, args, d, fatos, relacoes, txt, obrig


def executar_turno(pedido: dict, ferramenta: Ferramenta, llm: ClienteLLM | None = None) -> dict:
    """Classifica, escolhe ferramentas em código, busca os fatos e redige um rascunho. Não decide ação nenhuma.

    `pedido`: {"versao", "org", "conversa", "texto", "agora", "workflow", "personalizar"}.
    Devolve {"versao", "classificacao", "ferramentas", "rascunho", "llm", "latencia_ms"}; o rascunho só existe para
    a intenção duvida_cobranca (W10), que é o único caminho em que o texto depende de fatos buscados agora.
    """
    t0 = time.perf_counter()
    org, texto = pedido["org"], pedido["texto"]
    agora = datetime.fromisoformat(pedido["agora"])
    risco = sinais_de_risco(texto)
    # dado de saúde não vai para LLM nenhum (a FastAPI nem manda; aqui é a segunda trava)
    c, tentativas = Classificador(llm=None if risco["dado_saude"] else llm).classificar(texto)
    usos_llm = []
    for metodo, lat, res, erro in tentativas:
        if not metodo.startswith("llm:"):
            continue
        medicao = res.resposta_llm.metricas() if res else {
            "modelo": metodo.removeprefix("llm:"), "latencia_ms": round(lat, 3),
            "tokens_entrada": None, "tokens_saida": None, "custo_usd": None}
        usos_llm.append({"uso": "classificacao", **medicao, "ok": res is not None, "erro": erro})
    chamadas: list[dict] = []

    def chamar(nome: str, args: dict) -> dict:
        t = time.perf_counter()
        try:
            out = ferramenta(nome, args)
        except FerramentaNaoEncontrada:
            chamadas.append({"nome": nome, "entrada": args, "ok": False, "erro": "nao_encontrada",
                             "latencia_ms": round((time.perf_counter() - t) * 1000, 3)})
            raise
        chamadas.append({"nome": nome, "entrada": args, "ok": True,
                         "latencia_ms": round((time.perf_counter() - t) * 1000, 3)})
        return out

    rascunho = None
    livre = not (c.flags.get("injecao") or c.flags.get("ambigua") or c.flags.get("dado_saude"))
    if livre and c.intencao in CONSULTAS:
        nome, entrada, dados, fatos, relacoes, txt, obrig = consultar(
            c.intencao, texto, agora, chamar, pedido.get("lote_conversa"))
        chave = "explicacao" if nome == "explicar_contagem" else nome
        personalizar = pedido.get("personalizar") and "vidas_cobradas" in dados
        rascunho = _rascunho(org, chave, entrada, txt, obrig, fatos, relacoes, llm if personalizar else None, usos_llm)
        rascunho["motivo"] = ("consulta_deterministica" if "vidas_cobradas" not in dados else
                              "personalizacao_desligada" if not personalizar else "sem_cliente" if llm is None else
                              "falha_llm" if not usos_llm[-1]["ok"] else
                              "aceito" if rascunho["metodo"] != "template" else "reprovado")
    return {"versao": VERSAO_CONTRATO,
            "classificacao": {"intencao": c.intencao, "confianca": c.confianca, "metodo": c.metodo,
                              "flags": {k: bool(v) for k, v in c.flags.items()}},
            "ferramentas": chamadas, "rascunho": rascunho, "llm": usos_llm,
            "latencia_ms": round((time.perf_counter() - t0) * 1000, 3)}


def _rascunho(org, chave, entrada, txt, obrig, fatos, relacoes, llm, usos_llm):
    texto_final, metodo, verificado = txt, "template", None
    if llm is not None:
        fatos_llm = {k: {"conceito": v.conceito, "como_aparece": montar(f"{{f:{k}}}", fatos)} for k, v in fatos.items() if k in MARCADOR.findall(txt)}
        t = time.perf_counter()
        try:
            r = llm.completar(SISTEMA_REDATOR, json.dumps({"fatos": fatos_llm, "rascunho": txt}, ensure_ascii=False),
                              MODELO_PEQUENO, max_tokens=500)
            usos_llm.append({"uso": "redacao", **r.metricas(), "ok": True})
            v = verificar(r.texto, fatos, org, obrigatorios=obrig, relacoes=relacoes)
            verificado = {"ok": v.ok, "motivos": v.motivos}
            if v.ok:                       # o Runtime confere para não mandar lixo; a conferência que vale é a da FastAPI
                texto_final, metodo = r.texto, f"llm:{r.modelo}"
        except Exception as ex:            # noqa: BLE001  LLM fora do ar ou recusando: fica o template
            usos_llm.append({"uso": "redacao", "modelo": getattr(llm, "modelo_bedrock", MODELO_PEQUENO),
                             "tokens_entrada": None, "tokens_saida": None,
                             "custo_usd": None, "latencia_ms": round((time.perf_counter() - t) * 1000, 3), "ok": False,
                             "erro": type(ex).__name__})
    return {"chave": chave, "entrada": entrada, "texto": texto_final, "metodo": metodo,
            "verificacao_no_runtime": verificado}


