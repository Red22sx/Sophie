import { FormEvent, ReactNode, useEffect, useState } from "react";
import { FlaskConical } from "lucide-react";
import { api } from "../services/api";
import type { Health } from "../types";

/** Mostra a tela de senha quando o servidor exige acesso (hospedagem). Localmente não aparece. */
export default function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<"loading" | "login" | "ok">("loading");
  const [configured, setConfigured] = useState(true);
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const check = () => api<Health>("/health")
    .then(h => { setConfigured(h.auth_configured !== false); setState(h.auth_required && !h.authenticated ? "login" : "ok"); })
    .catch(() => setState("ok"));          // API fora do ar: o próprio app mostra o erro de conexão

  useEffect(() => {
    check();
    const onUnauth = () => setState("login");
    window.addEventListener("sophia-unauthorized", onUnauth);
    return () => window.removeEventListener("sophia-unauthorized", onUnauth);
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      await api("/auth/login", { method: "POST", body: JSON.stringify({ password: pw }) });
      setPw(""); setState("ok");
    } catch (ex) { setErr((ex as Error).message); }
    finally { setBusy(false); }
  }

  if (state === "loading") return <p className="muted" style={{ padding: 24 }}>Carregando…</p>;
  if (state === "ok") return <>{children}</>;
  return (
    <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 16 }}>
      <form className="card stack" onSubmit={submit} style={{ width: "min(380px, 100%)" }}>
        <div className="brand"><FlaskConical size={20} /> Sophia</div>
        <p className="muted">Acesso restrito. Digite a senha de acesso.</p>
        {!configured && <div className="alert" role="alert">O servidor ainda não tem senha de acesso configurada (SOPHIA_ACCESS_PASSWORD).</div>}
        <label>Senha
          <input type="password" autoComplete="current-password" value={pw} onChange={e => setPw(e.target.value)} required autoFocus style={{ width: "100%" }} />
        </label>
        {err && <div className="alert" role="alert">{err}</div>}
        <button className="btn primary" disabled={busy || !pw}>{busy ? "Entrando…" : "Entrar"}</button>
      </form>
    </div>
  );
}
