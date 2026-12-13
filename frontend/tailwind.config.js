/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        graphite: { 900: '#0d1117', 800: '#161b22', 700: '#21262d', 600: '#30363d', 500: '#484f58' },
        forest: { 600: '#238636', 500: '#2ea043', 400: '#3fb950', 300: '#56d364' },
        electric: { 300: '#79c0ff', 400: '#58a6ff', 500: '#1f6feb', 600: '#1158c7' },
      },
    },
  },
  plugins: [],
}
