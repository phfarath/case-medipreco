"use client";
import { useEffect, useState } from "react";
import { api, type Usuario } from "@/lib/api";

// DECISÃO D3-1: em dev o login é pela escolha de um usuário de demonstração. Em produção esta rota não existe.
export default function Login() {
  const [usuarios, setUsuarios] = useState<Usuario[]>([]);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    api<Usuario[]>("/api/usuarios-demo").then(setUsuarios).catch((e) => setErro(e.message));
  }, []);

  async function entrar(u: Usuario) {
    const r = await api<{ token: string; usuario: Usuario }>("/api/sessao", { body: { usuario: u.usuario_id } });
    sessionStorage.setItem("token", r.token);
    window.location.href = r.usuario.interno ? "/studio/" : "/workspace/";
  }

  const clientes = usuarios.filter((u) => !u.interno);
  const internos = usuarios.filter((u) => u.interno);
  return (
    <main className="estreito">
      <h1>Medipreço</h1>
      <p className="mudo">Ambiente de demonstração: escolha com quem entrar.</p>
      {erro && <p className="erro">{erro}</p>}
      <h2>Clientes</h2>
      <div className="grade">
        {clientes.map((u) => (
          <button key={u.usuario_id} className="cartao" onClick={() => entrar(u)}>
            <strong>{u.nome}</strong>
            <span className="mudo">{u.papeis.join(", ")}</span>
          </button>
        ))}
      </div>
      <h2>Medipreço</h2>
      <div className="grade">
        {internos.map((u) => (
          <button key={u.usuario_id} className="cartao" onClick={() => entrar(u)}>
            <strong>{u.nome}</strong>
            <span className="mudo">{u.papeis.join(", ")} · {u.orgs.length} empresas</span>
          </button>
        ))}
      </div>
    </main>
  );
}
