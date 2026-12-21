import { useEffect, useMemo, useRef, useState } from 'react'
import { Canvas, useFrame } from '@react-three/fiber'
import { OrbitControls } from '@react-three/drei'
import * as THREE from 'three'
import { OrganismModel } from '../organism3d/rendering/OrganismModel'
import { WEATHERS, QUALITIES, creekX, sunPosition, isRain, BROOKLYN,
  type HleeState, type VegPlacement, type TerrainCell,
  type LiveWeather, type Affinity } from '../features/environment/hlee'

const api = (p: string, init?: RequestInit) =>
  fetch(`/api/v1${p}`, init).then(r => { if (!r.ok) throw new Error(p); return r.json() })

function Terrain({ cells, n }: { cells: TerrainCell[]; n: number }) {
  const geo = useMemo(() => {
    const g = new THREE.PlaneGeometry(120, 120, n - 1, n - 1)
    g.rotateX(-Math.PI / 2)
    const pos = g.attributes.position, colors: number[] = []
    const palette: Record<string, THREE.Color> = {
      water: new THREE.Color('#2e5d4f'), wet_bank: new THREE.Color('#5d6b3a'),
      rocky_outcrop: new THREE.Color('#7a766c'), moist_forest_floor: new THREE.Color('#2f5d33'),
      hillside: new THREE.Color('#3c6b38'), ridge: new THREE.Color('#4a7a40'),
      forest_floor: new THREE.Color('#35663a') }
    for (let i = 0; i < pos.count; i++) {
      const c = cells[i]; if (!c) continue
      pos.setY(i, c.height_m)
      const col = palette[c.terrain] ?? palette.forest_floor
      colors.push(col.r, col.g, col.b)
    }
    g.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3))
    g.computeVertexNormals(); return g
  }, [cells, n])
  return <mesh geometry={geo} receiveShadow>
    <meshStandardMaterial vertexColors roughness={1} /></mesh>
}

function Vegetation({ veg, wind }: { veg: VegPlacement[]; wind: number }) {
  const canopy = useRef<THREE.InstancedMesh>(null!)
  const trunk = useRef<THREE.InstancedMesh>(null!)
  const ground = useRef<THREE.InstancedMesh>(null!)
  const trees = veg.filter(v => v.layer !== 'ground')
  const shrubs = veg.filter(v => v.layer === 'ground')
  useFrame(({ clock }) => {
    const t = clock.elapsedTime, m = new THREE.Matrix4(), q = new THREE.Quaternion(),
      e = new THREE.Euler(), s = new THREE.Vector3(), p = new THREE.Vector3()
    trees.forEach((v, i) => {
      const sway = Math.sin(t * 1.1 + v.x) * 0.02 * wind
      e.set(sway, v.rotation, sway); q.setFromEuler(e)
      const h = (v.layer === 'canopy' ? 7 : 3.6) * v.scale * v.growth
      p.set(v.x, v.y + h * 0.72, v.z); s.set(v.scale * 2.2, h * 0.62, v.scale * 2.2)
      m.compose(p, q, s); canopy.current?.setMatrixAt(i, m)
      p.set(v.x, v.y + h * 0.3, v.z); s.set(v.scale * .32, h * .6, v.scale * .32)
      m.compose(p, q, s); trunk.current?.setMatrixAt(i, m)
    })
    shrubs.forEach((v, i) => {
      e.set(0, v.rotation, Math.sin(t * 2 + v.z) * .05 * wind); q.setFromEuler(e)
      p.set(v.x, v.y + .45 * v.scale, v.z); s.set(v.scale, v.scale, v.scale)
      m.compose(p, q, s); ground.current?.setMatrixAt(i, m)
    })
    ;[canopy, trunk, ground].forEach(r => { if (r.current) r.current.instanceMatrix.needsUpdate = true })
  })
  return <group>
    <instancedMesh ref={canopy} args={[undefined, undefined, Math.max(1, trees.length)]} castShadow>
      <coneGeometry args={[1, 1, 7]} /><meshStandardMaterial color="#2e6b34" roughness={1} /></instancedMesh>
    <instancedMesh ref={trunk} args={[undefined, undefined, Math.max(1, trees.length)]}>
      <cylinderGeometry args={[.5, .7, 1, 6]} /><meshStandardMaterial color="#5a4230" roughness={1} /></instancedMesh>
    <instancedMesh ref={ground} args={[undefined, undefined, Math.max(1, shrubs.length)]}>
      <coneGeometry args={[.8, .9, 6]} /><meshStandardMaterial color="#4a8a44" roughness={1} /></instancedMesh>
  </group>
}

