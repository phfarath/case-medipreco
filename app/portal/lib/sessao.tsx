"use client";
import { useEffect, useState } from "react";
import { api, token, type Usuario } from "./api";

/** Carrega quem está logado; sem token, volta para o login. */
export function useUsuario(): Usuario | null {
  const [u, setU] = useState<Usuario | null>(null);
  useEffect(() => {
    const tokenInicial = token();
    if (!tokenInicial) {
      window.location.href = "/";
      return;
    }
    // Voltar no navegador pode restaurar uma tela anterior à troca de conta pelo cache de navegação.
    function conferirAoRestaurar(e: PageTransitionEvent) {
      if (e.persisted && token() !== tokenInicial) window.location.reload();
    }
    window.addEventListener("pageshow", conferirAoRestaurar);
    api<Usuario>("/api/eu").then(setU).catch(() => {});
    return () => window.removeEventListener("pageshow", conferirAoRestaurar);
  }, []);
  return u;
}

/** As identidades de demonstração passam pelo mesmo emissor de token no login e na troca de conta. */
export async function entrarNaConta(usuario: Usuario) {
  const sessao = await api<{ token: string; usuario: Usuario }>("/api/sessao", {
    body: { usuario: usuario.usuario_id },
  });
  sessionStorage.setItem("token", sessao.token);
  // Um novo documento descarta todos os dados e diálogos do perfil anterior.
  window.location.replace(sessao.usuario.interno ? "/studio/" : "/workspace/");
}
