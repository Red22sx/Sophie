import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import App from "../app/App";
import { parseUtc } from "../services/format";

type Routes = Record<string, unknown>;
const HEALTH = { status: "ok", version: "0.1.0", search_configured: false, llm_configured: false, ocr_available: false,
  retain_files: false, max_upload_mb: 10, llm_model: "m", mode: "real" };

function mockApi(routes: Routes) {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const path = String(url).replace(/^\/api/, "");
    const key = Object.keys(routes).find(k => path === k || path.startsWith(k + "?"));
    if (key === undefined) return new Response(JSON.stringify({ detail: "não mockado: " + path }), { status: 404 });
    return new Response(JSON.stringify(routes[key]), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
}
const renderAt = (path: string) => render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);

beforeEach(() => { localStorage.clear(); document.documentElement.removeAttribute("data-theme"); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Sophia (interface)", () => {
  it("mostra a visão geral com estado vazio e aviso de pesquisa não configurada", async () => {
    mockApi({ "/health": HEALTH, "/investigations": [] });
    renderAt("/");
    expect(await screen.findByText("Nenhuma investigação ainda.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Visão geral" })).toBeTruthy();
    expect(await screen.findByText("Pesquisa externa não configurada")).toBeTruthy();
  });

  it("não conta investigações de demonstração nos indicadores e oferece o modo demo", async () => {
    mockApi({ "/health": { ...HEALTH, mode: "demo" },
      "/investigations": [{ id: 1, title: "[DEMO] Ana", status: "done", mode: "demo", created_at: "2026-10-22T10:00:00" }] });
    renderAt("/");
    expect(await screen.findByText("Criar investigação de demonstração")).toBeTruthy();
    const total = (await screen.findByText("Investigações")).parentElement!;
    expect(total.querySelector(".num")!.textContent).toBe("0");
  });

  it("alterna o tema e remove o atributo no modo automático", async () => {
    mockApi({ "/health": HEALTH, "/admin/audit": [], "/settings": [] });
    renderAt("/configuracoes");
    const select = await screen.findByLabelText("Tema");
    fireEvent.change(select, { target: { value: "dark" } });
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(localStorage.getItem("sophia-theme")).toBe("dark");
    fireEvent.change(select, { target: { value: "auto" } });
    expect(document.documentElement.hasAttribute("data-theme")).toBe(false);
  });

  it("identifica claramente uma investigação de demonstração", async () => {
    mockApi({ "/investigations/7": { id: 7, title: "[DEMO] Ana", status: "done", mode: "demo", messages: [] },
      "/investigations/7/profile": [], "/health": HEALTH });
    renderAt("/investigacoes/7/perfil");
    expect(await screen.findByText(/DEMONSTRAÇÃO: todos os dados desta investigação são fictícios/)).toBeTruthy();
    expect(await screen.findByText(/Ainda não há perfil/)).toBeTruthy();
  });

  it("mostra a linha do tempo com 'Sem data' para datas desconhecidas e link da fonte", async () => {
    mockApi({ "/investigations/7": { id: 7, title: "T", status: "done", mode: "real", messages: [] },
      "/investigations/7/timeline": [
        { title: "Com data", description: "d", date: "2015", precision: "year", status: "confirmado", source_id: 1, source_url: "https://a.org/x" },
        { title: "Sem data", description: "", date: null, precision: "unknown", status: "nao_corroborado", source_id: 1, source_url: null }] });
    renderAt("/investigacoes/7/linha-do-tempo");
    expect(await screen.findByText("Sem data", { selector: "strong" })).toBeTruthy();
    expect(screen.getByText("Confirmado")).toBeTruthy();
    expect((screen.getByText("fonte original") as HTMLAnchorElement).href).toBe("https://a.org/x");
  });

  it("mostra erro compreensível quando a API falha", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "Serviço fora do ar" }), { status: 503 })));
    renderAt("/historico");
    expect(await screen.findByText("Serviço fora do ar")).toBeTruthy();
    await waitFor(() => expect(screen.getByText("Tentar de novo")).toBeTruthy());
  });

  it("interpreta datas sem fuso como UTC", () => {
    expect(parseUtc("2026-10-22T12:00:00").toISOString()).toBe("2026-10-22T12:00:00.000Z");
    expect(parseUtc("2026-10-22T12:00:00Z").toISOString()).toBe("2026-10-22T12:00:00.000Z");
  });
});

describe("Histórico", () => {
  it("filtra investigações por data de criação", async () => {
    mockApi({ "/investigations": [
      { id: 1, title: "Antiga", status: "done", mode: "real", created_at: "2026-01-10T12:00:00" },
      { id: 2, title: "Recente", status: "done", mode: "real", created_at: "2026-10-20T12:00:00" }] });
    renderAt("/historico");
    expect(await screen.findByText("Antiga")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("De"), { target: { value: "2026-06-01" } });
    await waitFor(() => expect(screen.queryByText("Antiga")).toBeNull());
    expect(screen.getByText("Recente")).toBeTruthy();
  });
});

const SETTINGS = [
  { key: "max_queries", label: "Consultas por investigação", type: "int", value: 8, default: 8, source: "default", min: 1, max: 20 },
  { key: "fetch_pages", label: "Ler páginas completas dos resultados (respeita robots.txt)", type: "bool", value: true, default: true, source: "env", min: null, max: null },
  { key: "llm_model", label: "Modelo de IA (nome)", type: "str", value: "m", default: "m", source: "override", min: null, max: 100 },
];

