import { useState } from 'react'
import { postJSON } from '../api'
import { fmtFull, fmtTime, pretty } from '../format'
import { Icon } from './Icons'

const fmtTs = (isoString) => (isoString ? fmtTime(isoString) : '—')

export default function IncidentDetail({ detail, onChanged, canControl, onOpenTrace, onToast }) {
  const [busy, setBusy] = useState('')
  const [tab, setTab] = useState('rca')
  const [fbHelpful, setFbHelpful] = useState(true)
  const [fbCorrect, setFbCorrect] = useState(true)
  const [fbNotes, setFbNotes] = useState('')
  const [fbSaved, setFbSaved] = useState(false)

  if (!detail) {
    return (
      <div className="card detail">
        <div className="card-head">
          <span className="card-title-group"><Icon name="zap" size={16} />Incident Investigation</span>
        </div>
        <div className="empty empty-state">
          <div className="empty-title">Select an alert or incident</div>
          <div>Pick any alert on the left to inspect its root-cause hypothesis, metric evidence, correlated logs, trace waterfall, and Kubernetes pod context.</div>
        </div>
      </div>
    )
  }

  const inc = detail.incident
  const alerts = detail.alerts || []
  const latest = alerts[0]
  const reasons = latest?.top_reasons || []
  const maxZ = Math.max(1, ...reasons.map((r) => Math.abs(r.z || 0)))
  const corr = detail.correlation || inc.correlation || {}
  const logs = detail.logs || []
  const traces = detail.traces || []
  const healthSignals = detail.health_signals || corr.health_signals || []
  const patterns = corr.error_patterns || []
  const playbook = inc.remediation || corr.remediation_playbook || []

  const act = async (action) => {
    setBusy(action)
    try {
      await postJSON(`/api/incidents/${inc.id}/${action}`)
      onToast?.(`Incident #${inc.id} ${action === 'ack' ? 'acknowledged' : 'resolved'}`, null, 'success')
      onChanged?.()
    } catch (e) {
      onToast?.('Action failed', e.message, 'error')
    } finally {
      setBusy('')
    }
  }

  const submitFeedback = async (e) => {
    e.preventDefault()
    setBusy('feedback')
    try {
      await postJSON(`/api/incidents/${inc.id}/feedback`, {
        helpful: fbHelpful,
        correct_cause: fbCorrect,
        notes: fbNotes || null,
      })
      setFbSaved(true)
      setFbNotes('')
      onToast?.('RCA feedback recorded', 'Saved for model/rule calibration', 'success')
    } catch (err) {
      onToast?.('Feedback failed', err.message, 'error')
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="card detail">
      <div className="card-head">
        <span className="card-title-group">
          <Icon name="zap" size={16} />
          Incident #{inc.id}
        </span>
        <span className="head-actions">
          {inc.confidence != null && <span className="pill pill-cyan">confidence {Math.round(inc.confidence * 100)}%</span>}
          <span className={`sev sev-${inc.severity}`}>{inc.severity}</span>
          <span className={`status status-${inc.status}`}>{inc.status}</span>
        </span>
      </div>

      <div className="detail-title">{inc.title}</div>
      <div className="detail-meta">
        Started {fmtTs(inc.started_at)} · Last seen {fmtTs(inc.last_seen_at)} · {inc.alert_count} alert{inc.alert_count === 1 ? '' : 's'}
        {inc.resolved_at ? ` · Resolved ${fmtTs(inc.resolved_at)}` : ''}
      </div>
      <div className="detail-submeta">
        <span className="ctx-chip"><span className="lbl">service</span><span className="mono">{inc.service_name}</span></span>
        <span className="ctx-chip"><span className="lbl">cause</span><span>{pretty(inc.cause_type)}</span></span>
        {inc.cluster && <span className="ctx-chip"><span className="lbl">cluster</span><span className="mono">{inc.cluster}</span></span>}
        {inc.namespace && <span className="ctx-chip"><span className="lbl">ns</span><span className="mono">{inc.namespace}</span></span>}
        {inc.pod_name && <span className="ctx-chip"><span className="lbl">pod</span><span className="mono">{inc.pod_name}</span></span>}
        <span className="mono subtle">{fmtFull(inc.started_at)} IST</span>
      </div>

      <div className="subtabs">
        <button type="button" className={`subtab ${tab === 'rca' ? 'active' : ''}`} onClick={() => setTab('rca')}>
          Diagnosis & Evidence
        </button>
        <button type="button" className={`subtab ${tab === 'telemetry' ? 'active' : ''}`} onClick={() => setTab('telemetry')}>
          Logs & Traces
          <span className="nav-badge cyan">{logs.length + traces.length}</span>
        </button>
        <button type="button" className={`subtab ${tab === 'k8s' ? 'active' : ''}`} onClick={() => setTab('k8s')}>
          K8s & Blast Radius
          {healthSignals.length > 0 && <span className="nav-badge warn">{healthSignals.length}</span>}
        </button>
      </div>

      {tab === 'rca' && (
        <div className="tab-panel" style={{ gap: 10 }}>
          <div className="section-label" style={{ marginTop: 0 }}>Likely root cause</div>
          <div className="detail-text">{latest?.likely_cause || inc.summary}</div>

          <div className="section-label">Suggested immediate action</div>
          <div className="action-box">{latest?.suggested_action || '—'}</div>

          {playbook.length > 0 && (
            <>
              <div className="section-label">Remediation playbook</div>
              <ul className="playbook-list">
                {playbook.map((s, i) => <li key={i}>{s}</li>)}
              </ul>
            </>
          )}

          <div className="section-label">Top deviating metrics</div>
          {reasons.length === 0 && <div className="empty">No evidence rows.</div>}
          <div className="reasons">
            {reasons.map((r) => (
              <div key={r.metric} className="reason-row">
                <div className="reason-top">
                  <span className="mono">{r.metric}</span>
                  <span className="mono">
                    {r.value} vs {r.baseline_mean}
                    {r.deviation_pct != null ? ` (${r.deviation_pct > 0 ? '+' : ''}${r.deviation_pct}%)` : ''} · z={r.z}
                  </span>
                </div>
                <div className="bar">
                  <div className="bar-fill" style={{ width: `${Math.min(100, (Math.abs(r.z) / maxZ) * 100)}%` }} />
                </div>
              </div>
            ))}
          </div>

          {latest?.metric_snapshot && (
            <>
              <div className="section-label">Metric snapshot at alert</div>
              <div className="snapshot">
                {Object.entries(latest.metric_snapshot)
                  .filter(([k]) => !['timestamp', 'source', 'service_name', 'service_id', 'project_id'].includes(k))
                  .map(([k, v]) => (
                    <div key={k} className="snap-cell">
                      <span className="snap-key">{k}</span>
                      <span className="snap-val">{v == null ? '—' : typeof v === 'number' ? Math.round(v * 100) / 100 : String(v)}</span>
                    </div>
                  ))}
              </div>
            </>
          )}
        </div>
      )}

      {tab === 'telemetry' && (
        <div className="tab-panel" style={{ gap: 12 }}>
          {patterns.length > 0 && (
            <div>
              <div className="section-label" style={{ marginTop: 0 }}>Extracted error patterns</div>
              <div style={{ display: 'grid', gap: 8 }}>
                {patterns.map((p, idx) => (
                  <div key={idx} className="pattern-card">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                      <span className={`log-level lvl-${p.level}`}>{p.level} × {p.count}</span>
                      {p.sample_trace_id && onOpenTrace && (
                        <button type="button" className="trace-link" onClick={() => onOpenTrace(p.sample_trace_id)}>
                          <Icon name="trace" size={12} />{p.sample_trace_id}
                        </button>
                      )}
                    </div>
                    <div className="pattern-sig">{p.signature}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div>
            <div className="section-label" style={{ marginTop: 0 }}>
              Correlated trace spans
              <span className="hint">{traces.length} spans</span>
            </div>
            {traces.length === 0 ? (
              <div className="hint">No trace spans captured in this incident window.</div>
            ) : (
              <div className="table-wrap">
                <table className="matrix-table">
                  <thead><tr><th>Time</th><th>Trace</th><th>Span</th><th>Status</th><th>Duration</th></tr></thead>
                  <tbody>
                    {traces.slice(0, 10).map((t) => (
                      <tr key={t.id}>
                        <td className="mono">{fmtTs(t.timestamp)}</td>
                        <td>
                          {onOpenTrace ? (
                            <button type="button" className="trace-link" onClick={() => onOpenTrace(t.trace_id)}>
                              <Icon name="trace" size={11} />{t.trace_id}
                            </button>
                          ) : <span className="mono">{t.trace_id}</span>}
                        </td>
                        <td className="mono">{t.name}</td>
                        <td><span className={`log-level ${t.status === 'error' ? 'lvl-error' : 'lvl-info'}`}>{t.status}</span></td>
                        <td className="mono">{t.duration_ms} ms</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div>
            <div className="section-label">
              Correlated structured logs
              <span className="hint">{logs.length} logs</span>
            </div>
            {logs.length === 0 ? (
              <div className="hint">No structured logs captured in this incident window.</div>
            ) : (
              <div className="table-wrap">
                <table className="matrix-table">
                  <thead><tr><th>Time</th><th>Level</th><th>Trace</th><th>Message</th></tr></thead>
                  <tbody>
                    {logs.slice(0, 10).map((l) => (
                      <tr key={l.id}>
                        <td className="mono">{fmtTs(l.timestamp)}</td>
                        <td><span className={`log-level lvl-${l.level}`}>{l.level}</span></td>
                        <td>
                          {l.trace_id && onOpenTrace ? (
                            <button type="button" className="trace-link" onClick={() => onOpenTrace(l.trace_id)}>
                              {l.trace_id}
                            </button>
                          ) : <span className="mono">{l.trace_id || '—'}</span>}
                        </td>
                        <td>{l.message}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {tab === 'k8s' && (
        <div className="tab-panel" style={{ gap: 12 }}>
          <div className="section-label" style={{ marginTop: 0 }}>Kubernetes pod context</div>
          <div className="snapshot">
            <div className="snap-cell"><span className="snap-key">Cluster</span><span className="snap-val">{corr.pod_context?.cluster || inc.cluster || '—'}</span></div>
            <div className="snap-cell"><span className="snap-key">Namespace</span><span className="snap-val">{corr.pod_context?.namespace || inc.namespace || '—'}</span></div>
            <div className="snap-cell"><span className="snap-key">Pod</span><span className="snap-val">{corr.pod_context?.pod_name || inc.pod_name || '—'}</span></div>
            <div className="snap-cell"><span className="snap-key">Node</span><span className="snap-val">{corr.pod_context?.node_name || inc.node_name || '—'}</span></div>
          </div>

          <div className="section-label">Pod health signals</div>
          {healthSignals.length === 0 ? (
            <div className="hint">No pod restarts, OOMKilled, or CPU throttling signals in this window.</div>
          ) : (
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {healthSignals.map((s) => (
                <span key={s.id} className="pill pill-off">
                  <span className="dot" />
                  {pretty(s.signal_type || s.type)} {s.pod_name ? `· ${s.pod_name}` : ''} ({fmtTs(s.timestamp)})
                </span>
              ))}
            </div>
          )}

          {corr.root_cause_assessment && (
            <>
              <div className="section-label">Distributed RCA & blast radius</div>
              <div className="reason-row">
                <div><strong>Likely root service:</strong> <span className="mono">{corr.root_cause_assessment.likely_root_service}</span></div>
                <div><strong>Downstream impact:</strong> {corr.root_cause_assessment.is_downstream_impact ? 'Yes (cascading)' : 'No (origin)'}</div>
                <div className="hint">{corr.root_cause_assessment.reason}</div>
                {corr.blast_radius_services?.length > 0 && (
                  <div style={{ marginTop: 4 }}><strong>Blast radius:</strong> {corr.blast_radius_services.join(', ')}</div>
                )}
                {corr.related_incidents?.length > 0 && (
                  <div style={{ marginTop: 4 }}><strong>Related incidents:</strong> {corr.related_incidents.map((r) => `${r.service_name} (${r.relation})`).join(', ')}</div>
                )}
              </div>
            </>
          )}

          <div className="section-label">Operator RCA feedback</div>
          <form onSubmit={submitFeedback} style={{ display: 'grid', gap: 10 }}>
            <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center' }}>
              <label style={{ display: 'inline-flex', gap: 6, alignItems: 'center', fontSize: 12 }}>
                <input type="checkbox" checked={fbHelpful} onChange={(e) => setFbHelpful(e.target.checked)} />
                Diagnosis helpful
              </label>
              <label style={{ display: 'inline-flex', gap: 6, alignItems: 'center', fontSize: 12 }}>
                <input type="checkbox" checked={fbCorrect} onChange={(e) => setFbCorrect(e.target.checked)} />
                Root cause accurate
              </label>
            </div>
            <div className="inline-form" style={{ marginBottom: 0 }}>
              <input value={fbNotes} onChange={(e) => setFbNotes(e.target.value)} placeholder="Optional notes on true root cause..." style={{ flex: 1 }} />
              <button type="submit" className="btn btn-primary btn-small" disabled={busy === 'feedback' || !canControl}>
                {busy === 'feedback' ? 'Saving…' : 'Submit feedback'}
              </button>
            </div>
            {fbSaved && <div className="hint" style={{ color: 'var(--emerald-soft)' }}>Feedback saved for incident #{inc.id}.</div>}
          </form>
        </div>
      )}

      <div className="detail-actions">
        {inc.status === 'open' && (
          <button type="button" className="btn btn-primary btn-small" disabled={!!busy || !canControl} onClick={() => act('ack')}>
            <Icon name="check" size={14} />{busy === 'ack' ? 'Acking…' : 'Acknowledge'}
          </button>
        )}
        {inc.status !== 'resolved' && (
          <button type="button" className="btn btn-emerald btn-small" disabled={!!busy || !canControl} onClick={() => act('resolve')}>
            <Icon name="check" size={14} />{busy === 'resolve' ? 'Resolving…' : 'Resolve incident'}
          </button>
        )}
        {inc.status === 'resolved' && <span className="pill pill-on"><span className="dot" />Resolved</span>}
      </div>
    </div>
  )
}
