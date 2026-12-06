import { useState } from "react";
import { useParams } from "react-router-dom";
import { ExternalLink } from "lucide-react";
import { api } from "../services/api";
import { useAsync } from "../hooks/useAsync";
import { Async } from "../components/Status";
import { fmtDate, parseUtc } from "../services/format";
import type { Source } from "../types";

const FETCH: Record<string, string> = {
  ok: "Página lida", not_fetched: "Só o trecho da busca", no_relevant_text: "Página lida, sem trecho relevante",
  blocked_robots: "Bloqueada pelo robots.txt", blocked_http: "O site recusou o acesso", unsafe: "Endereço não permitido",
  bad_type: "Tipo de conteúdo não suportado", error: "Falha ao ler a página",
};

const day = (iso: string) => { const d = parseUtc(iso); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };

export default function Sources() {
  const { id } = useParams();
  const { data, error, loading, reload } = useAsync(() => api<Source[]>(`/investigations/${id}/sources`), [id]);
  const [domain, setDomain] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const domains = Array.from(new Set((data ?? []).map(s => s.domain))).sort();
  const shown = (data ?? []).filter(s => {
    const d = day(s.published_at ?? s.retrieved_at);    // usa a data de publicação quando existe
    return (!domain || s.domain === domain) && (!from || d >= from) && (!to || d <= to);
  });
  return (
    <Async loading={loading} error={error} onRetry={reload}
      empty={data && data.length === 0 ? "Nenhuma fonte registrada. As fontes aparecem aqui depois de uma pesquisa real." : undefined}>
      <div className="row">
        <label className="inline">Domínio
          <select value={domain} onChange={e => setDomain(e.target.value)}>
            <option value="">Todos</option>{domains.map(d => <option key={d}>{d}</option>)}
          </select></label>
        <label className="inline">De<input type="date" value={from} onChange={e => setFrom(e.target.value)} /></label>
        <label className="inline">Até<input type="date" value={to} onChange={e => setTo(e.target.value)} /></label>
      </div>
      <ul className="list col">{shown.map((s, i) => (
        <li key={i}>
          <a href={s.url} target="_blank" rel="noopener noreferrer">{s.title || s.url} <ExternalLink size={13} /></a>
          <span className="muted small">
            {s.domain} · {s.published_at ? `publicada em ${fmtDate(s.published_at)}` : "data de publicação não informada"} · consultada em {fmtDate(s.retrieved_at)}
          </span>
          <span className={`badge ${s.fetch_status === "ok" ? "b-confirmado" : ""}`}>{FETCH[s.fetch_status] ?? s.fetch_status}</span>
          {s.snippet && <p>{s.snippet}</p>}
          {s.excerpt && <details><summary className="small">Trecho lido da página</summary><p className="small">{s.excerpt}</p></details>}
        </li>
      ))}</ul>
    </Async>
  );
}
