"use client";

import { Icone, Marca } from "@/components/Marca";
import { Botao, Erro, useAcao, useCarga } from "@/components/ui";
import { api, type Usuario } from "@/lib/api";
import { entrarNaConta } from "@/lib/sessao";
import "./entrada.css";

const beneficios = [
  { nome: "Cobrança precisa", detalhe: "Regras contratuais e cálculos automatizados", icone: "calculadora" },
  { nome: "Processo auditável", detalhe: "Memória de cálculo e trilha completa", icone: "camadas" },
  { nome: "Assistente inteligente", detalhe: "Respostas com a origem de cada número", icone: "brilho" },
] as const;

export default function Login() {
  const carga = useCarga(() => api<Usuario[]>("/api/usuarios-demo"), []);
  const entrada = useAcao();
  const contasRH = carga.dados?.filter((u) => !u.interno && u.papeis.includes("rh"));
  const inicial = contasRH?.find((u) => u.org_id === "ORG-DELTA") ?? contasRH?.[0];

  return <main className="entrada">
    <section className="entrada-apresentacao" aria-label="Billing Intelligence">
      <div className="entrada-marca"><Marca /></div>
      <div className="entrada-titulo">
        <h1>Billing Intelligence</h1>
        <p>Do contrato à nota paga, com simplicidade, controle e auditoria.</p>
      </div>
      <ul className="entrada-beneficios">
        {beneficios.map(({ nome, detalhe, icone }) => <li key={nome}>
          <span className="entrada-icone"><Icone nome={icone} tamanho={28} /></span>
          <div><strong>{nome}</strong><span>{detalhe}</span></div>
        </li>)}
      </ul>
    </section>
    <section className="entrada-acesso" aria-labelledby="titulo-acesso">
      <div className="entrada-cartao">
        <span className="entrada-chave"><Icone nome="chave" tamanho={29} /></span>
        <h2 id="titulo-acesso">Acesse o Portal Medipreço</h2>
        <p>Entre para acompanhar seus benefícios e sua cobrança.</p>
        <div className="entrada-conta">
          <Icone nome="cliente" tamanho={25} />
          <div><span>Conta inicial da demonstração</span><strong>{inicial?.nome ?? (carga.carregando ? "Carregando…" : "Indisponível")}</strong></div>
        </div>
        {carga.erro && <Erro texto={carga.erro} tentar={carga.recarregar} />}
        {entrada.erro && <Erro texto={entrada.erro} />}
        {carga.dados && !inicial && <p role="status">Nenhuma conta de RH disponível para iniciar a demonstração.</p>}
        <Botao primario rodando={entrada.rodando} desabilitado={!inicial}
          onClick={() => { if (inicial) void entrada.rodar(() => entrarNaConta(inicial)); }}>Entrar</Botao>
        <p className="entrada-ajuda"><Icone nome="trocar" tamanho={18} />Depois de entrar, use o menu de perfil para trocar de conta.</p>
      </div>
    </section>
  </main>;
}
