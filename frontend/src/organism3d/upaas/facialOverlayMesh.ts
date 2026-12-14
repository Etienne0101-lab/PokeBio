// UPAAS facial overlay — real-time expressive face composited in 3D.
//
// A canvas-drawn face (facialOverlay.ts) on a transparent plane,
// anchored each frame to the head bone (or a height heuristic when no
// head bone mapped), offset to the face surface, oriented mostly with
// the organism's facing and billboarded toward the camera within a
// capped angle so it reads as part of the head, not a HUD sprite.
// Depth-tested (occluded naturally by geometry in front), depth-write
// off, faded out when the head turns away from the camera.
//
// Redraws are throttled: canvas repaint only when face parameters
// move past an epsilon or at most ~30 Hz (blink/gaze still smooth).
import * as THREE from 'three'
import { clamp, clamp01 } from './math'
import {
  drawFace, type FaceParams, type FaceStyle,
} from './facialOverlay'

const CANVAS_SIZE = 256
const MAX_BILLBOARD_RAD = 0.38 // ~22 degrees: registration over billboarding
const FADE_DOT_LOW = 0.18      // facing·toCamera below -> invisible
const FADE_DOT_HIGH = 0.55     // above -> full opacity

const _v1 = new THREE.Vector3()
const _v2 = new THREE.Vector3()
const _v3 = new THREE.Vector3()
const _q1 = new THREE.Quaternion()
const _m = new THREE.Matrix4()

export class FacialOverlayMesh {
  readonly mesh: THREE.Mesh
  private canvas: HTMLCanvasElement
  private ctx: CanvasRenderingContext2D
  private texture: THREE.CanvasTexture
  private material: THREE.MeshBasicMaterial
  private lastParams: FaceParams | null = null
  private lastDrawAt = -1
  private opacity = 0

