// MovementController — kinematic locomotion per family. Consumes a
// desired XZ velocity (steering output) + goal/animation intent and
// produces body velocity, heading, and the semantic animation state +
// speed the animation controller should play. Family rules:
//   ground (bipedal/quadrupedal/insectoid/plant/amorphous/multi_limb):
//     terrain-height following, walk/run by speed fraction
//   avian: takeoff → cruise altitude → landing/perch arcs
//   aquatic: swim at/below water surface, depth bounds, breach hop
//   serpentine: undulation phase output for procedural body animation
//   floating: hover bob + drift
// Velocity/turn limits scale with body size; energy gates run/fly.
import type {
  LocomotionFamily, ModelManifest, SemanticAnimState, Vec3,
} from '../bridge/contracts'
import type { Vel2 } from '../navigation/steering'

export interface MovementOutput {
  velocity: Vec3
  heading: number          // radians, atan2(vx, vz) convention
  animState: SemanticAnimState
  speedMps: number
  speedFraction: number    // 0..1 of family max — drives clip blend
  /** Procedural phase (serpentine undulation / wingbeat / hover bob),
   *  radians, advances with distance travelled. */
  gaitPhase: number
  airborne: boolean
}

interface FamilyParams {
  walkMps: number; runMps: number; turnRadPerS: number; accelMps2: number
}

const FAMILY: Record<LocomotionFamily, FamilyParams> = {
  bipedal:     { walkMps: 1.6, runMps: 4.5, turnRadPerS: 3.2, accelMps2: 6 },
  quadrupedal: { walkMps: 1.8, runMps: 6.0, turnRadPerS: 2.6, accelMps2: 7 },
  avian:       { walkMps: 1.2, runMps: 9.0, turnRadPerS: 2.2, accelMps2: 5 },
  serpentine:  { walkMps: 1.4, runMps: 3.5, turnRadPerS: 1.8, accelMps2: 4 },
  aquatic:     { walkMps: 1.5, runMps: 5.5, turnRadPerS: 2.0, accelMps2: 4 },
  insectoid:   { walkMps: 1.0, runMps: 3.0, turnRadPerS: 3.6, accelMps2: 8 },
  plant:       { walkMps: 0.6, runMps: 1.4, turnRadPerS: 1.6, accelMps2: 2.5 },
  floating:    { walkMps: 1.2, runMps: 3.2, turnRadPerS: 2.4, accelMps2: 3 },
  multi_limb:  { walkMps: 1.3, runMps: 3.8, turnRadPerS: 2.8, accelMps2: 5 },
  amorphous:   { walkMps: 0.8, runMps: 1.8, turnRadPerS: 2.0, accelMps2: 2 },
}

export class MovementController {
  private vel: Vel2 = [0, 0]
  private heading = 0
  private gaitPhase = 0
  private altitude = 0        // metres above ground/water reference
  private flightMode: 'ground' | 'takeoff' | 'cruise' | 'landing' | 'perched' = 'ground'
  readonly params: FamilyParams

  constructor(private manifest: ModelManifest) {
    const base = FAMILY[manifest.locomotionFamily]
    // Larger bodies move faster in absolute terms, turn slower.
    const scale = Math.max(0.6, Math.min(2.2, Math.sqrt(manifest.scaleM)))
    this.params = {
      walkMps: base.walkMps * scale,
      runMps: base.runMps * scale,
      turnRadPerS: base.turnRadPerS / scale,
      accelMps2: base.accelMps2 * scale,
    }
  }

  get family(): LocomotionFamily { return this.manifest.locomotionFamily }
  get isAirborne(): boolean {
    return this.family === 'floating' ||
      (this.family === 'avian' && this.flightMode !== 'ground' && this.flightMode !== 'perched')
  }

