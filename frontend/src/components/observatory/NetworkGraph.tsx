// Relationship network — directional SVG graph.
//
// Layout is a small deterministic force simulation (seeded circle +
// repulsion/spring iterations in useMemo): same data → same picture,
// no animation loop, no extra dependency. Edge colour encodes the
// dominant relationship valence (trust/affection green, hostility/
// fear red); arrowheads show direction because relationships are
// asymmetric by design.
import { useMemo, useState } from 'react'
import { speciesColor } from '../../visualization/worldTypes'
import {
  edgeColor, edgeStrength, edgeWeight, type NetworkEdge, type NetworkNode,
} from '../../lib/social'

const W = 640
const H = 440
const MAX_NODES = 60
const MAX_EDGES = 400
const LABEL_HUBS = 8

interface Placed extends NetworkNode { x: number; y: number; r: number }

function layout(nodes: NetworkNode[], edges: NetworkEdge[]): Placed[] {
  const shown = [...nodes].sort((a, b) => b.degree - a.degree).slice(0, MAX_NODES)
  const idx = new Map(shown.map((n, i) => [n.id, i]))
  const maxDegree = Math.max(1, ...shown.map((n) => n.degree))
  const pts = shown.map((n, i) => {
    // Golden-angle spiral: spread seeds, no grid/circle clumping.
    const angle = i * 2.399963
    const radius = Math.min(W, H) * 0.46 * Math.sqrt((i + 0.5) / Math.max(1, shown.length))
    return {
      ...n,
      x: W / 2 + Math.cos(angle) * radius * (W / Math.min(W, H)) * 0.72,
      y: H / 2 + Math.sin(angle) * radius,
      r: 5 + 9 * Math.sqrt(n.degree / maxDegree),
    }
  })
  const links = edges
    .map((e) => [idx.get(e.source), idx.get(e.target)] as const)
    .filter(([a, b]) => a !== undefined && b !== undefined) as [number, number][]
  // Deterministic relaxation: repulsion + springs + gentle centring.
  for (let iter = 0; iter < 180; iter++) {
    const fx = new Float64Array(pts.length)
    const fy = new Float64Array(pts.length)
    for (let i = 0; i < pts.length; i++) {
      for (let j = i + 1; j < pts.length; j++) {
        let dx = pts[i].x - pts[j].x
        let dy = pts[i].y - pts[j].y
        let d2 = dx * dx + dy * dy
        if (d2 < 1) { dx = (i - j) || 1; dy = 1; d2 = 2 }
        const f = 5200 / d2
        const d = Math.sqrt(d2)
        fx[i] += (dx / d) * f; fy[i] += (dy / d) * f
        fx[j] -= (dx / d) * f; fy[j] -= (dy / d) * f
      }
    }
    for (const [a, b] of links) {
      const dx = pts[b].x - pts[a].x
      const dy = pts[b].y - pts[a].y
      const d = Math.max(1, Math.hypot(dx, dy))
      const f = (d - 110) * 0.012
      fx[a] += (dx / d) * f; fy[a] += (dy / d) * f
      fx[b] -= (dx / d) * f; fy[b] -= (dy / d) * f
    }
    for (let i = 0; i < pts.length; i++) {
      fx[i] += (W / 2 - pts[i].x) * 0.004
      fy[i] += (H / 2 - pts[i].y) * 0.004
      pts[i].x = Math.max(26, Math.min(W - 26, pts[i].x + Math.max(-6, Math.min(6, fx[i]))))
      pts[i].y = Math.max(26, Math.min(H - 26, pts[i].y + Math.max(-6, Math.min(6, fy[i]))))
    }
  }
  return pts
}

