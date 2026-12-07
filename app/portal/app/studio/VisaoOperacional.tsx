"use client";

import { useState } from "react";
import { Icone } from "@/components/Marca";
import { Estado, useCarga } from "@/components/ui";
import { api, brl, data, dataHora } from "@/lib/api";
import type { Ajuste, Atividade, Divergencia, Fechamento, Janela, Metricas, Operacao, Pendencia, Usuario } from "@/lib/tipos";

export type AbaStudio = "visao" | "fila" | "operacoes" | "conversas" | "fechamentos" | "faturas" | "ajustes" | "conciliacao" | "simulador" | "agente";
type Props = {
  usuario: Usuario; filtro: string;
  ir: (aba: AbaStudio, org?: string) => void; abrir: (ref: string) => void;
};
const categorias = ["Todos", "Bloqueios", "Aprovações", "Revisões"] as const;
type Categoria = (typeof categorias)[number];
type Item = {
  org: string; titulo: string; detalhe: string; categoria: Exclude<Categoria, "Todos">;
  situacao: string; destino: AbaStudio; valor?: string; ref?: string; id: string;
};

function Indicador({ nome, valor, detalhe, icone, tom }: { nome: string; valor: string; detalhe: string; icone: string; tom: string }) {
  return <div className={'studio-indicador ' + tom}>
    <Icone nome={icone} tamanho={25} />
    <div><span>{nome}</span><strong>{valor}</strong><small>{detalhe}</small></div>
  </div>;
}

async function carregarTrabalho() {
  const pendencias = await api<Pendencia[]>("/api/pendencias");
  const operacoes = await api<Operacao[]>("/api/studio/operacoes");
  const ajustes = await api<Ajuste[]>("/api/studio/ajustes");
  const fechamentos = await api<Fechamento[]>("/api/studio/fechamentos");
  const abertas = await api<Atividade[]>("/api/atividades");
  const concluidas = await api<Atividade[]>("/api/atividades?status=concluida");
  return { pendencias, operacoes, ajustes, fechamentos, atividades: [...abertas, ...concluidas] };
}

function filaDeTrabalho(t: Awaited<ReturnType<typeof carregarTrabalho>>, empresas: Usuario["orgs"], conciliacao: Record<string, Divergencia[]>) {
  const itens: Item[] = [];
  for (const org of empresas) {
    for (const p of t.pendencias.filter((p) => p.org_id === org.org_id)) {
      const bloqueio = p.tipo === "lote_suspeito" || p.tipo === "contestacao";
      itens.push({ org: org.org_id, id: p.id, titulo: p.titulo, detalhe: p.detalhe, categoria: bloqueio ? "Bloqueios" : "Revisões",
        situacao: bloqueio ? "Bloqueante" : "Pendente", destino: "fila" });
    }
    for (const o of t.operacoes.filter((o) => o.org_id === org.org_id && ["proposta", "solicitada"].includes(o.status))) {
      itens.push({ org: org.org_id, id: o.id, titulo: o.tipo === "anular_lote" ? "Anulação de arquivo" : o.tipo.replaceAll("_", " "),
        detalhe: o.motivo, categoria: o.status === "solicitada" ? "Aprovações" : "Revisões",
        situacao: o.status === "solicitada" ? "Aguardando aprovação" : "Proposta", destino: "operacoes" });
    }
    for (const a of t.ajustes.filter((a) => org.contratos.includes(a.contrato_id) && a.status === "proposto")) {
      itens.push({ org: org.org_id, id: a.id, titulo: "Ajuste de cobrança", detalhe: a.motivo, valor: a.valor,
        categoria: "Aprovações", situacao: "Aguardando aprovação", destino: "ajustes" });
    }
    for (const f of t.fechamentos.filter((f) => org.contratos.includes(f.contrato_id) && f.status === "proposto")) {
      itens.push({ org: org.org_id, id: f.id, titulo: "Fechamento do ciclo", detalhe: f.competencia.split("-").reverse().join("/"),
        valor: f.total, categoria: "Aprovações", situacao: "Aguardando aprovação", destino: "fechamentos" });
    }
    const linhas = conciliacao[org.org_id] ?? [];
    let temErroObjetivo = false;
    for (const d of linhas) {
      const execucao = d.componentes.find((c) => c.nome === "E_exec" && c.objetivo && Number(c.valor) !== 0);
      if (!execucao) continue;
      temErroObjetivo = true;
      itens.push({ org: org.org_id, id: d.ref, titulo: d.nota_id,
        detalhe: Number(execucao.valor) < 0 ? "Erro de execução · cobrado a mais" : "Erro de execução · cobrado a menos",
        valor: execucao.valor.replace(/^-/, ""), categoria: "Revisões", situacao: "Histórico", ref: d.ref, destino: "conciliacao" });
    }
    if (!temErroObjetivo) {
      const recente = linhas.filter((d) => Number(d.diferenca_hoje) !== 0)
        .sort((a, b) => b.competencia.localeCompare(a.competencia) || Math.abs(Number(b.diferenca_hoje)) - Math.abs(Number(a.diferenca_hoje)))[0];
      if (recente) itens.push({ org: org.org_id, id: recente.ref, titulo: recente.nota_id,
        detalhe: "Saldo da linha na extração · " + recente.competencia.split("-").reverse().join("/"),
        valor: recente.diferenca_hoje, categoria: "Revisões", situacao: "Histórico", ref: recente.ref, destino: "conciliacao" });
    }
  }
  return itens.sort((a, b) => categorias.indexOf(a.categoria) - categorias.indexOf(b.categoria)
    || Number(Boolean(a.ref)) - Number(Boolean(b.ref)));
}

