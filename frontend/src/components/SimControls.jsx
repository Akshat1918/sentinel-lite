import { useCallback, useEffect, useState } from 'react'
import { getJSON, postJSON } from '../api'
import { Icon } from './Icons'

const INJECTIONS = [
  { type: 'latency_spike', label: 'Latency spike', hint: '30s', total: 30 },
  { type: 'error_burst', label: 'Error burst', hint: '30s', total: 30 },
  { type: 'traffic_surge', label: 'Traffic surge', hint: '45s', total: 45 },
  { type: 'cpu_spike', label: 'CPU spike', hint: '30s', total: 30 },
  { type: 'memory_spike', label: 'Memory spike', hint: '60s', total: 60 },
  { type: 'traffic_drop', label: 'Traffic drop', hint: '30s', total: 30 },
]

export default function SimControls({ serviceId, serviceName, canControl, onActivity, onToast }) {
  const [status, setStatus] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(() => {
    if (!serviceId) return
    getJSON(`/api/simulate/status?service_id=${serviceId}`)
      .then(setStatus)
      .catch(() => {})
  }, [serviceId])

  useEffect(() => {
    load()
    const timer = setInterval(load, 2500)
    return () => clearInterval(timer)
  }, [load])

  const act = async (fn, msg) => {
    setBusy(true)
    setError('')
    try {
      await fn()
      await load()
      if (msg) onToast?.(msg, `Service: ${serviceName || 'auth-api'}`, 'success')
      onActivity?.()
    } catch (e) {
      setError(e.message)
      onToast?.('Simulator error', e.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const running = Boolean(status?.running)
  const active = status?.active_injections || []

  return (
    <div className="card sim-controls">
      <div className="card-head">
        <span className="card-title-group"><Icon name="zap" size={16} />Chaos & Anomaly Simulator</span>
        <span className={`pill ${running ? 'pill-on' : 'pill-off'}`}>
          <span className="dot" />
          {running ? 'running' : 'stopped'} · {serviceName || status?.service_name || 'service'}
        </span>
      </div>

      <div className="sim-row">
        {running ? (
          <button type="button" className="btn btn-danger btn-small" disabled={busy || !canControl} onClick={() => act(() => postJSON('/api/simulate/stop', { service_id: serviceId }), 'Simulator stopped')}>
            <Icon name="stop" size={13} />{busy ? 'Working…' : 'Stop simulator'}
          </button>
        ) : (
          <button type="button" className="btn btn-primary btn-small" disabled={busy || !canControl} onClick={() => act(() => postJSON('/api/simulate/start', { service_id: serviceId }), 'Simulator started')}>
            <Icon name="play" size={13} />{busy ? 'Starting…' : 'Start simulator'}
          </button>
        )}
        <button
          type="button"
          className="btn btn-ghost btn-small"
          disabled={busy || !canControl || !serviceId}
          onClick={() => act(() => postJSON('/api/simulate/telemetry-burst', { service_id: serviceId, type: 'latency_spike' }), 'Emitted K8s + Log + Trace burst')}
        >
          <Icon name="sparkles" size={13} />Emit K8s + Trace Burst
        </button>
        <span className="hint">tick every {status?.tick_seconds ?? 3}s · {active.length} active</span>
      </div>

      <div className="inject-label">Inject failure scenario (metrics + correlated logs, traces & pod signals)</div>
      <div className="inject-grid">
        {INJECTIONS.map((inj) => (
          <button
            key={inj.type}
            type="button"
            className="btn btn-inject"
            disabled={busy || !running || !canControl}
            onClick={() => act(() => postJSON('/api/simulate/inject', { service_id: serviceId, type: inj.type }), `Injected ${inj.label}`)}
            title={running ? `Inject ${inj.label} for ${inj.hint}` : 'Start the simulator first'}
          >
            <span>{inj.label}</span>
            <span className="btn-hint">{inj.hint}</span>
          </button>
        ))}
      </div>

      {active.length > 0 && (
        <div className="active-inj">
          <div className="active-inj-head">
            <span className="active-inj-dot" />
            Active injection{active.length > 1 ? 's' : ''}: {active.map((a) => `${a.type.replaceAll('_', ' ')} (${a.remaining_s}s)`).join(', ')}
          </div>
          {active.map((a, idx) => {
            const total = status?.default_durations?.[a.type] || 30
            const pct = Math.max(4, Math.min(100, (a.remaining_s / total) * 100))
            return (
              <div key={`${a.type}-${idx}`} className="inj-progress-track">
                <div className="inj-progress-fill" style={{ width: `${pct}%` }} />
              </div>
            )
          })}
        </div>
      )}
      {error && <div className="err">{error}</div>}
      {!canControl && <div className="hint" style={{ marginTop: 10 }}>Viewer role: simulator controls are read-only.</div>}
      <div className="hint" style={{ marginTop: 12 }}>
        Statistical detector activates after ~60s warm-up (20 ticks); Isolation Forest joins at 60 ticks. Space injections ≥60s apart for distinct incidents.
      </div>
    </div>
  )
}