  /**
   * @param desiredVel steering output (m/s, XZ)
   * @param intent     semantic state the behaviour layer wants
   * @param groundY    terrain height at current position
   * @param waterY     water surface height (-Infinity if no water)
   * @param energy     0..1 physiology gate (run/fly need energy)
   */
  update(
    dt: number, pos: Vec3, desiredVel: Vel2,
    intent: SemanticAnimState, groundY: number, waterY: number,
    energy = 1,
  ): MovementOutput {
    const stepDt = Math.min(dt, 0.05)
    const fam = this.family
    const wantsMove = Math.hypot(desiredVel[0], desiredVel[1]) > 0.05
    const canExert = energy > 0.12
    let maxSpeed = canExert ? this.params.runMps : this.params.walkMps
    if (intent === 'flee' && canExert) maxSpeed = this.params.runMps * 1.15

    // --- vertical / mode logic per family ---
    let targetAltitude = 0
    let anim: SemanticAnimState = intent
    if (fam === 'avian') {
      const wantFly = intent === 'fly' || intent === 'flee' ||
        (wantsMove && Math.hypot(desiredVel[0], desiredVel[1]) > this.params.walkMps * 1.4)
      if (this.flightMode === 'ground' && wantFly && canExert) this.flightMode = 'takeoff'
      if (this.flightMode === 'takeoff' && this.altitude > 5) this.flightMode = 'cruise'
      if ((this.flightMode === 'cruise' || this.flightMode === 'takeoff') &&
        (intent === 'perch' || intent === 'idle' || intent === 'sleep' || !wantsMove)) {
        this.flightMode = 'landing'
      }
      if (this.flightMode === 'landing' && this.altitude <= 0.05) {
        this.flightMode = intent === 'perch' ? 'perched' : 'ground'
        this.altitude = 0
      }
      if (this.flightMode === 'perched' && wantFly) this.flightMode = 'takeoff'
      targetAltitude = this.flightMode === 'cruise' ? 9
        : this.flightMode === 'takeoff' ? 9 : 0
      if (this.isAirborne) anim = this.flightMode === 'landing' ? 'fly' : 'fly'
      else if (this.flightMode === 'perched') anim = 'perch'
    } else if (fam === 'floating') {
      targetAltitude = 0.42 + Math.sin(this.gaitPhase * 0.5) * 0.08 // small labelled hover
      if (!wantsMove && intent !== 'sleep') anim = 'idle'
    } else if (fam === 'aquatic') {
      const inWater = waterY > -Infinity && groundY < waterY
      // Swim just below surface; breach arc when fleeing/playing.
      targetAltitude = inWater ? Math.max(groundY, waterY - this.manifest.scaleM * 0.55) - groundY : 0
      if (inWater && wantsMove) anim = 'swim'
      if (inWater && (intent === 'play' || intent === 'flee')) {
        targetAltitude += Math.max(0, Math.sin(this.gaitPhase)) * this.manifest.scaleM * 0.8
      }
    }

    const climbRate = fam === 'avian' ? 3.2 : 2.0
    const altDelta = Math.max(-climbRate * stepDt,
      Math.min(climbRate * stepDt, targetAltitude - this.altitude))
    this.altitude = Math.max(0, this.altitude + altDelta)
    const vy = stepDt > 0 ? altDelta / stepDt : 0

    // --- horizontal: turn-rate + acceleration limits ---
    const desiredSpeed = Math.min(maxSpeed, Math.hypot(desiredVel[0], desiredVel[1]))
    let tx = 0; let tz = 0
    if (desiredSpeed > 0.01) {
      const desiredHeading = Math.atan2(desiredVel[0], desiredVel[1])
      let turn = desiredHeading - this.heading
      while (turn > Math.PI) turn -= Math.PI * 2
      while (turn < -Math.PI) turn += Math.PI * 2
      const maxTurn = this.params.turnRadPerS * stepDt
      this.heading += Math.max(-maxTurn, Math.min(maxTurn, turn))
      // Slow down while turning sharply (natural arcs, no strafing).
      const align = Math.max(0.25, Math.cos(turn))
      tx = Math.sin(this.heading) * desiredSpeed * align
      tz = Math.cos(this.heading) * desiredSpeed * align
    }
    const dvx = tx - this.vel[0]; const dvz = tz - this.vel[1]
    const dv = Math.hypot(dvx, dvz)
    const maxDv = this.params.accelMps2 * stepDt
    if (dv > maxDv && dv > 1e-6) {
      this.vel = [this.vel[0] + (dvx / dv) * maxDv, this.vel[1] + (dvz / dv) * maxDv]
    } else {
      this.vel = [tx, tz]
    }

    const speed = Math.hypot(this.vel[0], this.vel[1])
    this.gaitPhase += (speed * stepDt) / Math.max(0.4, this.manifest.scaleM) * Math.PI

    // --- semantic animation state from actual motion ---
    if (intent === 'sleep') anim = 'sleep'
    else if (fam !== 'avian' && fam !== 'aquatic') {
      if (speed < 0.08) anim = ['feed', 'drink', 'display', 'play', 'investigate', 'react', 'idle'].includes(intent) ? intent : 'idle'
      else if (intent === 'flee') anim = 'flee'
      else anim = speed > this.params.walkMps * 1.25 ? 'run' : 'walk'
    } else if (speed < 0.08 && !this.isAirborne && anim !== 'perch') {
      anim = ['feed', 'drink', 'display', 'play', 'investigate', 'react', 'idle'].includes(intent) ? intent : 'idle'
    }

    const baseY = fam === 'aquatic' && waterY > -Infinity
      ? Math.max(groundY, waterY - this.manifest.scaleM * 0.55)
      : groundY
    void pos; void baseY
    return {
      velocity: [this.vel[0], vy, this.vel[1]],
      heading: this.heading,
      animState: anim,
      speedMps: speed,
      speedFraction: Math.min(1, speed / this.params.runMps),
      gaitPhase: this.gaitPhase,
      airborne: this.isAirborne,
    }
  }

  /** Current altitude offset above ground reference (renderer Y). */
  get altitudeM(): number { return this.altitude }
  get currentHeading(): number { return this.heading }
}