  constructor() {
    this.canvas = document.createElement('canvas')
    this.canvas.width = CANVAS_SIZE
    this.canvas.height = CANVAS_SIZE
    const ctx = this.canvas.getContext('2d')
    if (!ctx) throw new Error('facial overlay: no 2d context')
    this.ctx = ctx
    this.texture = new THREE.CanvasTexture(this.canvas)
    this.texture.colorSpace = THREE.SRGBColorSpace
    this.texture.anisotropy = 4
    this.material = new THREE.MeshBasicMaterial({
      map: this.texture,
      transparent: true,
      depthWrite: false,
      depthTest: true,
      side: THREE.FrontSide,
      opacity: 0,
      // Sit slightly proud of the face surface without z-fighting.
      polygonOffset: true,
      polygonOffsetFactor: -2,
      polygonOffsetUnits: -2,
    })
    // Gently cylindrical plane: edges wrap back toward the head
    // surface instead of floating flat in front of the silhouette.
    const geo = new THREE.PlaneGeometry(1, 1, 16, 1)
    const pos = geo.attributes.position
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i)
      pos.setZ(i, -0.14 * Math.pow(Math.abs(x) * 2, 2))
    }
    this.mesh = new THREE.Mesh(geo, this.material)
    this.mesh.renderOrder = 20
    this.mesh.frustumCulled = false
    this.mesh.visible = false
    this.mesh.name = 'upaas-facial-overlay'
  }

  private paramsChanged(p: FaceParams): boolean {
    const q = this.lastParams
    if (!q) return true
    const eps = 0.012
    return Math.abs(p.eyeOpenLeft - q.eyeOpenLeft) > eps
      || Math.abs(p.eyeOpenRight - q.eyeOpenRight) > eps
      || Math.abs(p.pupilX - q.pupilX) > eps
      || Math.abs(p.pupilY - q.pupilY) > eps
      || Math.abs(p.browAngle - q.browAngle) > eps
      || Math.abs(p.browRaise - q.browRaise) > eps
      || Math.abs(p.mouthCurve - q.mouthCurve) > eps
      || Math.abs(p.mouthOpen - q.mouthOpen) > eps
      || Math.abs(p.blush - q.blush) > eps
      || Math.abs(p.tension - q.tension) > eps
      || Math.abs(p.puff - q.puff) > eps
  }

  /**
   * Position/orient/redraw for this frame.
   * @param headWorld  head anchor in world space
   * @param facing     organism forward, world space (unit)
   * @param up         organism up, world space (unit)
   * @param cameraPos  camera world position (null = no billboard/fade)
   * @param headWidth  face plane width in world units
   * @param baseOpacity mode-resolved opacity 0..1
   * @param planeHeight face plane height (default = width)
   * @param anchorOffset [right, up, forward] from head anchor,
   *        from measured head registration (facialOverlay.ts)
   */
  update(
    elapsed: number,
    headWorld: THREE.Vector3,
    facing: THREE.Vector3,
    up: THREE.Vector3,
    cameraPos: THREE.Vector3 | null,
    headWidth: number,
    params: FaceParams,
    style: FaceStyle,
    baseOpacity: number,
    planeHeight?: number,
    anchorOffset?: [number, number, number],
  ): void {
    if (baseOpacity <= 0.01 || headWidth <= 0) {
      this.opacity = 0
      this.mesh.visible = false
      return
    }
    // Redraw when the face actually changed (blink/gaze included),
    // capped at ~30 Hz; static expressions cost nothing per frame.
    if (this.paramsChanged(params) && elapsed - this.lastDrawAt >= 1 / 30) {
      drawFace(this.ctx, CANVAS_SIZE, params, style)
      this.texture.needsUpdate = true
      this.lastParams = { ...params }
      this.lastDrawAt = elapsed
    }

    // Facing vs camera: fade when the head turns away; billboard the
    // plane normal toward the camera within a capped angle.
    let fade = 1
    const normal = _v1.copy(facing).normalize()
    if (cameraPos) {
      const toCamera = _v2.copy(cameraPos).sub(headWorld)
      const dist = toCamera.length()
      if (dist > 1e-6) {
        toCamera.divideScalar(dist)
        const dot = normal.dot(toCamera)
        fade = clamp01((dot - FADE_DOT_LOW) / (FADE_DOT_HIGH - FADE_DOT_LOW))
        if (fade > 0) {
          const angle = Math.acos(clamp(dot, -1, 1))
          const capped = Math.min(angle, MAX_BILLBOARD_RAD)
          if (angle > 1e-4) {
            // Rotate facing toward camera by the capped amount.
            const axis = _v3.crossVectors(normal, toCamera)
            if (axis.lengthSq() > 1e-10) {
              axis.normalize()
              normal.applyAxisAngle(axis, capped)
            }
          }
        }
      }
    }
    const targetOpacity = baseOpacity * fade
    // Smooth opacity so turn-away fades instead of popping.
    this.opacity += (targetOpacity - this.opacity) * 0.35
    if (this.opacity < 0.015) {
      this.mesh.visible = false
      return
    }
    this.mesh.visible = true
    this.material.opacity = this.opacity

    // Anchor from measured registration: right/up/forward offsets
    // from the head bone to the actual face surface. The old fixed
    // 0.40-width forward push floated the plane off the head.
    const [aRight, aUp, aForward] = anchorOffset
      ?? [0, headWidth * 0.02, headWidth * 0.34]
    const right = _v3.crossVectors(up, facing).normalize()
    this.mesh.position.copy(headWorld)
      .addScaledVector(right, aRight)
      .addScaledVector(up, aUp)
      .addScaledVector(facing, aForward)
    // z scale = width so the cylindrical wrap depth scales with it.
    this.mesh.scale.set(headWidth, planeHeight ?? headWidth, headWidth)
    // Orient plane +Z along the (capped-billboard) normal, up as
    // given. Matrix4.lookAt(eye, target, up) builds basis z = eye -
    // target, so eye=normal/target=origin puts plane front (+Z)
    // along the normal.
    _m.lookAt(normal, _v2.set(0, 0, 0), up)
    _q1.setFromRotationMatrix(_m)
    this.mesh.quaternion.copy(_q1)
  }

  hide(): void {
    this.opacity = 0
    this.mesh.visible = false
  }

  dispose(): void {
    this.texture.dispose()
    this.material.dispose()
    this.mesh.geometry.dispose()
    this.mesh.removeFromParent()
  }
}
