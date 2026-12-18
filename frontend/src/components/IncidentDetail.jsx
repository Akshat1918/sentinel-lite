import { useEffect, useState } from 'react'
import { getJSON, postJSON } from '../api'
import { fmtFull, fmtTime, pretty } from '../format'
import { Icon } from './Icons'

const fmtTs = (isoString) => (isoString ? fmtTime(isoString) : '—')

export default function IncidentDetail({ detail, onChanged, canControl, onOpenTrace, onToast }) {
  const [busy, setBusy] = useState('')
  const [tab, setTab] = useState('rca')
  const [checkedSteps, setCheckedSteps] = useState({})
  const [fbHelpful, setFbHelpful] = useState(true)
  const [fbCorrect, setFbCorrect] = useState(true)
  const [fbNotes, setFbNotes] = useState('')
  const [feedbackList, setFeedbackList] = useState([])

  const incId = detail?.incident?.id

  useEffect(() => {
    setCheckedSteps({})
    if (!incId) {
      setFeedbackList([])
      return
    }
    getJSON(`/api/incidents/${incId}/feedback`)
      .then(setFeedbackList)
      .catch(() => setFeedbackList([]))
  }, [incId])

  if (!detail) {
    return (
      <div className="card detail">
        <div className="card-head">
          <span className="card-title"><Icon name="zap" size={15} />Incident Investigation</span>
        </div>
        <div className="empty empty-state">
          <div className="empty-title">No incident selected</div>
          <div>Select an alert on the left to view RCA evidence, remediation steps, correlated logs/traces, and blast radius.</div>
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
  const confBreakdown = corr.confidence_breakdown || []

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
      const saved = await postJSON(`/api/incidents/${inc.id}/feedback`, {
        helpful: fbHelpful,
        correct_cause: fbCorrect,
        notes: fbNotes || null,
      })
      setFeedbackList((prev) => [saved, ...prev])
      setFbNotes('')
      onToast?.('RCA feedback recorded', null, 'success')
    } catch (err) {
      onToast?.('Feedback failed', err.message, 'error')
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="card detail">
      <div className="card-head">
        <span className="card-title"><Icon name="zap" size={15} />Incident #{inc.id}</span>
        <span className="head-actions">
          {inc.confidence != null && <span className="pill">confidence {Math.round(inc.confidence * 100)}%</span>}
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
        <span className="meta-kv"><span className="meta-k">service</span><span className="meta-v">{inc.service_name}</span></span>
        <span className="meta-kv"><span className="meta-k">cause</span><span className="meta-v">{pretty(inc.cause_type)}</span></span>
        {inc.cluster && <span className="meta-kv"><span className="meta-k">cluster</span><span className="meta-v">{inc.cluster}</span></span>}
        {inc.namespace && <span className="meta-kv"><span className="meta-k">ns</span><span className="meta-v">{inc.namespace}</span></span>}
        {inc.pod_name && <span className="meta-kv"><span className="meta-k">pod</span><span className="meta-v">{inc.pod_name}</span></span>}
        <span className="meta-v subtle">{fmtFull(inc.started_at)} IST</span>
      </div>

      <div className="subtabs">
        <button type="button" className={`subtab ${tab === 'rca' ? 'active' : ''}`} onClick={() => setTab('rca')}>
          Diagnosis & Playbook
        </button>
        <button type="button" className={`subtab ${tab === 'telemetry' ? 'active' : ''}`} onClick={() => setTab('telemetry')}>
          Logs & Traces <span className="count">{logs.length + traces.length}</span>
        </button>
        <button type="button" className={`subtab ${tab === 'k8s' ? 'active' : ''}`} onClick={() => setTab('k8s')}>
          K8s & Blast Radius
        </button>
      </div>

      {tab === 'rca' && (
        <div className="tab-panel" style={{ gap: 14 }}>
          <div>
            <div className="section-label" style={{ marginTop: 0 }}>Likely root cause</div>
            <div className="detail-text">{latest?.likely_cause || inc.summary}</div>
          </div>

          <div>
            <div className="section-label" style={{ marginTop: 0 }}>Suggested immediate action</div>
            <div className="action-box">{latest?.suggested_action || '—'}</div>
          </div>

          {playbook.length > 0 && (
            <div>
              <div className="section-label" style={{ marginTop: 0 }}>Interactive remediation playbook</div>
              <div style={{ display: 'grid', gap: 6 }}>
                {playbook.map((step, i) => {
                  const done = !!checkedSteps[i]
                  return (
                    <label key={i} className={`playbook-check ${done ? 'done' : ''}`}>
                      <input
                        type="checkbox"
                        checked={done}
                        onChange={() => setCheckedSteps((p) => ({ ...p, [i]: !p[i] }))}
                      />
                      <span>{step}</span>
                    </label>
                  )
                })}
              </div>
            </div>
          )}

          <div>
            <div className="section-label" style={{ marginTop: 0 }}>Top deviating metrics</div>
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
          </div>

          {confBreakdown.length > 0 && (
            <div>
              <div className="section-label" style={{ marginTop: 0 }}>Confidence factors</div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {confBreakdown.map((f, i) => (
                  <span key={i} className="pill">
                    {f.label}: <span className="mono">{f.delta >= 0 ? `+${Math.round(f.delta * 100)}%` : `${Math.round(f.delta * 100)}%`}</span>
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {tab === 'telemetry' && (
        <div className="tab-panel" style={{ gap: 16 }}>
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
              Correlated trace spans <span className="hint">{traces.length} spans</span>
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
                              {t.trace_id}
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
            <div className="section-label" style={{ marginTop: 0 }}>
              Correlated structured logs <span className="hint">{logs.length} logs</span>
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
        <div className="tab-panel" style={{ gap: 16 }}>
          <div>
            <div className="section-label" style={{ marginTop: 0 }}>Kubernetes pod context</div>
            <div className="snapshot">
              <div className="snap-cell"><span className="snap-key">Cluster</span><span className="snap-val">{corr.pod_context?.cluster || inc.cluster || '—'}</span></div>
              <div className="snap-cell"><span className="snap-key">Namespace</span><span className="snap-val">{corr.pod_context?.namespace || inc.namespace || '—'}</span></div>
              <div className="snap-cell"><span className="snap-key">Pod</span><span className="snap-val">{corr.pod_context?.pod_name || inc.pod_name || '—'}</span></div>
              <div className="snap-cell"><span className="snap-key">Node</span><span className="snap-val">{corr.pod_context?.node_name || inc.node_name || '—'}</span></div>
            </div>
          </div>

          <div>
            <div className="section-label" style={{ marginTop: 0 }}>Pod health signals</div>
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
          </div>

          {corr.root_cause_assessment && (
            <div>
              <div className="section-label" style={{ marginTop: 0 }}>Distributed RCA & blast radius</div>
              <div className="reason-row">
                <div><strong>Likely root service:</strong> <span className="mono">{corr.root_cause_assessment.likely_root_service}</span></div>
                {corr.root_cause_assessment.causal_chain?.length > 1 && (
                  <div><strong>Causal chain:</strong> <span className="mono">{corr.root_cause_assessment.causal_chain.join(' → ')}</span></div>
                )}
                <div><strong>Downstream impact:</strong> {corr.root_cause_assessment.is_downstream_impact ? 'Yes (cascading)' : 'No (origin)'}</div>
                <div className="hint">{corr.root_cause_assessment.reason}</div>
                {corr.blast_radius_services?.length > 0 && (
                  <div><strong>Transitive blast radius:</strong> <span className="mono">{corr.blast_radius_services.join(', ')}</span></div>
                )}
                {corr.related_incidents?.length > 0 && (
                  <div><strong>Related incidents:</strong> {corr.related_incidents.map((r) => `#${r.incident_id} ${r.service_name} (${r.relation})`).join(', ')}</div>
                )}
              </div>
            </div>
          )}

          <div>
            <div className="section-label" style={{ marginTop: 0 }}>Operator RCA feedback</div>
            <form onSubmit={submitFeedback} style={{ display: 'grid', gap: 10 }}>
              <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'center' }}>
                <label style={{ display: 'inline-flex', gap: 6, alignItems: 'center', fontSize: 12.5 }}>
                  <input type="checkbox" checked={fbHelpful} onChange={(e) => setFbHelpful(e.target.checked)} />
                  Diagnosis helpful
                </label>
                <label style={{ display: 'inline-flex', gap: 6, alignItems: 'center', fontSize: 12.5 }}>
                  <input type="checkbox" checked={fbCorrect} onChange={(e) => setFbCorrect(e.target.checked)} />
                  Root cause accurate
                </label>
              </div>
              <div className="inline-form" style={{ marginBottom: 0 }}>
                <input value={fbNotes} onChange={(e) => setFbNotes(e.target.value)} placeholder="Notes on actual root cause or resolution..." style={{ flex: 1 }} />
                <button type="submit" className="btn btn-primary btn-small" disabled={busy === 'feedback' || !canControl}>
                  {busy === 'feedback' ? 'Saving…' : 'Submit feedback'}
                </button>
              </div>
            </form>
            {feedbackList.length > 0 && (
              <div style={{ display: 'grid', gap: 6, marginTop: 10 }}>
                {feedbackList.map((f) => (
                  <div key={f.id} className="hint mono" style={{ padding: '6px 8px', background: 'var(--well)', border: '1px solid var(--border)', borderRadius: 6 }}>
                    {f.helpful ? 'Helpful' : 'Not helpful'} · {f.correct_cause ? 'Accurate' : 'Inaccurate'} {f.notes ? `— ${f.notes}` : ''} ({fmtTs(f.created_at)})
                  </div>
                ))}
              </div>
            )}
          </div>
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
