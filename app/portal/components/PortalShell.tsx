"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { api, sair, type Usuario } from "@/lib/api";
import { entrarNaConta } from "@/lib/sessao";
import { Erro, Estado, useAcao, useCarga } from "./ui";
import { Icone, Marca } from "./Marca";
import "./estrutura.css";

type Item = { id: string; label: string; icone?: string };
function Contas({ usuario }: { usuario: Usuario }) {
  const contas = useCarga(() => api<Usuario[]>("/api/usuarios-demo"), []);
  const troca = useAcao();

  return <>
    <h2>Trocar de conta</h2>
    <div className="perfil-contas" aria-busy={troca.rodando}>
      <Estado c={contas}>{(todas) => [false, true].map((interno) =>
        <div className="perfil-grupo" key={String(interno)}>
          <p>{interno ? "Equipe Medipreço" : "Clientes"}</p>
          {todas.filter((u) => u.interno === interno).map((u) =>
            <button key={u.usuario_id} type="button" disabled={troca.rodando || u.usuario_id === usuario.usuario_id}
              aria-current={u.usuario_id === usuario.usuario_id ? "true" : undefined}
              onClick={() => { void troca.rodar(() => entrarNaConta(u)); }}>
              <span>{u.nome}</span>{u.usuario_id === usuario.usuario_id && <Icone nome="check" tamanho={16} />}
            </button>)}
        </div>)}</Estado>
    </div>
    {troca.rodando && <p role="status">Abrindo conta…</p>}
    {troca.erro && <Erro texto={troca.erro} />}
    <button type="button" className="perfil-sair" disabled={troca.rodando} onClick={sair}><Icone nome="sair" tamanho={18} /> Sair</button>
  </>;
}

function Perfil({ usuario }: { usuario: Usuario }) {
  const [aberto, setAberto] = useState(false);
  const bloco = useRef<HTMLDivElement>(null);
  const botao = useRef<HTMLButtonElement>(null);
  const id = useId();
  useEffect(() => {
    if (!aberto) return;
    function fora(e: PointerEvent) {
      if (e.target instanceof Node && !bloco.current?.contains(e.target)) setAberto(false);
    }
    function teclado(e: KeyboardEvent) {
      if (e.key === "Escape") { setAberto(false); botao.current?.focus(); }
    }
    document.addEventListener("pointerdown", fora);
    document.addEventListener("keydown", teclado);
    return () => {
      document.removeEventListener("pointerdown", fora);
      document.removeEventListener("keydown", teclado);
    };
  }, [aberto]);

  const iniciais = usuario.interno ? usuario.nome.slice(0, 1) : usuario.papeis.includes("rh") ? "RH" : "FI";
  const empresa = usuario.orgs.find((o) => o.org_id === usuario.org_id)?.nome;
  const nome = usuario.interno ? usuario.nome : empresa ?? usuario.nome;
  const descricao = usuario.interno ? "Equipe Medipreço" : usuario.papeis.includes("rh") ? "Recursos humanos" : "Financeiro";
  return <div className="portal-perfil" ref={bloco} onBlur={(e) => {
    if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) setAberto(false);
  }}>
    <button ref={botao} type="button" className="perfil-gatilho" aria-label="Trocar conta" aria-describedby={id + "-conta"}
      aria-expanded={aberto} aria-controls={id} onClick={() => setAberto(!aberto)}>
      <span className="perfil-avatar" aria-hidden="true">{iniciais}</span>
      <span className="perfil-descricao" id={id + "-conta"}><strong>{nome}</strong><small>{descricao}</small></span>
      <Icone nome="baixo" tamanho={16} />
    </button>
    {aberto && <div id={id} className="perfil-painel"><Contas usuario={usuario} /></div>}
  </div>;
}

export function PortalShell({ titulo, subtitulo, itens, ativo, onSelecionar, usuario, acoes, children }: {
  titulo: ReactNode; subtitulo: string; itens: Item[]; ativo: string; onSelecionar: (id: string) => void;
  usuario: Usuario; acoes?: ReactNode; children: ReactNode;
}) {
  const [menu, setMenu] = useState(false);
  const gatilho = useRef<HTMLButtonElement>(null);
  const navId = useId();
  return <div className="portal-estrutura">
    <a className="portal-salto" href="#portal-conteudo">Ir para o conteúdo</a>
    <aside className="portal-lateral" onKeyDown={(e) => {
      if (e.key === "Escape" && menu) { setMenu(false); gatilho.current?.focus(); }
    }}>
      <div className="portal-lateral-topo">
        <Marca />
        <button ref={gatilho} className="portal-navegar" type="button" aria-label={menu ? "Fechar navegação" : "Abrir navegação"}
          aria-expanded={menu} aria-controls={navId} onClick={() => setMenu(!menu)}>
          <Icone nome={menu ? "fechar" : "menu"} tamanho={24} />
        </button>
      </div>
      <nav id={navId} className={menu ? "portal-nav aberta" : "portal-nav"} aria-label="Navegação principal">
        {itens.map(({ id, label, icone }) => <button key={id} type="button"
          aria-current={id === ativo ? "page" : undefined} onClick={() => {
            onSelecionar(id);
            if (menu) { setMenu(false); gatilho.current?.focus(); }
          }}>
          <Icone nome={icone ?? "lista"} tamanho={22} />
          <span>{label}</span>
        </button>)}
      </nav>
    </aside>
    <main className="portal-principal" id="portal-conteudo">
      <header className="portal-cabecalho">
        <div className="portal-heading"><h1>{titulo}</h1><p>{subtitulo}</p></div>
        <Perfil usuario={usuario} />
      </header>
      {acoes && <div className="portal-ferramentas">{acoes}</div>}
      {children}
    </main>
  </div>;
}
