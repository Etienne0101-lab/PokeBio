// Authored-alpha preservation for organism materials.
//
// Diagnosis (Stephen screenshot, 2026-12-20): Gastly rendered as an
// opaque purple blob — solid spiky gas, face not reading. Its GLB
// gas materials are alphaMode BLEND with alpha in the texture, but
// the sleep/death material effect forced EVERY material to
// transparent=false / opacity=1 while awake, clobbering the authored
// blend state catalog-wide (any BLEND/MASK species: gastly, koffing,
// mr-mime's barrier, wings, membranes...). State opacity must
// MULTIPLY the authored opacity, never replace it, and authored
// transparency must survive every state.

export interface AuthoredAlpha {
  /** glTF alphaMode BLEND (three.js material.transparent). */
  transparent: boolean
  /** Authored base-colour alpha (material.opacity at load). */
  opacity: number
  /** glTF alphaMode MASK cutoff (material.alphaTest), 0 = none. */
  alphaTest: number
}

export interface ResolvedAlpha {
  opacity: number
  transparent: boolean
  /** BLEND surfaces must not write depth: double-sided gas with
   *  depthWrite self-occludes into a solid spiky shell and hides
   *  the opaque core/face behind it. MASK keeps depthWrite so
   *  cutout silhouettes stay crisp. */
  depthWrite: boolean
  /** Transparent pass ordering: gas/membranes draw after the
   *  opaque core so the face reads through the cloud. */
  renderOrder: number
}

export function authoredAlphaOf(mat: {
  transparent: boolean
  opacity: number
  alphaTest?: number
}): AuthoredAlpha {
  return {
    transparent: mat.transparent,
    opacity: Math.min(1, Math.max(0, mat.opacity)),
    alphaTest: mat.alphaTest ?? 0,
  }
}

/** Species gas/smoke opacity scale. Gastly's BLEND gas is several
 *  overlapping double-sided layers; at authored alpha the stack
 *  reads near-solid and hides the black core face (2026-12-20
 *  screenshot + QA crop). Scaling the gas layer lets the modelled
 *  face read through. Weezing's smoke material ships opaque
 *  (alphaMode absent) despite being smoke. */
export function translucentScaleFor(
  species: string,
  materialName: string,
  authored: AuthoredAlpha,
): { scale: number; forceTransparent: boolean } {
  const s = species.toLowerCase()
  if (s === 'gastly' && authored.transparent) {
    return { scale: 0.55, forceTransparent: false }
  }
  if (s === 'weezing' && /smoke/i.test(materialName)) {
    return { scale: 0.6, forceTransparent: true }
  }
  return { scale: 1, forceTransparent: false }
}

/** Resolve material alpha for a life-state opacity multiplier
 *  (1 awake, 0.75 asleep, 0.3 dead). Pure; selftested. */
export function resolveMaterialAlpha(
  authored: AuthoredAlpha,
  stateOpacity: number,
): ResolvedAlpha {
  const state = Math.min(1, Math.max(0, stateOpacity))
  const opacity = authored.opacity * state
  const transparent = authored.transparent || opacity < 1
  return {
    opacity,
    transparent,
    depthWrite: !authored.transparent,
    renderOrder: authored.transparent ? 10 : 0,
  }
}
