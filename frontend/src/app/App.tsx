import { Route, Routes } from "react-router-dom";
import AppLayout from "../layouts/AppLayout";
import InvestigationShell from "../layouts/InvestigationShell";
import Overview from "../pages/Overview";
import NewInvestigation from "../pages/NewInvestigation";
import Workspace from "../pages/Workspace";
import Profile from "../pages/Profile";
import Timeline from "../pages/Timeline";
import Sources from "../pages/Sources";
import Files from "../pages/Files";
import HistoryPage from "../pages/History";
import SettingsPage from "../pages/Settings";
import AuthGate from "../components/AuthGate";

export default function App() {
  return (
    <AuthGate>
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<Overview />} />
        <Route path="nova" element={<NewInvestigation />} />
        <Route path="historico" element={<HistoryPage />} />
        <Route path="configuracoes" element={<SettingsPage />} />
        <Route path="investigacoes/:id" element={<InvestigationShell />}>
          <Route index element={<Workspace />} />
          <Route path="perfil" element={<Profile />} />
          <Route path="linha-do-tempo" element={<Timeline />} />
          <Route path="fontes" element={<Sources />} />
          <Route path="arquivos" element={<Files />} />
        </Route>
        <Route path="*" element={<p className="muted">Página não encontrada.</p>} />
      </Route>
    </Routes>
    </AuthGate>
  );
}