function Water({ level }: { level: number }) {
  const ref = useRef<THREE.Mesh>(null!)
  const geo = useMemo(() => {
    const pts: THREE.Vector3[] = []
    for (let z = -58; z <= 58; z += 4) pts.push(new THREE.Vector3(creekX(z), -2.45 + level * .5, z))
    return new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 60, 2.6, 8, false)
  }, [level])
  useFrame(({ clock }) => {
    const mat = ref.current?.material as THREE.MeshStandardMaterial
    if (mat) mat.opacity = .62 + Math.sin(clock.elapsedTime * 2) * .08 })
  return <group>
    <mesh ref={ref} geometry={geo}><meshStandardMaterial color="#3a7ca5" transparent
      opacity={.65} roughness={.15} metalness={.1} /></mesh>
    <mesh position={[34, -2.5 + level * .5, 30]} rotation={[-Math.PI / 2, 0, 0]}>
      <circleGeometry args={[13, 28]} />
      <meshStandardMaterial color="#3a7ca5" transparent opacity={.65} roughness={.15} /></mesh>
  </group>
}

function Rain({ heavy, snow = false }: { heavy: boolean; snow?: boolean }) {
  const ref = useRef<THREE.Points>(null!)
  const geo = useMemo(() => {
    const n = heavy ? 2500 : 1000, arr = new Float32Array(n * 3)
    for (let i = 0; i < n; i++) { arr[i*3] = (Math.random()-.5)*110;
      arr[i*3+1] = Math.random()*35; arr[i*3+2] = (Math.random()-.5)*110 }
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.BufferAttribute(arr, 3)); return g }, [heavy])
  useFrame((_, dt) => { if (ref.current) {
    ref.current.position.y -= dt * (snow ? 4 : 22)
    if (ref.current.position.y < -35) ref.current.position.y = 0 } })
  return <points ref={ref} geometry={geo}>
    <pointsMaterial color={snow ? "#ffffff" : "#bcd6e8"} size={snow ? .22 : .14} transparent opacity={.8} /></points>
}

const CAST: [string, [number, number, number], string][] = [
  ['pikachu', [-18, 0.63, 8], 'walk'], ['bulbasaur', [-9, 0.61, -3], 'idle'],
  ['pidgeotto', [12, -0.62, -10], 'idle'], ['squirtle', [26, -1.85, 22], 'idle'],
  ['gyarados', [34, -2.2, 30], 'swim']]

