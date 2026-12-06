"""D6: a infraestrutura (infra/cloudformation) bate com o código. Sem AWS: só lê os modelos.

O que se confere: o OpenAPI que vai inline no GatewayTarget é exatamente o que o código gera; a política Cedar
permite as mesmas 4 ferramentas que o executor aceita, e só ao papel do Runtime; o Runtime recebe as variáveis
que o contêiner lê; a API publicada recebe todos os segredos que o código exige em produção e liga o portão.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from api.executor_agente import FERRAMENTAS_REMOTAS
from api.ferramentas_http import CABECALHO_CHAVE, openapi_ferramentas

APP = Path(__file__).resolve().parents[1]
CFN = APP.parent / "infra" / "cloudformation"


class _Tag:
    def __init__(self, tag: str, valor):
        self.tag, self.valor = tag, valor


class _Carregador(yaml.SafeLoader):
    pass


def _qualquer_tag(loader, sufixo, no):
    if isinstance(no, yaml.ScalarNode):
        v = loader.construct_scalar(no)
    elif isinstance(no, yaml.SequenceNode):
        v = loader.construct_sequence(no, deep=True)
    else:
        v = loader.construct_mapping(no, deep=True)
    return _Tag(sufixo, v)


_Carregador.add_multi_constructor("!", _qualquer_tag)


def modelo(nome: str) -> dict:
    return yaml.load((CFN / nome).read_text(encoding="utf-8"), Loader=_Carregador)


def recursos(nome: str, tipo: str) -> list[dict]:
    return [r for r in modelo(nome)["Resources"].values() if r["Type"] == tipo]


def test_openapi_inline_do_gateway_e_o_do_codigo():
    alvo, = recursos("agentcore.yaml", "AWS::BedrockAgentCore::GatewayTarget")
    payload = alvo["Properties"]["TargetConfiguration"]["Mcp"]["OpenApiSchema"]["InlinePayload"]
    assert payload.tag == "Sub"
    assert json.loads(payload.valor) == openapi_ferramentas("${ApiPublicUrl}")
    cred = alvo["Properties"]["CredentialProviderConfigurations"][0]["CredentialProvider"]["ApiKeyCredentialProvider"]
    assert cred["CredentialParameterName"] == CABECALHO_CHAVE and cred["CredentialLocation"] == "HEADER"
    assert alvo["Properties"]["Name"] == "medipreco"                        # prefixo medipreco___<op>


def test_politica_cedar_permite_so_as_ferramentas_do_executor_ao_papel_do_runtime():
    pol, = recursos("agentcore.yaml", "AWS::BedrockAgentCore::Policy")
    cedar = pol["Properties"]["Definition"]["Cedar"]["Statement"].valor
    assert set(re.findall(r'AgentCore::Action::"medipreco___(\w+)"', cedar)) == FERRAMENTAS_REMOTAS
    assert "forbid" not in cedar and cedar.strip().startswith("permit(")
    assert 'principal == AgentCore::IamEntity::"arn:aws:sts::${AWS::AccountId}:assumed-role/${PapelRuntime}"' in cedar
    assert 'resource == AgentCore::Gateway::"${Gateway.GatewayArn}"' in cedar
    papel = modelo("agentcore.yaml")["Resources"]["PapelRuntime"]["Properties"]
    assert papel["RoleName"] == "medipreco-agentcore-runtime"


def test_gateway_exige_iam_e_runtime_le_as_variaveis_do_conteiner():
    gw, = recursos("agentcore.yaml", "AWS::BedrockAgentCore::Gateway")
    assert gw["Properties"]["AuthorizerType"] == "AWS_IAM"
    rt, = recursos("agentcore.yaml", "AWS::BedrockAgentCore::Runtime")
    env = rt["Properties"]["EnvironmentVariables"]
    lidas = set(re.findall(r'"(MEDIPRECO_[A-Z_]+)"', (APP / "agentcore" / "gateway.py").read_text()))
    assert {"MEDIPRECO_GATEWAY_URL", "MEDIPRECO_GATEWAY_ALVO"} <= lidas <= set(env) | {"MEDIPRECO_GATEWAY_AUTH"}
    assert env["MEDIPRECO_AMBIENTE"] == "producao"
    assert rt["Properties"]["NetworkConfiguration"]["NetworkMode"] == "PUBLIC"
    assert rt["Properties"]["ProtocolConfiguration"] == "HTTP"


def test_api_publicada_recebe_todos_os_segredos_e_o_portao():
    srv, = recursos("api.yaml", "AWS::Lightsail::Container")
    implantacao = srv["Properties"]["ContainerServiceDeployment"].valor[1]
    env = {e["Variable"]: e["Value"] for e in implantacao["Containers"][0]["Environment"]}
    codigo = "\n".join(p.read_text() for p in (APP / "api").glob("*.py")) + \
        "\n".join(p.read_text() for p in (APP / "billing").rglob("*.py"))
    segredos = {f"MEDIPRECO_{n.upper()}" for n in re.findall(r'segredo\("(\w+)"\)', codigo)}
    assert segredos and segredos <= set(env), segredos - set(env)
    for v in ("MEDIPRECO_CHAVE_FERRAMENTAS", "MEDIPRECO_PORTAO_SENHA", "MEDIPRECO_AGENTCORE_RUNTIME_ARN"):
        assert v in env
    assert env["MEDIPRECO_MODO_AGENTE"] == "aws_agentcore"
    assert "MEDIPRECO_AGENTCORE_URL" not in env                      # atalho de teste de contrato, nunca na nuvem
    assert implantacao["PublicEndpoint"]["HealthCheckConfig"]["Path"] == "/api/saude"
