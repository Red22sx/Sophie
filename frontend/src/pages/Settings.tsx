import { api } from "../services/api";
import { useAsync } from "../hooks/useAsync";
import { useEffect, useState } from "react";
import { useTheme } from "../hooks/useTheme";
import { Async } from "../components/Status";
import { fmtDateTime } from "../services/format";
import type { AppSettingItem, AuditRow, Health, ThemePref } from "../types";

const SOURCE_LABEL = { override: "alterado aqui", env: "vem do .env", default: "padrão" } as const;

function Adjustments() {
  const { data, error, loading, reload } = useAsync(() => api<AppSettingItem[]>("/settings"), []);
  const [draft, setDraft] = useState<Record<string, string | boolean>>({});
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (data) setDraft(Object.fromEntries(data.map(s => [s.key, s.value as string | boolean]))); }, [data]);

  async function save(e: React.FormEvent) {
    e.preventDefault(); setErr(null); setMsg(null);
    const changed: Record<string, number | string | boolean> = {};
    for (const s of data ?? []) {
      const v = draft[s.key];
      if (String(v) !== String(s.value)) changed[s.key] = s.type === "int" || s.type === "float" ? Number(v) : (v as string | boolean);
    }
    if (Object.keys(changed).length === 0) { setMsg("Nada para salvar."); return; }
    try { await api("/settings", { method: "PUT", body: JSON.stringify(changed) }); setMsg("Configurações salvas."); reload(); }
    catch (e2) { setErr((e2 as Error).message); }
  }
  async function reset(key: string) {
    setErr(null); setMsg(null);
    try { await api(`/settings/${key}`, { method: "DELETE" }); reload(); } catch (e2) { setErr((e2 as Error).message); }
  }

  return (
    <section className="card stack">
      <h2>Ajustes</h2>
      <p className="muted small">Valores não secretos. Chaves de API continuam só no arquivo .env do backend. Um valor alterado aqui prevalece sobre o .env.</p>
      <Async loading={loading} error={error} onRetry={reload}>
        <form onSubmit={save} className="stack">
          {(data ?? []).map(s => (
            <div key={s.key} className="row">
              {s.type === "bool" ? (
                <label className="inline"><input type="checkbox" checked={Boolean(draft[s.key])} onChange={e => setDraft({ ...draft, [s.key]: e.target.checked })} /> {s.label}</label>
              ) : (
                <label className="inline">{s.label}
                  <input type={s.type === "str" ? "text" : "number"} step={s.type === "float" ? "any" : 1} min={s.min ?? undefined} max={s.max ?? undefined}
                    value={String(draft[s.key] ?? "")} onChange={e => setDraft({ ...draft, [s.key]: e.target.value })} /></label>
              )}
              <span className="muted small">({SOURCE_LABEL[s.source]})</span>
              {s.source === "override" && <button type="button" className="btn small" onClick={() => reset(s.key)}>Restaurar</button>}
            </div>
          ))}
          {err && <div className="alert" role="alert">{err}</div>}
          <div className="row"><button className="btn primary">Salvar ajustes</button>{msg && <span className="muted small" role="status">{msg}</span>}</div>
        </form>
      </Async>
    </section>
  );
}

export default function SettingsPage() {
  const { theme, setTheme } = useTheme();
  const { data, error, loading, reload } = useAsync(() => api<Health>("/health"), []);
  const audit = useAsync(() => api<AuditRow[]>("/admin/audit?limit=30"), []);
  return (
    <div className="stack">
      <h1>Configurações</h1>
      <section className="card stack">
        <h2>Aparência</h2>
        <label className="inline">Tema
          <select value={theme} onChange={e => setTheme(e.target.value as ThemePref)}>
            <option value="auto">Seguir o sistema</option><option value="light">Claro</option><option value="dark">Escuro</option>
          </select></label>
      </section>
      <Adjustments />
      <section className="card stack">
        <h2>Serviços</h2>
        <Async loading={loading} error={error} onRetry={reload}>
          {data && <ul>
            <li>API: {data.status} (versão {data.version})</li>
            <li>Modo: {data.mode === "demo" ? "demonstração" : "pesquisa real"}</li>
            <li>Pesquisa externa (Brave): {data.search_configured ? "configurada" : "não configurada"}</li>
            <li>Fontes públicas ativas: {data.public_sources?.length ? data.public_sources.join(", ") : "nenhuma"}</li>
            <li>OCR (Tesseract): {data.ocr_available ? "disponível" : "não instalado (opcional)"}</li>
            <li>Retenção de arquivos: {data.retain_files ? "ligada (originais ficam no servidor)" : "desligada (originais descartados)"}</li>
            <li>Modelo de IA ({data.llm_model}): {data.llm_configured ? "configurado" : "não configurado (LLM_API_KEY)"}</li>
          </ul>}
        </Async>
        <p className="muted small">As chaves de API são definidas só no arquivo .env do backend e nunca chegam ao navegador.</p>
      </section>
      <section className="card stack">
        <h2>Log de auditoria</h2>
        <p className="muted small">Ações registradas (criação, pesquisa, arquivos, exclusões). Guarda só identificadores, nunca o conteúdo das pistas nem nomes de arquivos.</p>
        <Async loading={audit.loading} error={audit.error} onRetry={audit.reload}
          empty={audit.data && audit.data.length === 0 ? "Nenhuma ação registrada ainda." : undefined}>
          <table className="table">
            <thead><tr><th>Quando</th><th>Ação</th><th>Investigação</th><th>Detalhe</th></tr></thead>
            <tbody>{(audit.data ?? []).map(r => (
              <tr key={r.id}><td>{fmtDateTime(r.created_at)}</td>
                <td>{r.action}</td><td>{r.investigation_id ?? "—"}</td><td>{r.detail}</td></tr>
            ))}</tbody>
          </table>
        </Async>
      </section>
    </div>
  );
}
