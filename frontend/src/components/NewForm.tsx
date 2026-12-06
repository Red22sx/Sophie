import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../services/api";

export default function NewForm({ compact = false }: { compact?: boolean }) {
  const nav = useNavigate();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      const r = await api<{ id: number }>("/investigations", {
        method: "POST", body: JSON.stringify({ title: title.trim(), description: description.trim() }),
      });
      nav(`/investigacoes/${r.id}`);
    } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  }

  return (
    <form onSubmit={submit} className="card stack">
      <label>Título<input value={title} onChange={e => setTitle(e.target.value)} maxLength={200} required placeholder="Ex.: Pesquisa sobre autor de artigo" /></label>
      <label>Descreva as pistas
        <textarea value={description} onChange={e => setDescription(e.target.value)} maxLength={5000} required rows={compact ? 3 : 6}
          placeholder="Nomes, contexto acadêmico ou profissional, projetos, datas aproximadas…" /></label>
      {error && <div className="alert" role="alert">{error}</div>}
      <div><button className="btn primary" disabled={busy || !title.trim() || !description.trim()}>{busy ? "Criando…" : "Criar investigação"}</button></div>
    </form>
  );
}
