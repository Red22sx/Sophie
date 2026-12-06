import { useParams } from "react-router-dom";
import { api } from "../services/api";
import { useAsync } from "../hooks/useAsync";
import { Async, Badge } from "../components/Status";
import type { ProfileField } from "../types";

const LABELS: Record<string, string> = { nome: "Nome", biografia: "Biografia", formacao: "Formação acadêmica", atuacao: "Atuação profissional", projetos: "Projetos e publicações" };

export default function Profile() {
  const { id } = useParams();
  const { data, error, loading, reload } = useAsync(() => api<ProfileField[]>(`/investigations/${id}/profile`), [id]);
  return (
    <Async loading={loading} error={error} onRetry={reload}
      empty={data && data.length === 0 ? "Ainda não há perfil. Ele só é gerado quando houver evidências suficientes; campos desconhecidos permanecem desconhecidos." : undefined}>
      <dl className="card stack">{(data ?? []).map((f, i) => (
        <div key={i}><dt>{LABELS[f.key] ?? f.key} <Badge value={f.status} /></dt><dd>{f.value}{f.source_url && <> <a href={f.source_url} target="_blank" rel="noopener noreferrer">fonte</a></>}</dd></div>
      ))}</dl>
    </Async>
  );
}