export default function NetworkGraph({
  nodes, edges, selectedId, onSelect,
}: {
  nodes: NetworkNode[]
  edges: NetworkEdge[]
  selectedId: string | null
  onSelect: (id: string) => void
}) {
  const [hoverId, setHoverId] = useState<string | null>(null)
  const placed = useMemo(() => layout(nodes, edges), [nodes, edges])
  const byId = useMemo(() => new Map(placed.map((p) => [p.id, p])), [placed])
  const induced = edges.filter((e) => byId.has(e.source) && byId.has(e.target))
  // Strongest bonds first; selected organism's edges always kept.
  const shownEdges = [...induced]
    .sort((a, b) => edgeStrength(b) - edgeStrength(a))
    .filter((e, i) => i < MAX_EDGES || e.source === selectedId || e.target === selectedId)
  const hubIds = useMemo(() => new Set(
    [...placed].sort((a, b) => b.degree - a.degree).slice(0, LABEL_HUBS).map((p) => p.id)),
  [placed])
  const truncated = nodes.length > MAX_NODES

  if (placed.length === 0) {
    return (
      <p className="text-sm text-gray-400">
        No relationship network yet — relationships form from repeated
        interactions once social intelligence is active in the simulation.
      </p>
    )
  }

  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img"
        aria-label="Directional relationship network">
        <defs>
          {['#4caf50', '#ef5350', '#9e9e9e'].map((c) => (
            <marker key={c} id={`arrow-${c.slice(1)}`} viewBox="0 0 10 10"
              refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M 0 0 L 10 5 L 0 10 z" fill={c} />
            </marker>
          ))}
        </defs>
        {shownEdges.map((e, i) => {
          const a = byId.get(e.source)!
          const b = byId.get(e.target)!
          const color = edgeColor(e.vector)
          const dim = selectedId && e.source !== selectedId && e.target !== selectedId
          // Shorten the line so the arrowhead lands on the node rim.
          const dx = b.x - a.x
          const dy = b.y - a.y
          const d = Math.max(1, Math.hypot(dx, dy))
          const x2 = b.x - (dx / d) * (b.r + 3)
          const y2 = b.y - (dy / d) * (b.r + 3)
          return (
            <line key={`${e.source}->${e.target}-${i}`}
              x1={a.x} y1={a.y} x2={x2} y2={y2}
              stroke={color} strokeWidth={edgeWeight(e.vector)}
              strokeOpacity={dim ? 0.05 : 0.1 + edgeStrength(e) * 0.65}
              markerEnd={`url(#arrow-${color.slice(1)})`}>
              <title>{`${a.label} → ${b.label}${e.types.length ? ` (${e.types.join(', ')})` : ''}`}</title>
            </line>
          )
        })}
        {placed.map((p) => (
          <g key={p.id} onClick={() => onSelect(p.id)} className="cursor-pointer"
            role="button" tabIndex={0} aria-label={`Inspect ${p.label}`}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault(); onSelect(p.id)
              }
            }}
            onMouseEnter={() => setHoverId(p.id)} onMouseLeave={() => setHoverId(null)}>
            {/* Invisible fat hit target: drawn nodes are only a few
                px wide once the 640-wide viewBox scales to a phone. */}
            <circle cx={p.x} cy={p.y} r={Math.max(p.r, 18)} fill="transparent" />
            <circle cx={p.x} cy={p.y} r={p.r}
              fill={speciesColor(p.species ?? '')}
              stroke={selectedId === p.id ? '#ffffff' : '#1f2937'}
              strokeWidth={selectedId === p.id ? 2.5 : 1.5} />
            {(hubIds.has(p.id) || selectedId === p.id || hoverId === p.id) && (
              <text x={p.x} y={p.y + p.r + 12} textAnchor="middle"
                fontSize="11" fontWeight={selectedId === p.id ? 700 : 400}
                fill="#e5e7eb" stroke="#111827" strokeWidth="3" paintOrder="stroke">
                {p.label}
              </text>
            )}
            <title>{`${p.label} · ${p.degree} relationships`}</title>
          </g>
        ))}
      </svg>
      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-400">
        <span><span className="text-green-400">→</span> trust / affection</span>
        <span><span className="text-red-400">→</span> hostility / fear</span>
        <span><span className="text-gray-400">→</span> neutral / familiarity</span>
        <span>Node size = relationship count · tap a node to inspect</span>
        {truncated && <span>Showing {placed.length} most-connected of {nodes.length} organisms · {shownEdges.length} strongest of {edges.length} relationships</span>}
        {selectedId && !byId.has(selectedId) && (
          <span className="text-amber-300">Selected organism is outside the {MAX_NODES} most-connected shown — it is still in the inspector.</span>
        )}
      </div>
    </div>
  )
}
