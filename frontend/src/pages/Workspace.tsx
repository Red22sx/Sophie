import { useCallback, useEffect, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api } from "../services/api";
import type { InvestigationDetail, RunStatus } from "../types";

export default function Workspace() {
  const { detail, reload } = useOutletContext<{ detail: InvestigationDetail; reload: () => void }>();
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [run, setRun] = useState<RunStatus | null>(null);
  const status = run?.status ?? detail.status;
  const running = status === "running";
  const isDemo = detail.mode === "demo";

  const refresh = useCallback(async () => {
    try { setRun(await api<RunStatus>(`/investigations/${detail.id}/status`)); } catch (e) { setError((e as Error).message); }
  }, [detail.id]);

  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {
    if (!running) return;
    const t = setInterval(refresh, 2000);
    return () => clearInterval(t);
  }, [running, refresh]);
  useEffect(() => { if (run && run.status !== detail.status) reload(); }, [run?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  async function send(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      await api(`/investigations/${detail.id}/messages`, { method: "POST", body: JSON.stringify({ content: text.trim() }) });
      setText(""); reload();
    } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  }
  async function start() {
    setBusy(true); setError(null);
    try { await api(`/investigations/${detail.id}/start`, { method: "POST" }); await refresh(); }
    catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  }
  async function cancel() {
    try { await api(`/investigations/${detail.id}/cancel`, { method: "POST" }); await refresh(); }
    catch (err) { setError((err as Error).message); }
  }

  const pct = run && run.queries_total ? Math.round((run.queries_done / run.queries_total) * 100) : 0;
  return (
    <div className="stack">
      <div className="chat" aria-live="polite">
        {detail.messages.map((m, i) => <div key={i} className={`msg ${m.role}`}>{m.content}</div>)}
      </div>

      {run && (running || run.queries_total > 0) && (
        <section className="card stack" aria-label="Progresso da pesquisa">
          <div className="row"><strong>{run.stage === "analyzing" ? "Analisando as fontes com IA" : run.stage === "reading" ? "Lendo as páginas encontradas" : "Pesquisa"}</strong>
            <span className="muted small">{run.queries_done}/{run.queries_total} consultas · {run.sources} fonte(s) encontradas</span></div>
          <progress value={pct} max={100} aria-label="Progresso" />
          {run.note && <p className="muted small">{run.note}</p>}
          {run.status === "failed" && run.error && <div className="alert" role="alert">{run.error}</div>}
          {run.status === "done" && run.error && <div className="alert" role="alert">{run.error}</div>}
          {run.status === "done" && <p className="small">Concluída. Veja as fontes na aba Fontes. Veja também o Perfil e a Linha do tempo.</p>}
          <ul className="muted small">{run.runs.map((r, i) => <li key={i}>{r.ok ? "✓" : "✗"} {r.query}{r.error && ` — ${r.error}`}</li>)}</ul>
        </section>
      )}

      <form onSubmit={send} className="stack">
        <textarea value={text} onChange={e => setText(e.target.value)} rows={3} maxLength={5000} placeholder="Adicione mais pistas…" aria-label="Nova mensagem" />
        {error && <div className="alert" role="alert">{error}</div>}
        <div className="row">
          <button className="btn" disabled={busy || !text.trim()}>Enviar mensagem</button>
          <button type="button" className="btn primary" onClick={start} disabled={busy || running || isDemo} title={isDemo ? "Desativado em investigações de demonstração" : undefined}>
            {running ? "Pesquisando…" : status === "created" ? "Iniciar pesquisa" : "Pesquisar de novo"}
          </button>
          {running && <button type="button" className="btn danger" onClick={cancel}>Cancelar investigação</button>}
        </div>
        <p className="muted small">Cada trecho das pistas (separado por linha, ponto final ou ponto e vírgula) vira uma consulta. Trechos que parecem CPF, RG, e-mail ou telefone não são usados como consulta.</p>
      </form>
    </div>
  );
}
