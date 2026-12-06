import { NavLink, Outlet } from "react-router-dom";
import { FlaskConical, History, Home, PlusCircle, Settings } from "lucide-react";
import { api } from "../services/api";
import { useAsync } from "../hooks/useAsync";
import type { Health } from "../types";

const items = [
  { to: "/", label: "Visão geral", icon: Home, end: true },
  { to: "/nova", label: "Nova investigação", icon: PlusCircle },
  { to: "/historico", label: "Histórico", icon: History },
  { to: "/configuracoes", label: "Configurações", icon: Settings },
];

export default function AppLayout() {
  const { data: health, error } = useAsync(() => api<Health>("/health"), []);
  return (
    <div className="shell">
      <nav className="side" aria-label="Principal">
        <div className="brand"><FlaskConical size={20} /> Sophia</div>
        {items.map(({ to, label, icon: Icon, end }) => (
          <NavLink key={to} to={to} end={end} className={({ isActive }) => (isActive ? "nav active" : "nav")}>
            <Icon size={18} /><span>{label}</span>
          </NavLink>
        ))}
      </nav>
      <div className="main">
        <header className="top">
          <strong>Sophia</strong>
          <span className="muted">Pesquisa com fontes rastreáveis</span>
          <span className="spacer" />
          {health?.auth_required && <button className="btn small" onClick={() => api("/auth/logout", { method: "POST" }).then(() => window.dispatchEvent(new Event("sophia-unauthorized")))}>Sair</button>}
          {health && <span className={`pill ${health.mode}`}>{health.mode === "demo" ? "Modo demonstração" : "Pesquisa real"}</span>}
          {health && !health.search_configured && !(health.public_sources?.length) && <span className="pill warn">Pesquisa externa não configurada</span>}
        </header>
        {error && <div className="alert" role="alert">Não foi possível falar com a API ({error}). Confirme que o servidor está no ar.</div>}
        <main className="content"><Outlet /></main>
      </div>
    </div>
  );
}
