import { useMemo, useState } from 'react'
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

const SEV_COLOR = { high: '#ef4444', medium: '#f59e0b', low: '#3b82f6' }
const fmtTime = fmtTick

const tooltipStyle = {
  background: '#111318',
  border: '1px solid #323746',
  borderRadius: 8,
  fontSize: 12,
  color: '#f4f4f5',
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
          <span className="swatch" style={{ background: color }} />
          {title} <span className="unit">{unit}</span>
        </div>
        <div className="chart-latest">{latestValue}</div>
      </div>
      <ResponsiveContainer width="100%" height={185}>
        <AreaChart data={data} syncId="sentinel-metrics" margin={{ top: 6, right: 10, bottom: 2, left: -12 }}>
          <defs>
            <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor={color} stopOpacity={0.22} />
              <stop offset="95%" stopColor={color} stopOpacity={0.01} />
            </linearGradient>
          </defs>
          <CartesianGrid stroke="#23262f" strokeDasharray="3 3" vertical={false} />
          <XAxis
            dataKey="t"
            type="number"
            domain={['dataMin', 'dataMax']}
            tickFormatter={fmtTime}
            tick={{ fill: '#8e95a2', fontSize: 11 }}
            stroke="#23262f"
            minTickGap={44}
          />
          <YAxis tick={{ fill: '#8e95a2', fontSize: 11 }} stroke="#23262f" width={48} />
          <Tooltip
            contentStyle={tooltipStyle}
            labelFormatter={(v) => `${fmtFull(v)} IST`}
            formatter={(v) => [v, name]}
          />
          {visible.map((m) => (
            <ReferenceLine key={m.id} x={m.t} stroke={m.color} strokeDasharray="4 4" strokeWidth={1.3} strokeOpacity={0.85} />
          ))}
          <Area
            type="monotone"
            dataKey={dataKey}
            name={name}
            stroke={color}
            strokeWidth={1.9}
            fill={`url(#${gradId})`}
            dot={false}
            activeDot={{ r: 3.5, strokeWidth: 1.5, stroke: '#090a0d', fill: color }}
            isAnimationActive={false}
            connectNulls
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}

export default function MetricCharts({ metrics, alerts, paused, onTogglePause }) {
  const [windowPts, setWindowPts] = useState(120)

  const data = useMemo(() => {
    const sliced = metrics.slice(-windowPts)
    return sliced.map((m) => ({
      t: new Date(m.timestamp).getTime(),
      latency_ms: m.latency_ms,
      error_rate_pct: m.error_rate_pct,
      requests_per_min: m.requests_per_min,
      cpu_pct: m.cpu_pct,
      memory_pct: m.memory_pct,
      requests: m.requests,
    }))
  }, [metrics, windowPts])

  const markers = useMemo(
    () =>
      alerts.map((a) => ({
        id: a.id,
        t: new Date(a.event_ts).getTime(),
        color: SEV_COLOR[a.severity] || '#8e95a2',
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
          <div className="empty-title">Waiting for metrics…</div>
          <div>Charts will populate automatically on the next 3-second tick.</div>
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
          <div className="section-title">Metrics</div>
          <div className="hint">Synchronized hover across {data.length} points · vertical markers indicate anomaly alerts.</div>
        </div>
        <div className="head-actions">
          <div className="marker-legend" style={{ marginRight: 6 }}>
            <span className="legend-item"><span className="swatch swatch-high" />high</span>
            <span className="legend-item"><span className="swatch swatch-medium" />medium</span>
            <span className="legend-item"><span className="swatch swatch-low" />low</span>
          </div>
          <div className="filter-pills">
            {[30, 60, 120].map((n) => (
              <button key={n} type="button" className={`chip-btn ${windowPts === n ? 'active' : ''}`} onClick={() => setWindowPts(n)}>
                {n} pts
              </button>
            ))}
          </div>
          {onTogglePause && (
            <button type="button" className={`btn btn-small ${paused ? 'btn-accent' : 'btn-ghost'}`} onClick={onTogglePause}>
              <Icon name={paused ? 'play' : 'stop'} size={12} />{paused ? 'Resume' : 'Pause'}
            </button>
          )}
        </div>
      </div>

      <div className="charts-grid">
        <ChartCard id="lat" title="Latency" unit="ms" data={data} markers={markers} dataKey="latency_ms" name="Latency (ms)" color="#f59e0b" latestValue={`${fmtNum(last.latency_ms, 0)} ms`} />
        <ChartCard id="err" title="Error rate" unit="%" data={data} markers={markers} dataKey="error_rate_pct" name="Error %" color="#ef4444" latestValue={`${fmtNum(last.error_rate_pct, 2)}%`} />
        <ChartCard id="rpm" title="Throughput" unit="req / min" data={data} markers={markers} dataKey="requests_per_min" name="Req/min" color="#3b82f6" latestValue={`${fmtNum(last.requests_per_min, 0)} rpm`} />
        <ChartCard id="req" title="Tick volume" unit="req / 3s" data={data} markers={markers} dataKey="requests" name="Requests" color="#14b8a6" latestValue={`${fmtNum(last.requests, 0)} / tick`} />
        <ChartCard id="cpu" title="CPU" unit="%" data={data} markers={markers} dataKey="cpu_pct" name="CPU %" color="#22c55e" latestValue={`${fmtNum(last.cpu_pct, 1)}%`} />
        <ChartCard id="mem" title="Memory" unit="%" data={data} markers={markers} dataKey="memory_pct" name="Memory %" color="#8b5cf6" latestValue={`${fmtNum(last.memory_pct, 1)}%`} />
      </div>

      <div className="card">
        <div className="card-head">
          <span className="card-title"><Icon name="activity" size={15} />Signal Baseline Summary</span>
          <span className="hint">{data.length} samples</span>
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
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {matrix.map((r) => (
                <tr key={r.name}>
                  <td style={{ fontWeight: 500 }}>{r.name}</td>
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
