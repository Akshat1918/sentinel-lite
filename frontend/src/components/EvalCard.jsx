import { useEffect, useState } from 'react'
import { getJSON, postJSON } from '../api'
import { fmtTime } from '../format'
import { Icon } from './Icons'

const pretty = (s) => (s || '').replaceAll('_', ' ')

export default function EvalCard({ serviceId, projectId, canControl, onToast }) {
  const [run, setRun] = useState(null)
  const [history, setHistory] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!projectId) return
    getJSON(`/api/eval/runs?project_id=${projectId}&limit=5`)
      .then((rows) => {
        setHistory(rows)
        if (!run && rows.length > 0) setRun(rows[0])
      })
      .catch(() => {})
  }, [projectId]) // eslint-disable-line react-hooks/exhaustive-deps

  const runEval = async () => {
    setLoading(true)
    setError('')
    try {
      const res = await postJSON('/api/eval/run', serviceId ? { service_id: serviceId } : {})
      setRun(res)
      setHistory((prev) => [res, ...prev.filter((x) => x.id !== res.id)].slice(0, 5))
      const s = res?.results?.summary
      onToast?.('Evaluation finished', `${s?.detected ?? 0}/${s?.windows ?? 0} windows · ${s?.false_alerts ?? 0} false alerts`, 'success')
    } catch (e) {
      setError(e.message)
      onToast?.('Evaluation failed', e.message, 'error')
    } finally {
      setLoading(false)
    }
  }

  const r = run?.results
  const s = r?.summary

  return (
    <div className="card eval-card">
      <div className="card-head">
        <span className="card-title-group"><Icon name="activity" size={16} />Detector Evaluation Harness</span>
        <button type="button" className="btn btn-primary btn-small" onClick={runEval} disabled={loading || !canControl}>
          <Icon name="play" size={13} />{loading ? 'Running…' : 'Run 9-min evaluation'}
        </button>
      </div>

      <div className="hint">
        Deterministic walk-forward benchmark (540s event time): warm-up followed by latency spike, error burst, traffic surge, and CPU spike.
      </div>

      {error && <div className="err">{error}</div>}

      {s && (
        <>
          <div className="eval-summary">
            <div className="stat">
              <div className="stat-value" style={{ color: s.detected === s.windows ? 'var(--emerald-soft)' : 'var(--amber-soft)' }}>
                {s.detected}/{s.windows}
              </div>
              <div className="stat-label">windows detected (recall {s.recall})</div>
            </div>
            <div className="stat">
              <div className="stat-value" style={{ color: s.false_alerts === 0 ? 'var(--emerald-soft)' : 'var(--rose-soft)' }}>
                {s.false_alerts}
              </div>
              <div className="stat-label">false alerts</div>
            </div>
            <div className="stat">
              <div className="stat-value" style={{ color: 'var(--cyan)' }}>{s.avg_latency_s ?? '—'}s</div>
              <div className="stat-label">avg detection latency</div>
            </div>
            <div className="stat">
              <div className="stat-value">{s.precision_proxy}</div>
              <div className="stat-label">precision proxy</div>
            </div>
          </div>

          <div className="table-wrap">
            <table className="matrix-table">
              <thead>
                <tr>
                  <th>Scenario</th>
                  <th>Detected</th>
                  <th>Latency</th>
                  <th>Cause label</th>
                </tr>
              </thead>
              <tbody>
                {(r.windows || []).map((w) => (
                  <tr key={w.type}>
                    <td style={{ textTransform: 'capitalize', fontWeight: 600 }}>{pretty(w.type)}</td>
                    <td>
                      <span className={`matrix-status ${w.detected ? 'ok' : 'tone-danger'}`}>
                        {w.detected ? 'detected' : 'missed'}
                      </span>
                    </td>
                    <td className="mono">{w.latency_s != null ? `${w.latency_s}s` : '—'}</td>
                    <td className="mono">{w.causes.length ? w.causes.map(pretty).join(', ') : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {history.length > 1 && (
            <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              <span className="hint">Recent runs:</span>
              {history.map((h) => (
                <button
                  key={h.id}
                  type="button"
                  className={`chip-btn ${run?.id === h.id ? 'active' : ''}`}
                  onClick={() => setRun(h)}
                >
                  #{h.id} ({fmtTime(h.finished_at)})
                </button>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  )
}
