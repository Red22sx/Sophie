import { useState } from "react";
import { Link } from "react-router-dom";
import { Trash2 } from "lucide-react";
import { api } from "../services/api";
import { useAsync } from "../hooks/useAsync";
import { Async, Badge, STATUS_LABEL } from "../components/Status";
import { fmtDateTime, parseUtc } from "../services/format";
import type { InvestigationSummary } from "../types";

export default function HistoryPage() {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const { data, error, loading, reload } = useAsync(() => api<InvestigationSummary[]>(`/investigations?q=${encodeURIComponent(q)}`), [q]);
  const day = (iso: string) => { const d = parseUtc(iso); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  const shown = (data ?? []).filter(i => (!status || i.status === status) && (!from || day(i.created_at) >= from) && (!to || day(i.created_at) <= to));

  async function remove(i: InvestigationSummary) {
    if (!window.confirm(`Excluir "${i.title}" e todos os dados associados?`)) return;
    try { await api(`/investigations/${i.id}`, { method: "DELETE" }); reload(); }
    catch (e) { setErr((e as Error).message); }
  }

  return (
    <div className="stack">
      <h1>Histórico</h1>
      <div className="row">
        <input type="search" placeholder="Buscar pelo título" value={q} onChange={e => setQ(e.target.value)} aria-label="Buscar" />
        <select value={status} onChange={e => setStatus(e.target.value)} aria-label="Estado">
          <option value="">Todos os estados</option>
          {["created", "running", "cancelled"].map(s => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
        </select>
        <label className="inline">De<input type="date" value={from} onChange={e => setFrom(e.target.value)} /></label>
        <label className="inline">Até<input type="date" value={to} onChange={e => setTo(e.target.value)} /></label>
      </div>
      {err && <div className="alert" role="alert">{err}</div>}
      <Async loading={loading} error={error} onRetry={reload} empty={shown.length === 0 ? "Nenhuma investigação encontrada." : undefined}>
        <ul className="list">{shown.map(i => (
          <li key={i.id}>
            <Link to={`/investigacoes/${i.id}`}>{i.title}</Link>
            <span className="muted small">{fmtDateTime(i.created_at)}</span>
            {i.mode === "demo" && <span className="pill demo">Demonstração</span>}
            <Badge value={i.status} />
            <button className="btn small danger" onClick={() => remove(i)} aria-label={`Excluir ${i.title}`}><Trash2 size={14} /></button>
          </li>
        ))}</ul>
      </Async>
    </div>
  );
}
