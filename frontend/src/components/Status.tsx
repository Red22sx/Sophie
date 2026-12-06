import type { ReactNode } from "react";
import { AlertTriangle, Loader2 } from "lucide-react";

export const STATUS_LABEL: Record<string, string> = {
  created: "Criada", running: "Em andamento", cancelled: "Cancelada", done: "Concluída", failed: "Falhou",
  confirmado: "Confirmado", nao_corroborado: "Publicado, não corroborado", incerto: "Correspondência incerta",
  contraditorio: "Informações contraditórias", nao_encontrado: "Não encontrado",
};

export function Badge({ value }: { value: string }) {
  return <span className={`badge b-${value}`}>{STATUS_LABEL[value] ?? value}</span>;
}

export function Async({ loading, error, onRetry, empty, children }: {
  loading: boolean; error: string | null; onRetry?: () => void; empty?: ReactNode; children: ReactNode;
}) {
  if (loading) return <p className="muted center"><Loader2 className="spin" size={16} /> Carregando…</p>;
  if (error) return (
    <div className="alert" role="alert"><AlertTriangle size={16} /> {error}
      {onRetry && <button className="btn small" onClick={onRetry}>Tentar de novo</button>}</div>
  );
  if (empty) return <p className="muted center">{empty}</p>;
  return <>{children}</>;
}