export function VisaoOperacional({ usuario, filtro, ir, abrir }: Props) {
  const trabalho = useCarga(carregarTrabalho, [usuario.usuario_id]);
  const historico = useCarga(() => api<Record<string, Divergencia[]>>("/api/studio/conciliacao"), [usuario.usuario_id]);
  const metricas = useCarga(() => api<Metricas>("/api/studio/agente/metricas"), [usuario.usuario_id]);
  const competencia = usuario.hoje?.slice(0, 7);
  const janelas = useCarga(async () => {
    const resultados: {org: Usuario["orgs"][number]; janela: Janela}[] = [];
    if (competencia) {
      for (const org of usuario.orgs) {
        for (const contrato of org.contratos) {
          const janela = await api<Janela>('/api/studio/fechamentos/janela/' + contrato + '/' + competencia);
          resultados.push({org, janela});
        }
      }
    }
    return resultados;
  }, [usuario, competencia]);
  const [categoria, setCategoria] = useState<Categoria>("Todos");
  const [expandida, setExpandida] = useState(false);
  const [maisAtividade, setMaisAtividade] = useState(false);
  const empresas = usuario.orgs.filter((o) => !filtro || o.org_id === filtro);
  const nome = (id: string) => empresas.find((o) => o.org_id === id)?.nome || id;
  const dados = trabalho.dados;
  const itens = dados ? filaDeTrabalho(dados, empresas, historico.dados ?? {}) : [];
  const visiveis = itens.filter((i) => categoria === "Todos" || i.categoria === categoria);
  const pendencias = (dados?.pendencias ?? []).filter((p) => !filtro || p.org_id === filtro);
  const m = metricas.dados;
  const falhas = m?.por_tipo.reduce((total, tipo) => total + tipo.falhas, 0) ?? 0;
  const sucesso = m?.chamadas ? ((m.chamadas - falhas) / m.chamadas).toLocaleString("pt-BR", { style: "percent", maximumFractionDigits: 1 }) : "—";
  const recentes = (dados?.atividades ?? []).filter((a) => !filtro || a.org_id === filtro)
    .sort((a, b) => (b.concluida_em ?? b.criada_em).localeCompare(a.concluida_em ?? a.criada_em));

  return <div className="studio-visao">
    <div className="studio-indicadores">
      <Indicador icone="alerta" tom="coral" nome="Pendências bloqueantes" valor={dados ? String(itens.filter((i) => i.categoria === "Bloqueios").length) : "—"} detalhe="Impedem o fechamento do ciclo" />
      <Indicador icone="check" tom="menta" nome="Aguardando aprovação" valor={dados ? String(itens.filter((i) => i.categoria === "Aprovações").length) : "—"} detalhe="Operações, ajustes e fechamentos" />
      <Indicador icone="pasta" tom="ambar" nome="Arquivos em quarentena" valor={dados ? String(pendencias.filter((p) => p.tipo === "lote_suspeito").length) : "—"} detalhe="Aguardando confirmação" />
      <Indicador icone="brilho" tom="aqua" nome="Sucesso das chamadas" valor={sucesso} detalhe="Histórico de toda a carteira" />
    </div>
    <div className="studio-dupla">
      <section className="studio-painel studio-fila">
        <header><Icone nome="lista" tamanho={26}/><div><h2>Fila de trabalho</h2><p>Bloqueios, aprovações e diferenças de cobrança</p></div></header>
        <div className="studio-filtros" aria-label="Filtrar fila de trabalho">{categorias.map((c) => <button key={c}
          aria-pressed={c === categoria} onClick={() => { setCategoria(c); setExpandida(false); }}>{c}</button>)}</div>
        <Estado c={trabalho}>{() => <>
          {visiveis.length ? <div className="studio-rolagem"><table className="studio-tabela">
            <thead><tr><th>Cliente</th><th>Assunto</th><th>Valor de referência</th><th>Situação</th><th><span className="studio-sr">Ação</span></th></tr></thead>
            <tbody>{visiveis.slice(0, expandida ? undefined : 5).map((i) => <tr key={i.id}>
              <td>{nome(i.org)}</td><td><strong>{i.titulo}</strong><small>{i.detalhe}</small></td>
              <td>{brl(i.valor)}</td><td><span className={'studio-status ' + (i.categoria === "Bloqueios" ? "coral" : i.categoria === "Aprovações" ? "ambar" : "")}>{i.situacao}</span></td>
              <td><button className="studio-revisar" aria-label={'Revisar ' + i.titulo + ' de ' + nome(i.org)}
                onClick={() => i.ref ? abrir(i.ref) : ir(i.destino, i.org)}>Revisar</button></td>
            </tr>)}</tbody>
          </table></div> : historico.dados || categoria === "Bloqueios" || categoria === "Aprovações" ? <p className="studio-vazio">Nenhum item neste filtro.</p> : null}
          {(categoria === "Todos" || categoria === "Revisões") && <Estado c={historico}>{() => null}</Estado>}
          {visiveis.length > 5 && <button className="studio-link" onClick={() => setExpandida(!expandida)}>{expandida ? "Ver menos" : 'Ver todos os ' + visiveis.length + ' itens'}</button>}
        </>}</Estado>
      </section>
      <section className="studio-painel"><header><Icone nome="relogio" tamanho={24}/><h2>Atividade recente</h2></header>
        <Estado c={trabalho}>{() => recentes.length ? <>
          <ul className="studio-eventos">{recentes.slice(0, maisAtividade ? undefined : 4).map((a) => <li key={a.id}>
            <Icone nome={a.concluida_em ? "check" : "relogio"} tamanho={17}/>
            <div><strong>{a.titulo}</strong><small>{nome(a.org_id)} · {a.concluida_em ? "Concluída" : "Aberta"}</small>
            <small>{dataHora(a.concluida_em ?? a.criada_em)}</small></div>
          </li>)}</ul>
          {recentes.length > 4 && <button className="studio-link" onClick={() => setMaisAtividade(!maisAtividade)}>{maisAtividade ? "Ver menos" : "Ver todas as atividades"}</button>}
        </> : <p className="studio-vazio">Nenhuma atividade registrada para este perfil nas empresas selecionadas.</p>}</Estado>
      </section>
    </div>
    <div className="studio-dupla studio-inferior">
      <section className="studio-painel"><header><Icone nome="monitor" tamanho={26}/><div><h2>Monitoramento do agente</h2><p>Histórico de todas as empresas que você atende</p></div></header>
        <Estado c={metricas}>{(x) => <div className="studio-medidas">
          {[["conversa", "Chamadas", x.chamadas], ["brilho", "Com LLM", x.llm_chamadas], ["alerta", "Falhas", falhas],
            ["financeiro", "Custo estimado", x.custo_total_usd === null ? "Indisponível" : Number(x.custo_total_usd).toLocaleString("pt-BR", {style: "currency", currency: "USD", maximumFractionDigits: 6})]]
            .map(([icone, rotulo, valor]) => <div key={rotulo}><span><Icone nome={String(icone)} tamanho={17}/>{rotulo}</span><strong>{valor}</strong></div>)}
        </div>}</Estado>
        <button className="studio-link" onClick={() => ir("agente")}>Ver uso e custo <Icone nome="seta" tamanho={16}/></button>
      </section>
      <section className="studio-painel"><header><Icone nome="calendario" tamanho={24}/><div><h2>Janelas de fechamento</h2>
        <p>Competência {competencia?.split("-").reverse().join("/") ?? "indisponível"}</p></div></header>
        <Estado c={janelas}>{(js) => <ul className="studio-janelas">{js.filter((j) => !filtro || j.org.org_id === filtro)
          .sort((a,b) => a.janela.abre_em.localeCompare(b.janela.abre_em)).map(({org, janela}) => <li key={janela.contrato_id}>
            <button className="studio-janela" onClick={() => ir("fechamentos", org.org_id)}><strong>{org.nome}</strong><span>{data(janela.abre_em)}</span>
            <span className={'studio-status ' + (janela.bloqueios.length ? "coral" : "")}>{janela.bloqueios.length ? 'Bloqueios: ' + janela.bloqueios.length : janela.aberta ? "Aberta" : "Prevista"}</span></button>
          </li>)}</ul>}</Estado>
      </section>
    </div>
  </div>;
}
