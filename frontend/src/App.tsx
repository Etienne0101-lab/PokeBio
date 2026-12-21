import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import Layout from './components/Layout'
import Dashboard from './pages/Dashboard'
import PokemonDatabase from './pages/PokemonDatabase'
import BiologicalKnowledge from './pages/BiologicalKnowledge'
import AnalogueExplorer from './pages/AnalogueExplorer'
import OrganismArchitect from './pages/OrganismArchitect'
import PhysiologyStudio from './pages/PhysiologyStudio'
import BehaviorStudio from './pages/BehaviorStudio'
import HabitatBuilder from './pages/HabitatBuilder'
import EcosystemSimulator from './pages/EcosystemSimulator'
import AIResearchAssistant from './pages/AIResearchAssistant'
import Analytics from './pages/Analytics'
import ExportCenter from './pages/ExportCenter'
import ProjectManager from './pages/ProjectManager'
import Settings from './pages/Settings'
import WorldForgeStudio from './pages/WorldForgeStudio'
import AutopoiesisStudio from './pages/AutopoiesisStudio'
import EvolutionLab from './pages/EvolutionLab'
import GeneticsLab from './pages/GeneticsLab'
import PopulationLab from './pages/PopulationLab'
import PersonalityLab from './pages/PersonalityLab'
import Observatory from './pages/Observatory'
import Ai3dWorkshop from './pages/Ai3dWorkshop'
import LivingForest from './pages/LivingForest'
import PaiControlCenter from './pages/PaiControlCenter'
import MoveForge from './pages/MoveForge'
import LivingWorld from './pages/LivingWorld'
import Adoption from './pages/Adoption'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<Dashboard />} />
          <Route path="/pokemon" element={<PokemonDatabase />} />
          <Route path="/biology" element={<BiologicalKnowledge />} />
          <Route path="/analogues" element={<AnalogueExplorer />} />
          <Route path="/architect" element={<OrganismArchitect />} />
          <Route path="/physiology" element={<PhysiologyStudio />} />
          <Route path="/behavior" element={<BehaviorStudio />} />
          <Route path="/habitats" element={<HabitatBuilder />} />
          <Route path="/ecosystem" element={<EcosystemSimulator />} />
          <Route path="/ai" element={<AIResearchAssistant />} />
          <Route path="/analytics" element={<Analytics />} />
          <Route path="/export" element={<ExportCenter />} />
          <Route path="/projects" element={<ProjectManager />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/worldforge" element={<WorldForgeStudio />} />
          <Route path="/autopoiesis" element={<AutopoiesisStudio />} />
          <Route path="/evolution" element={<EvolutionLab />} />
          <Route path="/genetics" element={<GeneticsLab />} />
          <Route path="/population" element={<PopulationLab />} />
          <Route path="/personality" element={<PersonalityLab />} />
          <Route path="/observatory" element={<Observatory />} />
          <Route path="/workshop" element={<Ai3dWorkshop />} />
          <Route path="/living-forest" element={<LivingForest />} />
          <Route path="/pai" element={<PaiControlCenter />} />
          <Route path="/moveforge" element={<MoveForge />} />
          <Route path="/living-world" element={<LivingWorld />} />
          <Route path="/adoption" element={<Adoption />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
