import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../services/api";
import { useAsync } from "../hooks/useAsync";
import { Async, Badge } from "../components/Status";
import NewForm from "../components/NewForm";
import type { Health, InvestigationSummary } from "../types";

export default function Overview() {
  const { data, error, loading, reload } = useAsync(() => api<InvestigationSummary[]>("/investigations"), []);
  const health = useAsync(() => api<Health>("/health"), []);
  const nav = useNavigate();
  const [demoErr, setDemoErr] = useState<string | null>(null);
  async function createDemo() {
    setDemoErr(null);
    try { const d = await api<{ id: number }>("/demo", { method: "POST" }); nav(`/investigacoes/${d.id}/perfil`); }
    catch (e) { setDemoErr((e as Error).message); }
  }
  const all = data ?? [];
  const list = all.filter(i => i.mode !== "demo");   // dados fictícios não entram nos indicadores
  const count = (s: string) => list.filter(i => i.status === s).length;
  return (
    <div className="stack">
      <h1>Visão geral</h1>
      <p className="muted">A Sophia organiza informações públicas em perfis e linhas do tempo, sempre ligadas às fontes originais. Descreva o que você sabe para começar.</p>
      <NewForm compact />
      {health.data?.mode === "demo" && (
        <div className="card row">
          <span className="pill demo">Modo demonstração</span>
          <span className="muted small">Explore perfil, linha do tempo e fontes com dados fictícios, identificados como tal.</span>
          <button className="btn" onClick={createDemo}>Criar investigação de demonstração</button>
          {demoErr && <span className="alert" role="alert">{demoErr}</span>}
        </div>
      )}
      <Async loading={loading} error={error} onRetry={reload}>
        <div className="grid3">
          <div className="card"><div className="num">{list.length}</div>Investigações</div>
          <div className="card"><div className="num">{count("running")}</div>Em andamento</div>
          <div className="card"><div className="num">{count("cancelled")}</div>Canceladas</div>
        </div>
        <h2>Recentes</h2>
        {all.length === 0 ? <p className="muted">Nenhuma investigação ainda.</p> : (
          <ul className="list">{all.slice(0, 5).map(i => (
            <li key={i.id}><Link to={`/investigacoes/${i.id}`}>{i.title}</Link>{i.mode === "demo" && <span className="pill demo">Demonstração</span>}<Badge value={i.status} /></li>
          ))}</ul>
        )}
      </Async>
    </div>
  );
}
