"use client";
import { useEffect, useState } from "react";
import { api, token, type Usuario } from "./api";

/** Carrega quem está logado; sem token, volta para o login. */
export function useUsuario(): Usuario | null {
  const [u, setU] = useState<Usuario | null>(null);
  useEffect(() => {
    if (!token()) {
      window.location.href = "/";
      return;
    }
    api<Usuario>("/api/eu").then(setU).catch(() => {});
  }, []);
  return u;
}
