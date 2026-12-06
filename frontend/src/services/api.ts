export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`/api${path}`, { headers: { "Content-Type": "application/json" }, ...init });
  if (r.status === 401 && !path.startsWith("/auth/")) window.dispatchEvent(new Event("sophia-unauthorized"));
  if (!r.ok) {
    let msg = `Erro ${r.status}`;
    try {
      const d = (await r.json()).detail;
      msg = typeof d === "string" ? d : "Dados inválidos. Verifique os campos.";
    } catch { /* corpo não-JSON */ }
    throw new Error(msg);
  }
  return r.status === 204 ? (undefined as T) : r.json();
}

export async function uploadFile<T>(path: string, file: File): Promise<T> {
  const body = new FormData();
  body.append("file", file);
  const r = await fetch(`/api${path}`, { method: "POST", body });   // sem Content-Type: o navegador define o boundary
  if (r.status === 401) window.dispatchEvent(new Event("sophia-unauthorized"));
  if (!r.ok) {
    let msg = `Erro ${r.status}`;
    try { const d = (await r.json()).detail; if (typeof d === "string") msg = d; } catch { /* corpo não-JSON */ }
    throw new Error(msg);
  }
  return r.json();
}
