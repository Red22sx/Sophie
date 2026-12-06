import { useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { Trash2, Upload } from "lucide-react";
import { api, uploadFile } from "../services/api";
import { useAsync } from "../hooks/useAsync";
import { Async } from "../components/Status";
import type { Health, UploadedFile } from "../types";

const METHOD: Record<string, string> = {
  pdf_text: "Texto do PDF", ocr: "OCR", "pdf_text+ocr": "Texto do PDF + OCR", none: "Sem texto extraído",
};

function FileCard({ f, invId, onDelete }: { f: UploadedFile; invId: string; onDelete: () => void }) {
  const [text, setText] = useState(f.text);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function useAsClue() {
    setErr(null); setMsg(null);
    try {
      await api(`/investigations/${invId}/messages`, { method: "POST", body: JSON.stringify({ content: text.trim().slice(0, 5000) }) });
      setMsg("Enviado como pista na aba Conversa.");
    } catch (e) { setErr((e as Error).message); }
  }

  return (
    <li className="card stack">
      <div className="row">
        <strong>{f.name}</strong>
        <span className="badge">{METHOD[f.method] ?? f.method}</span>
        {f.doc_type && <span className="muted small">Tipo provável (aproximado): {f.doc_type}</span>}
        <span className="spacer" />
        <button className="btn small danger" onClick={onDelete} aria-label={`Excluir ${f.name}`}><Trash2 size={14} /></button>
      </div>
      {f.note && <p className="muted small">{f.note}</p>}
      {f.text && <>
        <label>Texto extraído (revise e edite antes de usar; nada é enviado à pesquisa automaticamente)
          <textarea rows={6} value={text} onChange={e => setText(e.target.value)} />
        </label>
        <div className="row">
          <button className="btn" onClick={useAsClue} disabled={!text.trim()}>Usar como pista</button>
          {msg && <span className="muted small">{msg}</span>}
        </div>
        {err && <div className="alert" role="alert">{err}</div>}
      </>}
      <p className="muted small">{f.retained ? "Original retido no servidor (retenção ligada)." : "Original não retido: foi descartado após a análise."} Ler o conteúdo não prova que o documento seja autêntico.</p>
    </li>
  );
}

export default function Files() {
  const { id } = useParams() as { id: string };
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const health = useAsync(() => api<Health>("/health"), []);
  const files = useAsync(() => api<UploadedFile[]>(`/investigations/${id}/files`), [id]);

  async function onPick(e: React.ChangeEvent<HTMLInputElement>) {
    const list = Array.from(e.target.files ?? []);
    e.target.value = "";
    setBusy(true); setError(null);
    for (const f of list) {
      try { await uploadFile(`/investigations/${id}/files`, f); }
      catch (err) { setError(`${f.name}: ${(err as Error).message}`); }
    }
    setBusy(false); files.reload();
  }
  async function remove(f: UploadedFile) {
    try { await api(`/investigations/${id}/files/${f.id}`, { method: "DELETE" }); files.reload(); }
    catch (err) { setError((err as Error).message); }
  }

  const h = health.data;
  return (
    <div className="stack">
      <div className="card stack">
        <h2>Imagens e documentos</h2>
        <p className="muted small">Aceita JPEG, PNG, WebP e PDF{h ? ` (até ${h.max_upload_mb} MB)` : ""}. O conteúdo é validado, sem reconhecimento facial. O texto lido só vira pista se você pedir.</p>
        {h && !h.ocr_available && <div className="alert" role="status">OCR não disponível: PDFs com texto selecionável funcionam, mas imagens e PDFs escaneados não terão texto lido. Instale o Tesseract (veja o README).</div>}
        <div className="row">
          <input ref={input} type="file" hidden multiple accept=".jpg,.jpeg,.png,.webp,.pdf,image/jpeg,image/png,image/webp,application/pdf" onChange={onPick} />
          <button className="btn primary" onClick={() => input.current?.click()} disabled={busy}><Upload size={15} /> {busy ? "Enviando…" : "Anexar arquivos"}</button>
        </div>
        {error && <div className="alert" role="alert">{error}</div>}
      </div>
      <Async loading={files.loading} error={files.error} onRetry={files.reload}
        empty={files.data && files.data.length === 0 ? "Nenhum arquivo anexado." : undefined}>
        <ul className="list col">{(files.data ?? []).map(f => <FileCard key={f.id} f={f} invId={id} onDelete={() => remove(f)} />)}</ul>
      </Async>
    </div>
  );
}
