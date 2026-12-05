import "./globals.css";
import type { ReactNode } from "react";

export const metadata = { title: "Medipreço — faturamento", description: "Workspace do cliente e Studio da operação" };

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="pt-BR">
      <body>{children}</body>
    </html>
  );
}
