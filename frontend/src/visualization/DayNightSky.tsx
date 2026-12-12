// DayNightSky — three.js sky, fog, lights, sun/moon and stars driven
// by the shared day/night engine. Reads the mutable live state in
// useFrame (no React re-renders); colours/intensities arrive already
// lerped, so dawn/dusk transitions are fluid. One star geometry,
// created once. Render inside a Canvas.
import { useEffect, useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import { liveDayNight, livePalette, useDayNightLoop } from '../lib/daynight'

export function DayNightSky({ radius = 170 }: { radius?: number }) {
  const ambient = useRef<THREE.AmbientLight>(null)
  const sun = useRef<THREE.DirectionalLight>(null)
  const sunBall = useRef<THREE.Mesh>(null)
  const moonBall = useRef<THREE.Mesh>(null)
  const stars = useRef<THREE.Points>(null)
  const starMaterial = useRef<THREE.PointsMaterial>(null)

  useEffect(() => useDayNightLoop(), [])

  const starGeometry = useMemo(() => {
    const count = 420
    const positions = new Float32Array(count * 3)
    // Deterministic pseudo-random dome (seeded LCG) — stable across mounts.
    let seed = 1234567
    const rand = () => {
      seed = (seed * 1103515245 + 12345) % 2147483648
      return seed / 2147483648
    }
    for (let i = 0; i < count; i++) {
      const theta = rand() * Math.PI * 2
      const phi = Math.acos(rand() * 0.95) // upper dome
      const r = radius * 1.6
      positions[i * 3] = r * Math.sin(phi) * Math.cos(theta)
      positions[i * 3 + 1] = r * Math.cos(phi) + 4
      positions[i * 3 + 2] = r * Math.sin(phi) * Math.sin(theta)
    }
    const geo = new THREE.BufferGeometry()
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3))
    return geo
  }, [radius])

  useEffect(() => () => starGeometry.dispose(), [starGeometry])

  useFrame(({ scene }) => {
    const dn = liveDayNight
    const pal = livePalette
    if (!(scene.background instanceof THREE.Color)) {
      scene.background = new THREE.Color(pal.skyTop)
    }
    ;(scene.background as THREE.Color).set(pal.skyTop)
    if (!(scene.fog instanceof THREE.Fog)) {
      scene.fog = new THREE.Fog(pal.fog, radius * 0.9, radius * 2.6)
    }
    scene.fog.color.set(pal.fog)
    if (ambient.current) {
      ambient.current.intensity = pal.ambientIntensity
      ambient.current.color.set(pal.ambientColor)
    }
    // Sun arc: rises east (-x) 06:00, peaks noon, sets west 18:00.
    const angle = ((dn.simTimeHours - 6) / 12) * Math.PI
    const sunPos: [number, number, number] = [
      -Math.cos(angle) * radius, Math.sin(angle) * radius * 0.75, -radius * 0.45,
    ]
    if (sun.current) {
      sun.current.intensity = pal.sunIntensity
      sun.current.color.set(pal.sunColor)
      // At night the same light becomes moonlight from the moon's side.
      const moonAngle = angle + Math.PI
      sun.current.position.set(
        dn.solarElevation >= -0.05 ? sunPos[0] : -Math.cos(moonAngle) * radius,
        Math.max(12, Math.abs(Math.sin(angle)) * radius * 0.75),
        -radius * 0.45,
      )
    }
    if (sunBall.current) {
      sunBall.current.position.set(...sunPos)
      const mat = sunBall.current.material as THREE.MeshBasicMaterial
      mat.color.set(pal.sunColor)
      mat.opacity = Math.max(0, Math.min(1, (dn.solarElevation + 0.18) * 2.2))
    }
    if (moonBall.current) {
      moonBall.current.position.set(-sunPos[0], -sunPos[1] * 0.8 + 10, -radius * 0.45)
      const mat = moonBall.current.material as THREE.MeshBasicMaterial
      mat.opacity = Math.max(0, Math.min(1, (-dn.solarElevation + 0.1) * 2))
    }
    if (starMaterial.current) {
      starMaterial.current.opacity = Math.max(0, Math.min(0.95, (0.35 - dn.lightLevel) * 2.4))
    }
    if (stars.current) stars.current.visible = dn.lightLevel < 0.4
  })

  return (
    <group>
      <ambientLight ref={ambient} intensity={0.55} />
      <directionalLight ref={sun} position={[60, 80, 40]} intensity={1.1} />
      <mesh ref={sunBall}>
        <sphereGeometry args={[radius * 0.045, 16, 16]} />
        <meshBasicMaterial color="#ffd54f" transparent fog={false} />
      </mesh>
      <mesh ref={moonBall}>
        <sphereGeometry args={[radius * 0.032, 16, 16]} />
        <meshBasicMaterial color="#e8eaf6" transparent fog={false} />
      </mesh>
      <points ref={stars} geometry={starGeometry}>
        <pointsMaterial
          ref={starMaterial}
          color="#ffffff" size={1.6} sizeAttenuation={false}
          transparent opacity={0} depthWrite={false} fog={false}
        />
      </points>
    </group>
  )
}
