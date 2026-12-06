import { NavLink, Outlet, useParams } from "react-router-dom";
import { api } from "../services/api";
import { useAsync } from "../hooks/useAsync";
import { Async, Badge } from "../components/Status";
import type { InvestigationDetail } from "../types";

const tabs = [["", "Conversa"], ["perfil", "Perfil"], ["linha-do-tempo", "Linha do tempo"], ["fontes", "Fontes"], ["arquivos", "Arquivos"]];

export default function InvestigationShell() {
  const { id } = useParams();
  const { data, error, loading, reload } = useAsync(() => api<InvestigationDetail>(`/investigations/${id}`), [id]);
  return (
    <Async loading={loading} error={error} onRetry={reload}>
      {data && <>
        <div className="row"><h1>{data.title}</h1><Badge value={data.status} /></div>
        {data.mode === "demo" && <div className="alert demo-banner" role="status">DEMONSTRAÇÃO: todos os dados desta investigação são fictícios e não vêm de nenhuma pesquisa real.</div>}
        <div className="tabs" role="tablist">
          {tabs.map(([p, l]) => (
            <NavLink key={p} to={`/investigacoes/${id}/${p}`} end={p === ""} className={({ isActive }) => (isActive ? "tab active" : "tab")}>{l}</NavLink>
          ))}
        </div>
        <Outlet context={{ detail: data, reload }} />
      </>}
    </Async>
  );
}
