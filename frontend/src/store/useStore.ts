import { create } from 'zustand'

export interface OrganismSummary { pokemon: string; [k: string]: unknown }

interface StudioState {
  selectedPokemon: string
  setSelectedPokemon: (name: string) => void
  organisms: OrganismSummary[]
  setOrganisms: (list: OrganismSummary[]) => void
  backendOnline: boolean | null
  setBackendOnline: (v: boolean) => void
}

export const useStore = create<StudioState>((set) => ({
  selectedPokemon: 'pikachu',
  setSelectedPokemon: (selectedPokemon) => set({ selectedPokemon }),
  organisms: [],
  setOrganisms: (organisms) => set({ organisms }),
  backendOnline: null,
  setBackendOnline: (backendOnline) => set({ backendOnline }),
}))
