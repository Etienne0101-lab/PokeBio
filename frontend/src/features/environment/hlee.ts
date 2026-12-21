// HLEE frontend contracts (mirror backend/app/hlee/core.py).
export interface HleeState { weather: string; hour: number; phase: string;
  light_intensity: number; soil_moisture: number; creek_level: number; tick: number }
export interface VegPlacement { id: string; x: number; y: number; z: number;
  layer: string; scale: number; rotation: number; growth: number }
export interface TerrainCell { x: number; z: number; height_m: number;
  terrain: string; soil_moisture: number }
export const WEATHERS = ['clear','partly_cloudy','overcast','light_rain',
  'heavy_rain','thunderstorm','fog','mist','snow','sandstorm']
export const QUALITIES = ['low','medium','high','ultra']
export const creekX = (z: number) => 14 * Math.sin(z / 38) + 6 * Math.sin(z / 13 + 1.7)
export function sunPosition(hour: number): [number, number, number] {
  const a = ((hour - 6) / 12) * Math.PI
  return [Math.cos(a) * 80, Math.max(4, Math.sin(a) * 70), 35]
}
export const isRain = (w: string) => ['light_rain','heavy_rain','thunderstorm'].includes(w)
export interface LiveWeather { source: string; provider: string;
  location: { lat: number; lon: number; label: string; timezone?: string };
  observed_at: string | null; weather: string | null; condition: string | null;
  is_day?: boolean; temperature_c?: number; apparent_temperature_c?: number;
  humidity?: number; precipitation_mm?: number; cloud_cover?: number;
  wind_kmh?: number; wind_gusts_kmh?: number; conditions: string[];
  forecast_hourly: { time: string; weather: string; condition: string;
    temperature_c: number; precipitation_probability: number | null }[];
  cached?: boolean; label: string; state?: HleeState }
export interface Affinity { species: string; types: string[]; abilities: string[];
  hidden_abilities: string[]; affinity_score: number; band: string;
  reasons: string[]; modifiers: { comfort: number; activity: number;
    hydration_rate: number; thermal_stress: number; foraging: number;
    shelter_seeking: number; speed_boost: boolean } }
export const BROOKLYN = { lat: 40.6782, lon: -73.9442, label: 'Brooklyn, NY' }
