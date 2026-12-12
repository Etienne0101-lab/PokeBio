// organism3d movement/physics/navigation/interaction/bridge public API.
// The renderer/animation layer consumes: SemanticAnimState +
// MovementOutput (animState, speedFraction, gaitPhase, heading) per
// organism per frame; manifests via normalizeManifest.
export * from './contracts'
export { BehaviorActionAdapter, type WorldAffordances } from './BehaviorActionAdapter'
export { AutonomousOrganisms } from './AutonomousOrganisms'
export { MovementController, type MovementOutput } from '../movement/MovementController'
export { PhysicsWorld, type PhysicsBody, type CapsuleCollider, type RayHit } from '../physics/PhysicsWorld'
export { NavGrid } from '../navigation/navGrid'
export { SpatialHash } from '../navigation/spatialHash'
export * as steering from '../navigation/steering'
export { SensoryInterface, type SensedEntity } from '../interaction/SensoryInterface'
