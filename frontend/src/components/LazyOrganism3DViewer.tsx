// Lazy wrapper: three.js viewer chunk loads only on pages/sections
// that show it, keeping the main bundle lean on phones.
import { Suspense, lazy } from 'react'
import type { Organism3DViewerProps } from '../organism3d/viewer/Organism3DViewer'

const Organism3DViewer = lazy(
  () => import('../organism3d/viewer/Organism3DViewer'))

export type { Organism3DViewerProps }

export default function LazyOrganism3DViewer(props: Organism3DViewerProps) {
  return (
    <Suspense fallback={(
      <div className="rounded border border-graphite-700 bg-graphite-800 p-4 text-sm text-gray-400">
        Loading interactive 3D viewer…
      </div>
    )}>
      <Organism3DViewer {...props} />
    </Suspense>
  )
}
