// Canvas overlay rendering a MoveForge effect over the 3D viewer for
// the execution duration. Presentation only; the organism animation is
// driven through the viewer's SemanticState context.
import { useEffect, useRef } from 'react'
import { particlesAt, type MoveEffect } from './effects'

export default function MoveEffectOverlay(
  { effect, runId }: { effect: MoveEffect | null; runId: number }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const canvas = ref.current
    if (!canvas || !effect) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    let raf = 0
    const start = performance.now()
    const dur = effect.duration_s * 1000
    const draw = (now: number) => {
      const t = (now - start) / dur
      const { width: w, height: h } = canvas
      ctx.clearRect(0, 0, w, h)
      if (t >= 1) return
      if (effect.kind === 'beam') {
        ctx.strokeStyle = effect.color
        ctx.globalAlpha = 0.75 * Math.sin(Math.min(1, t) * Math.PI)
        ctx.lineWidth = 3 + effect.intensity * 9
        ctx.beginPath()
        ctx.moveTo(w * 0.38, h * 0.47)
        ctx.lineTo(w * (0.38 + Math.min(1, t * 1.6) * 0.55), h * 0.47)
        ctx.stroke()
      }
      ctx.fillStyle = effect.color
      for (const p of particlesAt(effect, t, runId)) {
        ctx.globalAlpha = p.alpha
        ctx.beginPath()
        ctx.arc(p.x * w, p.y * h, p.r, 0, Math.PI * 2)
        ctx.fill()
      }
      ctx.globalAlpha = 1
      raf = requestAnimationFrame(draw)
    }
    raf = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(raf)
  }, [effect, runId])
  if (!effect) return null
  return (
    <canvas ref={ref} width={720} height={520} aria-hidden
      className="pointer-events-none absolute inset-0 h-full w-full" />
  )
}