describe("Configurações editáveis", () => {
  function stubWithCalls(putResponse: Response) {
    const calls: { url: string; method: string; body?: string }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const path = String(url).replace(/^\/api/, "");
      calls.push({ url: path, method: init?.method ?? "GET", body: init?.body as string | undefined });
      if (init?.method === "PUT") return putResponse;
      const data = path.startsWith("/settings") ? SETTINGS : path.startsWith("/health") ? HEALTH : [];
      return new Response(JSON.stringify(data), { status: 200 });
    }));
    return calls;
  }

  it("envia só o que mudou e confirma o salvamento", async () => {
    const calls = stubWithCalls(new Response(JSON.stringify(SETTINGS), { status: 200 }));
    renderAt("/configuracoes");
    const input = await screen.findByLabelText("Consultas por investigação");
    fireEvent.change(input, { target: { value: "12" } });
    fireEvent.click(screen.getByText("Salvar ajustes"));
    expect(await screen.findByText("Configurações salvas.")).toBeTruthy();
    const put = calls.find(c => c.method === "PUT")!;
    expect(JSON.parse(put.body!)).toEqual({ max_queries: 12 });          // sem enviar campos intactos
    expect(screen.getByText("(vem do .env)")).toBeTruthy();
    expect(screen.getByText("Restaurar")).toBeTruthy();                     // só o item "alterado aqui"
  });

  it("mostra a mensagem de validação do servidor e não confirma", async () => {
    const detail = "llm_model: nome de modelo inválido (use letras, números e . / : _ -)";
    stubWithCalls(new Response(JSON.stringify({ detail }), { status: 422 }));
    renderAt("/configuracoes");
    fireEvent.change(await screen.findByLabelText("Modelo de IA (nome)"), { target: { value: "modelo com espaço" } });   // o navegador aceita; o servidor recusa
    fireEvent.click(screen.getByText("Salvar ajustes"));
    expect(await screen.findByText(detail)).toBeTruthy();
    expect(screen.queryByText("Configurações salvas.")).toBeNull();
  });

  it("não oferece campo para chaves de API", async () => {
    stubWithCalls(new Response("{}", { status: 200 }));
    renderAt("/configuracoes");
    await screen.findByLabelText("Consultas por investigação");
    expect(screen.queryByLabelText(/chave|api key|token/i)).toBeNull();
  });
});

describe("Fontes", () => {
  const SRC = [
    { url: "https://a.org/x", domain: "a.org", title: "Fonte A", snippet: "trecho a", retrieved_at: "2026-10-20T12:00:00", published_at: "2021-03-04T10:00:00Z", fetch_status: "ok", excerpt: "Maria Silva é professora" },
    { url: "https://b.org/y", domain: "b.org", title: "Fonte B", snippet: "trecho b", retrieved_at: "2026-10-20T12:00:00", published_at: null, fetch_status: "blocked_robots", excerpt: "" }];

  it("mostra data de publicação, estado de leitura e trecho lido", async () => {
    mockApi({ "/investigations/7": { id: 7, title: "T", status: "done", mode: "real", messages: [] }, "/investigations/7/sources": SRC });
    renderAt("/investigacoes/7/fontes");
    expect(await screen.findByText(/publicada em/)).toBeTruthy();
    expect(screen.getByText(/data de publicação não informada/)).toBeTruthy();
    expect(screen.getByText("Página lida")).toBeTruthy();
    expect(screen.getByText("Bloqueada pelo robots.txt")).toBeTruthy();
    expect(screen.getByText("Maria Silva é professora")).toBeTruthy();
    expect((screen.getByText("Fonte A", { exact: false }).closest("a") as HTMLAnchorElement).href).toBe("https://a.org/x");
  });

  it("filtra por data (usa a publicação quando existe)", async () => {
    mockApi({ "/investigations/7": { id: 7, title: "T", status: "done", mode: "real", messages: [] }, "/investigations/7/sources": SRC });
    renderAt("/investigacoes/7/fontes");
    await screen.findByText("Fonte A", { exact: false });
    fireEvent.change(screen.getByLabelText("De"), { target: { value: "2026-01-01" } });   // A foi publicada em 2021
    await waitFor(() => expect(screen.queryByText("Fonte A", { exact: false })).toBeNull());
    expect(screen.getByText("Fonte B", { exact: false })).toBeTruthy();
  });
});

describe("Acesso por senha (hospedagem)", () => {
  it("mostra o login quando o servidor exige senha e libera o app após entrar", async () => {
    let logged = false;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const path = String(url).replace(/^\/api/, "");
      const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } });
      if (path === "/health") return json(logged ? { ...HEALTH, auth_required: true, authenticated: true }
        : { status: "ok", auth_required: true, authenticated: false, auth_configured: true });
      if (path === "/auth/login") {
        if (JSON.parse(String(init?.body)).password === "certa-123456") { logged = true; return json({ authenticated: true }); }
        return json({ detail: "Senha incorreta." }, 401);
      }
      if (path === "/investigations") return json([]);
      return json({ detail: "não mockado" }, 404);
    }));
    renderAt("/");
    const input = await screen.findByLabelText("Senha");
    expect(screen.queryByText("Nenhuma investigação ainda.")).toBeNull();
    fireEvent.change(input, { target: { value: "errada" } });
    fireEvent.click(screen.getByRole("button", { name: "Entrar" }));
    expect(await screen.findByText("Senha incorreta.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Senha"), { target: { value: "certa-123456" } });
    fireEvent.click(screen.getByRole("button", { name: "Entrar" }));
    expect(await screen.findByText("Nenhuma investigação ainda.")).toBeTruthy();
  });
});