export default function LivingForest() {
  const [state, setState] = useState<HleeState | null>(null)
  const [cells, setCells] = useState<TerrainCell[]>([])
  const [veg, setVeg] = useState<VegPlacement[]>([])
  const [weather, setWeather] = useState('clear')
  const [quality, setQuality] = useState('medium')
  const [ctx, setCtx] = useState<any>(null)
  const [ai, setAi] = useState<any>(null)
  const [audio, setAudio] = useState(false)
  const [mode, setMode] = useState<'live' | 'simulated'>('live')
  const [live, setLive] = useState<LiveWeather | null>(null)
  const [loc, setLoc] = useState(BROOKLYN)
  const [aff, setAff] = useState<Record<string, Affinity>>({})
  const audioRef = useRef<{ ctx: AudioContext; gain: GainNode } | null>(null)
  const load = async (q = quality) => {
    const [st, te, ve] = await Promise.all([api('/hlee/status'),
      api('/hlee/terrain?n=49'), api(`/hlee/vegetation?quality=${q}`)])
    setState(st.state); setWeather(st.state.weather); setAi(st.ai)
    setCells(te.cells); setVeg(ve.placements)
    setCtx(await api('/hlee/context?x=-18&z=8&organism_id=pikachu'))
  }
  const loadLive = async (l = loc) => {
    const w: LiveWeather = await api(
      `/hlee/weather?lat=${l.lat}&lon=${l.lon}&label=${encodeURIComponent(l.label)}`)
    setLive(w)
    if (w.weather && w.state) { setWeather(w.weather); setState(w.state) }
    const a = await api(`/hlee/affinity?species=${CAST.map(c => c[0]).join(',')}`)
    setAff(Object.fromEntries(a.results.map((r: Affinity) => [r.species, r])))
    setCtx(await api('/hlee/context?x=-18&z=8&species=pikachu'))
  }
  useEffect(() => { load().then(() => loadLive()).catch(() => {}) }, [])
  useEffect(() => {  // real-time refresh while live mode is on
    if (mode !== 'live') return
    const id = setInterval(() => loadLive().catch(() => {}), 5 * 60 * 1000)
    return () => clearInterval(id)
  }, [mode, loc])
  const useGeolocation = () => navigator.geolocation?.getCurrentPosition(pos => {
    const l = { lat: +pos.coords.latitude.toFixed(4),
      lon: +pos.coords.longitude.toFixed(4), label: 'Your location' }
    setLoc(l); setMode('live'); loadLive(l).catch(() => {})
  }, () => {})
  const advance = async (w?: string) => {
    const s = await api('/hlee/advance', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ hours: 1, weather: w ?? weather }) })
    setState(s); setCtx(await api('/hlee/context?x=-18&z=8&organism_id=pikachu')) }
  const toggleAudio = () => {
    if (!audioRef.current) {
      const ctx = new AudioContext(), gain = ctx.createGain(); gain.gain.value = .04
      const buf = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate)
      const d = buf.getChannelData(0); let last = 0
      for (let i = 0; i < d.length; i++) { const w = Math.random()*2-1
        last = (last + .02*w)/1.02; d[i] = last*3 }
      const src = ctx.createBufferSource(); src.buffer = buf; src.loop = true
      const f = ctx.createBiquadFilter(); f.type = 'lowpass'; f.frequency.value = 700
      src.connect(f).connect(gain).connect(ctx.destination); src.start()
      audioRef.current = { ctx, gain }
    }
    const a = audioRef.current
    if (audio) a.ctx.suspend(); else a.ctx.resume()
    setAudio(!audio) }
  const hour = state?.hour ?? 9, sun = sunPosition(hour)
  const foggy = ['fog','mist','sandstorm'].includes(weather)
  const windScale = mode === 'live' && live?.wind_kmh != null
    ? Math.max(.3, Math.min(3, live.wind_kmh / 18))
    : weather === 'thunderstorm' ? 2.4 : isRain(weather) ? 1.4 : .7
  return <div className="p-4 space-y-3">
    <h1 className="text-2xl font-bold">Living Forest — HLEE</h1>
    <p className="text-sm opacity-80">Hyperrealistic Living Environment Engine reference
      habitat: seeded terrain, layered instanced vegetation, creek + pond, weather and
      day/night, EIL spatial context feeding OSIA/physiology/UPAAS. Modelled simulation;
      vegetation/water are procedural approximations, not photogrammetry or fluid sim.</p>
    <div className="flex flex-wrap gap-2 items-center">
      <button onClick={() => { setMode('live'); loadLive().catch(() => {}) }}
        className={mode === 'live' ? 'bg-sky-700 rounded px-3 py-1' : 'bg-neutral-700 rounded px-3 py-1'}>
        Live weather</button>
      <button onClick={() => setMode('simulated')}
        className={mode === 'simulated' ? 'bg-sky-700 rounded px-3 py-1' : 'bg-neutral-700 rounded px-3 py-1'}>
        Simulated</button>
      <button onClick={useGeolocation} className="bg-neutral-700 rounded px-3 py-1">
        Use my location</button>
      <select value={weather} disabled={mode === 'live'} onChange={e => { setWeather(e.target.value); advance(e.target.value) }}
        className="bg-neutral-800 rounded px-2 py-1">
        {WEATHERS.map(w => <option key={w}>{w}</option>)}</select>
      <select value={quality} onChange={e => { setQuality(e.target.value); load(e.target.value) }}
        className="bg-neutral-800 rounded px-2 py-1">
        {QUALITIES.map(q => <option key={q}>{q}</option>)}</select>
      <button onClick={() => advance()} className="bg-emerald-700 rounded px-3 py-1">Advance 1h</button>
      <button onClick={toggleAudio} className="bg-neutral-700 rounded px-3 py-1">
        {audio ? 'Mute' : 'Forest audio (synthesized)'}</button>
      {state && <span className="text-sm">{state.phase} · {hour.toFixed(0)}:00 ·
        soil moisture {(state.soil_moisture*100).toFixed(0)}% ·
        creek {(state.creek_level*100).toFixed(0)}%</span>}
    </div>
    {mode === 'live' && live && <div className="text-sm bg-sky-950 rounded p-3">
      <b>{live.location.label}</b> · {live.condition ?? 'provider unreachable'} ·
      {' '}{live.temperature_c}°C (feels {live.apparent_temperature_c}°C) ·
      humidity {live.humidity != null ? `${Math.round(live.humidity * 100)}%` : '—'} ·
      wind {live.wind_kmh} km/h (gusts {live.wind_gusts_kmh}) ·
      precip {live.precipitation_mm} mm · cloud {live.cloud_cover}%
      <div className="opacity-70">{live.label} · observed {live.observed_at}
        {live.cached ? ' · cached' : ''} · conditions: {live.conditions.join(', ') || '—'}</div>
      {live.forecast_hourly.length > 0 && <div className="opacity-80">
        Next hours: {live.forecast_hourly.slice(0, 6).map(f =>
          `${f.time.slice(11, 16)} ${f.condition} ${f.temperature_c}°C` +
          (f.precipitation_probability != null ? ` (${f.precipitation_probability}%)` : '')
        ).join(' · ')}</div>}
    </div>}
    <div style={{ height: '68vh' }} className="rounded overflow-hidden">
      <Canvas shadows camera={{ position: [26, 18, 38], fov: 50 }} dpr={[1, 1.75]}>
        <color attach="background" args={[hour < 6 || hour > 19 ? '#101826' :
          foggy ? '#b8c4bc' : '#a8c8e0']} />
        <fog attach="fog" args={['#b8c4bc', foggy ? 18 : 70, foggy ? 75 : 190]} />
        <ambientLight intensity={.25 + (state?.light_intensity ?? .8) * .5} />
        <directionalLight position={sun} intensity={.4 + (state?.light_intensity ?? .8) * 1.6}
          castShadow shadow-mapSize={[1024, 1024]} />
        {cells.length > 0 && <Terrain cells={cells} n={49} />}
        <Vegetation veg={veg} wind={windScale} />
        <Water level={state?.creek_level ?? .45} />
        {isRain(weather) && <Rain heavy={weather !== 'light_rain'} />}
        {weather === 'snow' && <Rain heavy={false} snow />}
        {CAST.map(([sp, pos, beh]) => {
          const a = aff[sp]
          const sheltering = !!a && a.modifiers.shelter_seeking > .5 && beh !== 'swim'
          const b = sheltering ? 'idle' : beh
          return <OrganismModel key={sp} species={sp}
            position={pos} behavior={b}
            velocity={b === 'walk' ? .8 * (a?.modifiers.activity ?? 1) : 0}
            semanticState={b === 'walk' ? 'walk' : 'idle'} /> })}
        <OrbitControls maxPolarAngle={Math.PI / 2.05} maxDistance={110} />
      </Canvas>
    </div>
    {ctx && <div className="text-sm bg-neutral-900 rounded p-3">
      <b>EIL context — Pikachu:</b> {ctx.temperature_c}°C · humidity {(ctx.humidity*100).toFixed(0)}% ·
      light {(ctx.light_intensity*100).toFixed(0)}% · terrain {ctx.terrain_type} ·
      water proximity {(ctx.nearby_water*100).toFixed(0)}% ·
      shelter {(ctx.shelter_availability*100).toFixed(0)}% ·
      food {(ctx.food_availability*100).toFixed(0)}%
      {ctx.hazards?.length ? ` · hazards: ${ctx.hazards.join(', ')}` : ''}
      <div className="opacity-70">{ctx.label}</div></div>}
    {Object.keys(aff).length > 0 && <div className="text-sm bg-neutral-900 rounded p-3">
      <b>Weather affinity</b> <span className="opacity-70">(types/abilities vs
      current conditions; modelled simulation parameters)</span>
      <div className="flex flex-wrap gap-2 mt-2">
        {CAST.map(([sp]) => { const a = aff[sp]; if (!a) return null
          const col = a.affinity_score >= .15 ? 'bg-emerald-800' :
            a.affinity_score <= -.15 ? 'bg-red-900' : 'bg-neutral-700'
          return <span key={sp} title={a.reasons.join('; ') || 'no strong weather interaction'}
            className={`${col} rounded px-2 py-1`}>
            {sp} ({a.types.join('/')}) {a.affinity_score >= 0 ? '+' : ''}
            {a.affinity_score.toFixed(2)} {a.band}
            {a.modifiers.speed_boost ? ' · speed↑' : ''}
            {a.modifiers.shelter_seeking > .5 ? ' · sheltering' : ''}</span> })}
      </div></div>}
    {ai && <p className="text-xs opacity-70">HLEE_API: {ai.configured ?
      `configured via ${ai.key_env_name}` : 'not configured in runtime (labelled local fallback)'}</p>}
  </div>
}
