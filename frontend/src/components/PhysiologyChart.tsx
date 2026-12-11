// ECharts physiology trajectory chart.
import ReactECharts from 'echarts-for-react'

export function PhysiologyChart({ trajectory = [] as { energy: number; hunger: number; hydration: number; fatigue: number }[] }) {
  const option = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    legend: { data: ['energy', 'hunger', 'hydration', 'fatigue'], textStyle: { color: '#e6edf3' } },
    xAxis: { type: 'category', data: trajectory.map((_, i) => i) },
    yAxis: { type: 'value', min: 0, max: 1 },
    series: (['energy', 'hunger', 'hydration', 'fatigue'] as const).map((k) => ({
      name: k, type: 'line', data: trajectory.map((t) => t[k]),
    })),
  }
  return <ReactECharts option={option} style={{ height: 320 }} />
}
