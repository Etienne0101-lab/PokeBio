// HLEE frontend contracts (mirror backend/app/hlee/core.py).
export interface HleeState { weather: string; hour: number; phase: string;
  light_intensity: number; soil_moisture: number; creek_level: number; tick: number }
export interface VegPlacement { id: string; x: number; y: number; z: number;
  layer: string; scale: number; rotation: number; growth: number }
export interface TerrainCell { x: number; z: number; height_m: number;
  terrain: string; soil_moisture: number }
export const WEATHERS = ['clear','partly_cloudy','overcast','light_rain',
  'heavy_rain','thunderstorm','fog','mist','snow']
export const QUALITIES = ['low','medium','high','ultra']
export const creekX = (z: number) => 14 * Math.sin(z / 38) + 6 * Math.sin(z / 13 + 1.7)
export function sunPosition(hour: number): [number, number, number] {
  const a = ((hour - 6) / 12) * Math.PI
  return [Math.cos(a) * 80, Math.max(4, Math.sin(a) * 70), 35]
}
export const isRain = (w: string) => ['light_rain','heavy_rain','thunderstorm'].includes(w)
