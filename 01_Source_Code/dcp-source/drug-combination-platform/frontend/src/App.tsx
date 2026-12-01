import { Route, Routes } from 'react-router-dom';
import { AppShell } from '@/components/layout/AppShell';
import { DashboardPage } from '@/pages/Dashboard';
import { NewAnalysisPage } from '@/pages/NewAnalysis';
import { AnalysisListPage } from '@/pages/AnalysisList';
import { AnalysisWorkspace } from '@/pages/AnalysisWorkspace';
import { ModelsPage } from '@/pages/ModelsPage';
import { OverviewSection } from '@/pages/sections/Overview';
import { PkSection, PdSection, FormulationSection } from '@/pages/sections/PkPd';
import { ToxicitySection } from '@/pages/sections/Toxicity';
import {
  EvidenceSection,
  GraphSection,
  ReportSection,
} from '@/pages/sections/GraphEvidenceReport';
import { Banner } from '@/components/ui/primitives';

export default function App() {
  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/new" element={<NewAnalysisPage />} />
        <Route path="/analyses" element={<AnalysisListPage />} />
        <Route path="/analyses/:id" element={<AnalysisWorkspace />}>
          <Route index element={<OverviewSection />} />
          <Route path="pk" element={<PkSection />} />
          <Route path="pd" element={<PdSection />} />
          <Route path="toxicity" element={<ToxicitySection />} />
          <Route path="formulation" element={<FormulationSection />} />
          <Route path="graph" element={<GraphSection />} />
          <Route path="evidence" element={<EvidenceSection />} />
          <Route path="report" element={<ReportSection />} />
        </Route>
        <Route path="/models" element={<ModelsPage />} />
        <Route
          path="*"
          element={
            <Banner tone="caution" title="Page not found">
              The requested view does not exist.
            </Banner>
          }
        />
      </Routes>
    </AppShell>
  );
}
