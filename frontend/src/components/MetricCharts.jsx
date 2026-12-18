import { useMemo } from 'react'
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import { fmtFull, fmtNum, fmtTick } from '../format'
import { Icon } from './Icons'

const SEV_COLOR = { high: '#f43f5e', medium: '#f59e0b', low: '#38bdf8' }
const fmtTime = fmtTick

const tooltipStyle = {
  background: 'rgba(8, 13, 24, 0.95)',
  border: '1px solid rgba(56, 189, 248, 0.30)',
  borderRadius: 11,
  fontSize: 12,
  color: '#f8fafc',
  boxShadow: '0 12px 32px rgba(0, 0, 0, 0.5)',
  backdropFilter: 'blur(12px)',
}

function ChartCard({ id, title, unit, data, dataKey, name, color, markers, latestValue }) {
  const min = data.length ? data[0].t : 0
  const max = data.length ? data[data.length - 1].t : 0
  const visible = markers.filter((m) => m.t >= min && m.t <= max)
  const gradId = `grad-${id}`

  return (
    <div className="card chart-card">
      <div className="chart-head">
        <div className="chart-title">
          <span className="swatch" style={{ background: color, borderRadius: '50%' }} />
          {title} <span className="unit">{unit}</span>
        </div>
        <div className="chart-latest">{latestValue}</div>
      </div>
      <ResponsiveContainer width="100%" height={190}>
        <AreaChart data={data} margin={{ top: 8, right: 12, bottom: 2, left: -12 }}>
          <defs>
            <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor={color} stopOpacity={0.34} />
              <stop offset="95%" stopColor={color} stopOpacity={0.02} />
            </linearGradient>
          </defs>
          <CartesianGrid stroke="rgba(148, 163, 184, 0.09)" strokeDasharray="3 3" vertical={false} />
          <XAxis
            dataKey="t"
            type="number"
            domain={['dataMin', 'dataMax']}
            tickFormatter={fmtTime}
            tick={{ fill: '#94a3b8', fontSize: 11 }}
            stroke="rgba(148, 163, 184, 0.16)"
            minTickGap={44}
          />
          <YAxis tick={{ fill: '#94a3b8', fontSize: 11 }} stroke="rgba(148, 163, 184, 0.16)" width={50} />
          <Tooltip
            contentStyle={tooltipStyle}
            labelFormatter={(v) => `${fmtFull(v)} IST`}
            formatter={(v) => [v, name]}
          />
          {visible.map((m) => (
            <ReferenceLine key={m.id} x={m.t} stroke={m.color} strokeDasharray="4 4" strokeWidth={1.4} strokeOpacity={0.85} />
          ))}
          <Area
            type="monotone"
            dataKey={dataKey}
            name={name}
            stroke={color}
            strokeWidth={2.2}
            fill={`url(#${gradId})`}
            dot={false}
            activeDot={{ r: 4, strokeWidth: 2, stroke: '#050810', fill: color }}
            isAnimationActive={false}
            connectNulls
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}

export default function MetricCharts({ metrics, alerts }) {
  const data = useMemo(
    () =>
      metrics.map((m) => ({
        t: new Date(m.timestamp).getTime(),
        latency_ms: m.latency_ms,
        error_rate_pct: m.error_rate_pct,
        requests_per_min: m.requests_per_min,
        cpu_pct: m.cpu_pct,
        memory_pct: m.memory_pct,
        requests: m.requests,
      })),
    [metrics],
  )

  const markers = useMemo(
    () =>
      alerts.map((a) => ({
        id: a.id,
        t: new Date(a.event_ts).getTime(),
        color: SEV_COLOR[a.severity] || '#94a3b8',
      })),
    [alerts],
  )

  const stats = useMemo(() => {
    if (data.length === 0) return null
    const avg = (k) => data.reduce((s, d) => s + (Number(d[k]) || 0), 0) / data.length
    const peak = (k) => Math.max(...data.map((d) => Number(d[k]) || 0))
    const last = data[data.length - 1]
    const prev = data[data.length - 2] || last
    const delta = (k) => (Number(last[k]) || 0) - (Number(prev[k]) || 0)
    const fmtDelta = (k, digits = 0, suffix = '') => {
      const d = delta(k)
      const sign = d > 0 ? '+' : ''
      return `${sign}${fmtNum(d, digits)}${suffix}`
    }
    return {
      avgLatency: avg('latency_ms'), peakLatency: peak('latency_ms'),
      avgErr: avg('error_rate_pct'), peakErr: peak('error_rate_pct'),
      avgRpm: avg('requests_per_min'), peakRpm: peak('requests_per_min'),
      avgReq: avg('requests'), peakReq: peak('requests'),
      avgCpu: avg('cpu_pct'), peakCpu: peak('cpu_pct'),
      avgMem: avg('memory_pct'), peakMem: peak('memory_pct'),
      dLatency: fmtDelta('latency_ms', 0, ' ms'),
      dErr: fmtDelta('error_rate_pct', 2, '%'),
      dRpm: fmtDelta('requests_per_min', 0),
      dReq: fmtDelta('requests', 0),
      dCpu: fmtDelta('cpu_pct', 1, '%'),
      dMem: fmtDelta('memory_pct', 1, '%'),
    }
  }, [data])

  if (data.length === 0) {
    return (
      <div className="card">
        <div className="empty empty-state">
          <div className="empty-title">Waiting for live telemetry…</div>
          <div>The simulator autostarts with the backend. Charts will stream automatically on the next 3s tick.</div>
        </div>
      </div>
    )
  }

  const last = data[data.length - 1]
  const matrix = [
    { name: 'Latency', current: `${fmtNum(last.latency_ms, 0)} ms`, avg: `${fmtNum(stats.avgLatency, 0)} ms`, peak: `${fmtNum(stats.peakLatency, 0)} ms`, delta: stats.dLatency, tone: last.latency_ms > 700 ? 'danger' : last.latency_ms > 300 ? 'warn' : 'ok' },
    { name: 'Error rate', current: `${fmtNum(last.error_rate_pct, 2)}%`, avg: `${fmtNum(stats.avgErr, 2)}%`, peak: `${fmtNum(stats.peakErr, 2)}%`, delta: stats.dErr, tone: last.error_rate_pct > 8 ? 'danger' : last.error_rate_pct > 3 ? 'warn' : 'ok' },
    { name: 'Traffic (RPM)', current: `${fmtNum(last.requests_per_min, 0)} rpm`, avg: `${fmtNum(stats.avgRpm, 0)} rpm`, peak: `${fmtNum(stats.peakRpm, 0)} rpm`, delta: stats.dRpm, tone: last.requests_per_min < 200 ? 'warn' : 'ok' },
    { name: 'Requests / tick', current: `${fmtNum(last.requests, 0)}`, avg: `${fmtNum(stats.avgReq, 1)}`, peak: `${fmtNum(stats.peakReq, 0)}`, delta: stats.dReq, tone: 'ok' },
    { name: 'CPU utilization', current: `${fmtNum(last.cpu_pct, 1)}%`, avg: `${fmtNum(stats.avgCpu, 1)}%`, peak: `${fmtNum(stats.peakCpu, 1)}%`, delta: stats.dCpu, tone: last.cpu_pct > 88 ? 'danger' : last.cpu_pct > 75 ? 'warn' : 'ok' },
    { name: 'Memory usage', current: `${fmtNum(last.memory_pct, 1)}%`, avg: `${fmtNum(stats.avgMem, 1)}%`, peak: `${fmtNum(stats.peakMem, 1)}%`, delta: stats.dMem, tone: last.memory_pct > 86 ? 'danger' : last.memory_pct > 75 ? 'warn' : 'ok' },
  ]

  return (
    <div className="charts-wrap">
      <div className="section-head">
        <div>
          <div className="section-title">Live Telemetry Streams</div>
          <div className="hint">Rolling {data.length} points · vertical markers pinpoint anomaly detections.</div>
        </div>
        <div className="marker-legend">
          <span className="legend-item"><span className="swatch swatch-high" />high</span>
          <span className="legend-item"><span className="swatch swatch-medium" />medium</span>
          <span className="legend-item"><span className="swatch swatch-low" />low</span>
        </div>
      </div>

      <div className="charts-grid charts-grid-6">
        <ChartCard id="lat" title="Latency" unit="ms" data={data} markers={markers} dataKey="latency_ms" name="Latency (ms)" color="#fb923c" latestValue={`${fmtNum(last.latency_ms, 0)} ms`} />
        <ChartCard id="err" title="Error rate" unit="%" data={data} markers={markers} dataKey="error_rate_pct" name="Error %" color="#f43f5e" latestValue={`${fmtNum(last.error_rate_pct, 2)}%`} />
        <ChartCard id="rpm" title="Throughput" unit="req / min" data={data} markers={markers} dataKey="requests_per_min" name="Req/min" color="#22d3ee" latestValue={`${fmtNum(last.requests_per_min, 0)} rpm`} />
        <ChartCard id="req" title="Tick volume" unit="req / 3s" data={data} markers={markers} dataKey="requests" name="Requests" color="#818cf8" latestValue={`${fmtNum(last.requests, 0)} / tick`} />
        <ChartCard id="cpu" title="CPU" unit="%" data={data} markers={markers} dataKey="cpu_pct" name="CPU %" color="#10b981" latestValue={`${fmtNum(last.cpu_pct, 1)}%`} />
        <ChartCard id="mem" title="Memory" unit="%" data={data} markers={markers} dataKey="memory_pct" name="Memory %" color="#a78bfa" latestValue={`${fmtNum(last.memory_pct, 1)}%`} />
      </div>

      <div className="card">
        <div className="card-head">
          <span className="card-title-group"><Icon name="activity" size={16} />Signal Baseline Matrix</span>
          <span className="hint">Current vs rolling window ({data.length} points)</span>
        </div>
        <div className="matrix-wrap">
          <table className="matrix-table">
            <thead>
              <tr>
                <th>Signal</th>
                <th>Current</th>
                <th>Rolling Avg</th>
                <th>Peak</th>
                <th>Tick Delta</th>
                <th>Health</th>
              </tr>
            </thead>
            <tbody>
              {matrix.map((r) => (
                <tr key={r.name}>
                  <td style={{ fontWeight: 600 }}>{r.name}</td>
                  <td className="mono">{r.current}</td>
                  <td className="mono">{r.avg}</td>
                  <td className="mono">{r.peak}</td>
                  <td className={`mono ${r.delta.startsWith('+') ? 'delta-up' : r.delta.startsWith('-') ? 'delta-down' : ''}`}>{r.delta}</td>
                  <td><span className={`matrix-status tone-${r.tone}`}>{r.tone === 'ok' ? 'normal' : r.tone}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
