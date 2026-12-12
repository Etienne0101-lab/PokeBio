import { Link, Outlet, useLocation } from 'react-router-dom'
import { useStore } from '../store/useStore'

const NAV = [
  ['/', 'Dashboard'], ['/pokemon', 'Pokémon Database'], ['/biology', 'Biological Knowledge'],
  ['/analogues', 'Analogue Explorer'], ['/architect', 'Organism Architect'],
  ['/physiology', 'Physiology Studio'], ['/behavior', 'Behavior Studio'],
  ['/habitats', 'Habitat Builder'], ['/ecosystem', 'Ecosystem Simulator'],
  ['/ai', 'AI Research Assistant'], ['/analytics', 'Analytics'],
  ['/export', 'Export Center'], ['/projects', 'Project Manager'], ['/settings', 'Settings'],
  ['/worldforge', 'WorldForge Studio'], ['/autopoiesis', 'Autopoiesis Studio'],
  ['/evolution', 'Evolution Lab'], ['/genetics', 'Genetics Lab'],
  ['/population', 'Population Lab'], ['/personality', 'Personality Lab'],
]

export default function Layout() {
  const { pathname } = useLocation()
  const { backendOnline } = useStore()
  return (
    <div className="flex min-h-screen flex-col bg-graphite-900 md:flex-row">
      <aside className="w-full shrink-0 border-b border-graphite-700 bg-graphite-800 p-4 md:w-64 md:border-b-0 md:border-r">
        <div className="text-xl font-bold">
          <span className="text-forest-400">POKÉ</span><span className="text-electric-400">BIO</span>
          <span className="ml-2 text-xs text-gray-500">v1.0</span>
        </div>
        <p className="mt-1 text-xs text-gray-500">Physiology drives behavior. Behavior drives interactions.</p>
        <nav className="mt-4 flex flex-wrap gap-1 md:mt-6 md:block md:space-y-1">
          {NAV.map(([to, label]) => (
            <Link key={to} to={to}
              className={`block rounded px-3 py-2 text-sm ${pathname === to ? 'bg-graphite-700 text-forest-300' : 'text-gray-300 hover:bg-graphite-700'}`}>
              {label}
            </Link>
          ))}
        </nav>
        <p className="mt-6 text-xs text-gray-500">
          Backend: {backendOnline === null ? 'checking…' : backendOnline ? 'online' : 'offline (PokéAPI fallback)'}
        </p>
      </aside>
      <main className="min-w-0 flex-1 overflow-auto"><Outlet /></main>
    </div>
  )
}
