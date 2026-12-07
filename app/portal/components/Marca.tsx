/** Pictogramas Tabler servidos pelo próprio portal, inclusive no modo local. */
export function Icone({ nome, tamanho = 22, className }: { nome: string; tamanho?: number; className?: string }) {
  return (
    <svg className={className} aria-hidden="true" focusable="false" width={tamanho} height={tamanho} viewBox="0 0 24 24"
         fill="none" stroke="currentColor" strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round">
      <use href={`/icones.svg#${nome}`} />
    </svg>
  );
}

export function Marca({ className }: { className?: string }) {
  return <img className={className ?? "marca-medipreco"} src="/medipreco.webp" alt="Medipreço" width="186" height="40" />;
}
