import { useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../services/api";
import { useAsync } from "../hooks/useAsync";
import { Async, Badge } from "../components/Status";
import type { TimelineEvent } from "../types";

const PREC: Record<string, string> = { year: "ano", month: "mês", day: "dia", unknown: "data desconhecida" };

export default function Timeline() {
  const { id } = useParams();
  const { data, error, loading, reload } = useAsync(() => api<TimelineEvent[]>(`/investigations/${id}/timeline`), [id]);
  const [year, setYear] = useState("");
  const years = Array.from(new Set((data ?? []).filter(e => e.date).map(e => e.date!.slice(0, 4)))).sort();
  const shown = (data ?? []).filter(e => !year || e.date?.startsWith(year));
  return (
    <Async loading={loading} error={error} onRetry={reload}
      empty={data && data.length === 0 ? "Nenhum acontecimento documentado até agora." : undefined}>
      <label className="inline">Ano
        <select value={year} onChange={e => setYear(e.target.value)}>
          <option value="">Todos</option>{years.map(y => <option key={y}>{y}</option>)}
        </select></label>
      <ol className="timeline">{shown.map((e, i) => (
        <li key={i}>
          <div className="when">{e.date ?? "Sem data"} <span className="muted small">({PREC[e.precision] ?? e.precision})</span></div>
          <strong>{e.title}</strong> <Badge value={e.status} />
          {e.description && <p>“{e.description}”</p>}
          {e.source_url && <a href={e.source_url} target="_blank" rel="noopener noreferrer">fonte original</a>}
        </li>
      ))}</ol>
    </Async>
  );
}
