import { useEffect, useState } from 'react'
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
  ['/observatory', 'Communication Observatory'], ['/workshop', 'AI 3D Workshop'], ['/living-forest', 'Living Forest (HLEE)'], ['/pai', 'PAI Control Center'], ['/moveforge', 'MoveForge'], ['/living-world', 'Living World (LWEE)'], ['/adoption', 'Adoption & Sanctuary (PASN)'],
]

/** Stamp of the JS bundle actually loaded (hashed filename), so a
 *  stale phone tab/cache is visible at a glance: compare with the
 *  latest deployed bundle name. Dev server serves /src/main.tsx. */
function buildStamp(): string {
  if (typeof document === 'undefined') return 'dev'
  const src = document
    .querySelector('script[src*="/assets/"]')
    ?.getAttribute('src') ?? ''
  const name = src.split('/').pop() ?? ''
  return name.replace(/^index-/, '').replace(/\.js$/, '') || 'dev'
}

export default function Layout() {
  const { pathname } = useLocation()
  const { backendOnline } = useStore()
  const [menuOpen, setMenuOpen] = useState(false)
  // Close the phone menu on navigation.
  useEffect(() => { setMenuOpen(false) }, [pathname])
  useEffect(() => {
    if (!menuOpen) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setMenuOpen(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [menuOpen])
  const [stamp] = useState(buildStamp)
  const currentLabel = NAV.find(([to]) => to === pathname)?.[1] ?? 'PokeBio'
  const backendText = backendOnline === null ? 'checking…'
    : backendOnline ? 'online' : 'offline (PokéAPI fallback)'
  const backendDot = backendOnline === null ? 'bg-amber-400'
    : backendOnline ? 'bg-forest-400' : 'bg-red-400'

  const navLinks = (onNavigate?: () => void) => NAV.map(([to, label]) => (
    <Link key={to} to={to} onClick={onNavigate}
      aria-current={pathname === to ? 'page' : undefined}
      className={`block rounded px-3 py-2 text-sm ${pathname === to ? 'bg-graphite-700 text-forest-300' : 'text-gray-300 hover:bg-graphite-700'}`}>
      {label}
    </Link>
  ))

  return (
    <div className="flex min-h-screen flex-col bg-graphite-900 md:flex-row">
      {/* Phone: compact top bar + collapsible menu (was ~5 wrapped rows). */}
      <header className="sticky top-0 z-40 border-b border-graphite-700 bg-graphite-800 md:hidden">
        <div className="flex min-w-0 items-center gap-2 px-3 py-2.5">
          <div className="shrink-0 text-lg font-bold">
            <span className="text-forest-400">POKÉ</span><span className="text-electric-400">BIO</span>
          </div>
          <span className="min-w-0 flex-1 truncate text-sm text-gray-400">{currentLabel}</span>
          <span className="flex shrink-0 items-center gap-1.5 text-xs text-gray-500"
            title={`Backend: ${backendText}`}>
            <span className={`h-2 w-2 rounded-full ${backendDot}`} aria-hidden />
            <span className="sr-only">Backend {backendText}</span>
          </span>
          <button type="button" onClick={() => setMenuOpen((o) => !o)}
            aria-expanded={menuOpen} aria-label={menuOpen ? 'Close navigation menu' : 'Open navigation menu'}
            className="shrink-0 rounded border border-graphite-600 px-3 py-1.5 text-sm text-gray-200">
            {menuOpen ? '✕ Close' : '☰ Menu'}
          </button>
        </div>
        {menuOpen && (
          <nav className="max-h-[70vh] overflow-y-auto border-t border-graphite-700 px-2 py-2"
            aria-label="Primary">
            <div className="grid grid-cols-2 gap-1">
              {navLinks(() => setMenuOpen(false))}
            </div>
            <p className="px-3 pb-1 pt-3 text-xs text-gray-500">Backend: {backendText} · build {stamp}</p>
          </nav>
        )}
      </header>

      {/* Desktop sidebar — unchanged. */}
      <aside className="hidden w-64 shrink-0 border-r border-graphite-700 bg-graphite-800 p-4 md:block">
        <div className="text-xl font-bold">
          <span className="text-forest-400">POKÉ</span><span className="text-electric-400">BIO</span>
          <span className="ml-2 text-xs text-gray-500">v1.0</span>
        </div>
        <p className="mt-1 text-xs text-gray-500">Physiology drives behavior. Behavior drives interactions.</p>
        <nav className="mt-6 space-y-1">{navLinks()}</nav>
        <p className="mt-6 text-xs text-gray-500">Backend: {backendText}</p>
        <p className="mt-1 text-xs text-gray-600" title="Loaded JS bundle — if this does not match the latest deploy, hard-refresh">build {stamp}</p>
      </aside>

      <main className="min-w-0 flex-1 overflow-auto"><Outlet /></main>
    </div>
  )
}
