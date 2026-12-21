// Viewer camera framing: fit the model's actual rendered bounds
// (height + width + depth) into the viewport with margin.
//
// Root cause of the Gyarados clip (visual QA Lane 2): the Canvas
// camera position was set once at mount from the pre-manifest default
// height, so switching to a tall/serpentine species kept a small
// species' camera distance and the model overflowed the frame.
// Framing is now recomputed per species from audited bbox dims
// scaled exactly as OrganismModel scales the instance.
import { auditFor } from '../assets/model-audit'

export interface Framing {
  /** Rendered model dimensions in metres [width, height, depth]. */
  dims: [number, number, number]
  /** Orbit target: bounds centre height. */
  targetY: number
  /** Camera distance that fits bounds + margin at the given aspect. */
  distance: number
  minDistance: number
  maxDistance: number
}

const FAMILY_FACTOR: Record<string, number> = {
  avian: 1.1, // wingspan flare (width capped below)
  aquatic: 1.15,
  serpentine: 1.2, // undulation sweep
  floating: 1.1,
}

/** Rendered dims: mirror OrganismModel's scale (height-capped and
 *  length-capped at 1.8x display height). Falls back to a cube of
 *  display height when the species has no audit entry. */
export function renderedDims(
  species: string, displayH: number,
): [number, number, number] {
  const bbox = auditFor(species)?.grounding?.bboxDims
  if (!bbox || bbox.length < 3 || bbox.some((d) => !(d > 0))) {
    return [displayH * 0.7, displayH, displayH * 0.7]
  }
  const [x, y, z] = bbox
  const scale = Math.min(
    displayH / y, (displayH * 1.8) / Math.max(x, z))
  return [x * scale, y * scale, z * scale]
}

/** In-place locomotion circle radius, scaled to body size so a
 *  serpentine giant doesn't orbit through its own frame edge. */
export function locomotionRadius(displayH: number): number {
  return Math.min(2.6, Math.max(0.9, displayH * 0.55))
}

export function framingFor(
  species: string, displayH: number, family: string,
  aspect: number, fovDeg = 42,
): Framing {
  const dims = renderedDims(species, displayH)
  const [w, h, d] = dims
  const factor = FAMILY_FACTOR[family] ?? 1
  // Bounding-sphere radius is rotation-safe (orbit + walk circle);
  // margin keeps silhouette off the frame edges on phone aspect.
  // Bind-pose wingspan inflates width (Pidgeotto 2.2x height) while
  // idle wings fold; cap effective width so avians aren't framed tiny.
  const wEff = Math.min(w, h * 1.35) // T-pose arm span must not shrink/flatten framing
  // Long serpentine bodies (Onix depth 5.9x height) coil in place;
  // full-depth bounding sphere framed it tiny (2026-12-20 QA).
  const dEff = Math.min(d, Math.max(h, w) * 2.4)
  const radius = 0.5 * Math.hypot(wEff, h, dEff) * factor
    + Math.min(locomotionRadius(displayH), h * 0.8) * 0.75 // circle + tail sweep
  const vFov = (fovDeg * Math.PI) / 180
  const hFov = 2 * Math.atan(Math.tan(vFov / 2) * Math.max(0.3, aspect))
  const fit = radius / Math.sin(Math.min(vFov, hFov) / 2)
  const distance = Math.max(2.2, fit * 1.12)
  return {
    dims,
    targetY: h * 0.5,
    distance,
    minDistance: Math.max(0.6, radius * 0.55),
    maxDistance: Math.max(18, distance * 2.6),
  }
}
