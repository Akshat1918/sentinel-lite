import { useCallback, useEffect, useState } from 'react'
import { getJSON, postJSON } from '../api'
import { fmtNum, fmtTime } from '../format'
import { Icon } from './Icons'

export default function LogsTracesPanel({
  serviceId,
  serviceName,
  canControl,
  pinnedTraceId,
  onClearPinnedTrace,
  onToast,
}) {
  const [subView, setSubView] = useState(pinnedTraceId ? 'traces' : 'logs')

  // Logs state
  const [logs, setLogs] = useState([])
  const [patterns, setPatterns] = useState([])
  const [logQ, setLogQ] = useState('')
  const [logLevel, setLogLevel] = useState('all')
  const [logPod, setLogPod] = useState('')
  const [logTraceFilter, setLogTraceFilter] = useState('')
  const [expandedLog, setExpandedLog] = useState(null)

  // Traces state
  const [traceSummaries, setTraceSummaries] = useState([])
  const [traceQ, setTraceQ] = useState('')
  const [traceStatus, setTraceStatus] = useState('all')
  const [minDur, setMinDur] = useState('')
  const [selectedTraceId, setSelectedTraceId] = useState(pinnedTraceId || '')
  const [waterfall, setWaterfall] = useState(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (pinnedTraceId) {
      setSubView('traces')
      setSelectedTraceId(pinnedTraceId)
    }
  }, [pinnedTraceId])

  const loadLogs = useCallback(async () => {
    if (!serviceId) return
    const params = new URLSearchParams({ service_id: String(serviceId), limit: '120' })
    if (logLevel !== 'all') params.set('level', logLevel)
    if (logQ.trim()) params.set('q', logQ.trim())
    if (logPod.trim()) params.set('pod_name', logPod.trim())
    if (logTraceFilter.trim()) params.set('trace_id', logTraceFilter.trim())
    try {
      const [lRows, pRows] = await Promise.all([
        getJSON(`/api/logs?${params.toString()}`),
        getJSON(`/api/logs/patterns?service_id=${serviceId}&limit=9`),
      ])
      setLogs(lRows)
      setPatterns(pRows)
    } catch {
      /* ignore */
    }
  }, [serviceId, logLevel, logQ, logPod, logTraceFilter])

  const loadTraces = useCallback(async () => {
    if (!serviceId) return
    const params = new URLSearchParams({ service_id: String(serviceId), limit: '50' })
    if (traceStatus !== 'all') params.set('status', traceStatus)
    if (traceQ.trim()) params.set('q', traceQ.trim())
    if (minDur.trim() && Number.isFinite(Number(minDur))) params.set('min_duration_ms', minDur.trim())
    try {
      const sums = await getJSON(`/api/traces/summaries?${params.toString()}`)
      setTraceSummaries(sums)
      if (!selectedTraceId && sums.length > 0) {
        setSelectedTraceId(sums[0].trace_id)
      }
    } catch {
      /* ignore */
    }
  }, [serviceId, traceStatus, traceQ, minDur, selectedTraceId])

  const loadWaterfall = useCallback(async (tid) => {
    if (!tid) {
      setWaterfall(null)
      return
    }
    try {
      const wf = await getJSON(`/api/traces/${encodeURIComponent(tid)}`)
      setWaterfall(wf)
    } catch {
      setWaterfall(null)
    }
  }, [])

  const refreshAll = useCallback(async () => {
    setLoading(true)
    await Promise.all([loadLogs(), loadTraces()])
    if (selectedTraceId) await loadWaterfall(selectedTraceId)
    setLoading(false)
  }, [loadLogs, loadTraces, loadWaterfall, selectedTraceId])

  useEffect(() => {
    loadLogs()
  }, [loadLogs])

  useEffect(() => {
    loadTraces()
  }, [loadTraces])

  useEffect(() => {
    if (selectedTraceId) loadWaterfall(selectedTraceId)
  }, [selectedTraceId, loadWaterfall])

  useEffect(() => {
    const timer = setInterval(() => {
      loadLogs()
      loadTraces()
    }, 6000)
    return () => clearInterval(timer)
  }, [loadLogs, loadTraces])

  const emitDemoBurst = async (scenario = 'latency_spike') => {
    if (!serviceId) return
    try {
      const res = await postJSON('/api/simulate/telemetry-burst', { service_id: serviceId, type: scenario })
      onToast?.('Correlated telemetry emitted', `Trace ${res.trace_id} · ${res.logs} logs · ${res.traces} spans`, 'success')
      if (res.trace_id) setSelectedTraceId(res.trace_id)
      await refreshAll()
    } catch (err) {
      onToast?.('Failed to emit burst', err.message, 'error')
    }
  }

  const jumpToTrace = (tid) => {
    if (!tid) return
    setSelectedTraceId(tid)
    setSubView('traces')
  }

  const distinctPods = [...new Set(logs.map((l) => l.pod_name).filter(Boolean))]

  return (
    <div className="tab-panel">
      <div className="section-head">
        <div>
          <div className="section-title">Logs, Error Patterns & Distributed Trace Waterfall</div>
          <div className="hint">Search structured logs, inspect normalized error clusters, and drill into span-level latency attribution.</div>
        </div>
        <div className="head-actions">
          <div className="filter-pills">
            <button type="button" className={`nav-tab ${subView === 'logs' ? 'active' : ''}`} onClick={() => setSubView('logs')} style={{ padding: '7px 12px' }}>
              <Icon name="logs" size={14} />Structured Logs <span className="nav-badge cyan">{logs.length}</span>
            </button>
            <button type="button" className={`nav-tab ${subView === 'traces' ? 'active' : ''}`} onClick={() => setSubView('traces')} style={{ padding: '7px 12px' }}>
              <Icon name="trace" size={14} />Trace Waterfall <span className="nav-badge cyan">{traceSummaries.length}</span>
            </button>
          </div>
          {canControl && (
            <button type="button" className="btn btn-primary btn-small" onClick={() => emitDemoBurst('latency_spike')}>
              <Icon name="sparkles" size={14} />Emit Trace + Log Sample
            </button>
          )}
          <button type="button" className="btn btn-ghost btn-small" onClick={refreshAll} disabled={loading}>
            <Icon name="refresh" size={14} className={loading ? 'spin' : ''} />Refresh
          </button>
        </div>
      </div>

      {subView === 'logs' && (
        <>
          {/* Error Pattern Extraction Strip */}
          {patterns.length > 0 && (
            <div className="card stagger-1">
              <div className="card-head">
                <span className="card-title-group"><Icon name="alert" size={16} />Top Extracted Error & Warning Patterns</span>
                <span className="hint">Auto-clustered by normalizing UUIDs, IPs & numbers</span>
              </div>
              <div className="pattern-grid">
                {patterns.map((p, idx) => (
                  <div key={idx} className="pattern-card">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                      <span className={`log-level lvl-${p.level}`}>{p.level} · {p.count}×</span>
                      {p.sample_trace_id && (
                        <button type="button" className="trace-link" onClick={() => jumpToTrace(p.sample_trace_id)}>
                          <Icon name="trace" size={11} />{p.sample_trace_id}
                        </button>
                      )}
                    </div>
                    <div className="pattern-sig">{p.signature}</div>
                    <div className="hint mono">{p.pods?.join(', ') || serviceName} · last {fmtTime(p.last_seen)}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Log Search & Stream */}
          <div className="card stagger-2">
            <div className="card-head">
              <span className="card-title-group"><Icon name="logs" size={16} />Log Explorer ({serviceName || 'service'})</span>
              <div className="filter-pills">
                {['all', 'error', 'warn', 'info'].map((lv) => (
                  <button key={lv} type="button" className={`chip-btn ${logLevel === lv ? 'active' : ''}`} onClick={() => setLogLevel(lv)}>
                    {lv}
                  </button>
                ))}
              </div>
            </div>

            <div className="search-bar">
              <div className="search-input-wrap">
                <Icon name="search" size={14} />
                <input value={logQ} onChange={(e) => setLogQ(e.target.value)} placeholder="Search log message, trace_id, request_id, or pod..." />
              </div>
              <input value={logTraceFilter} onChange={(e) => setLogTraceFilter(e.target.value)} placeholder="Filter trace_id" style={{ maxWidth: 170 }} />
              <select value={logPod} onChange={(e) => setLogPod(e.target.value)} style={{ maxWidth: 220 }}>
                <option value="">All pods</option>
                {distinctPods.map((pod) => <option key={pod} value={pod}>{pod}</option>)}
              </select>
            </div>

            {logs.length === 0 ? (
              <div className="empty">No logs match your filters. Emit a sample or wait for the simulator tick.</div>
            ) : (
              <div className="table-wrap">
                <table className="matrix-table">
                  <thead>
                    <tr>
                      <th>Time (IST)</th>
                      <th>Level</th>
                      <th>Pod</th>
                      <th>Trace ID</th>
                      <th>Message</th>
                    </tr>
                  </thead>
                  <tbody>
                    {logs.map((l) => (
                      <>
                        <tr key={l.id} onClick={() => setExpandedLog(expandedLog === l.id ? null : l.id)} style={{ cursor: 'pointer' }}>
                          <td className="mono" style={{ whiteSpace: 'nowrap' }}>{fmtTime(l.timestamp)}</td>
                          <td><span className={`log-level lvl-${l.level}`}>{l.level}</span></td>
                          <td className="mono">{l.pod_name || '—'}</td>
                          <td>
                            {l.trace_id ? (
                              <button
                                type="button"
                                className="trace-link"
                                onClick={(e) => {
                                  e.stopPropagation()
                                  jumpToTrace(l.trace_id)
                                }}
                              >
                                <Icon name="trace" size={11} />{l.trace_id}
                              </button>
                            ) : <span className="mono subtle">—</span>}
                          </td>
                          <td>{l.message}</td>
                        </tr>
                        {expandedLog === l.id && (
                          <tr key={`${l.id}-exp`}>
                            <td colSpan="5" style={{ background: 'var(--panel-well)' }}>
                              <pre className="code-box" style={{ margin: 0 }}>
                                {JSON.stringify({ id: l.id, service: l.service_name, namespace: l.namespace, pod: l.pod_name, request_id: l.request_id, trace_id: l.trace_id, attributes: l.attributes }, null, 2)}
                              </pre>
                            </td>
                          </tr>
                        )}
                      </>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}

      {subView === 'traces' && (
        <div className="bottom stagger-1" style={{ gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1.45fr)' }}>
          {/* Left: Trace List & Filters */}
          <div className="card">
            <div className="card-head">
              <span className="card-title-group"><Icon name="trace" size={16} />Traces</span>
              <div className="filter-pills">
                {['all', 'error', 'ok'].map((st) => (
                  <button key={st} type="button" className={`chip-btn ${traceStatus === st ? 'active' : ''}`} onClick={() => setTraceStatus(st)}>
                    {st}
                  </button>
                ))}
              </div>
            </div>

            <div className="search-bar">
              <div className="search-input-wrap" style={{ minWidth: 150 }}>
                <Icon name="search" size={14} />
                <input value={traceQ} onChange={(e) => setTraceQ(e.target.value)} placeholder="Operation or trace_id..." />
              </div>
              <input type="number" value={minDur} onChange={(e) => setMinDur(e.target.value)} placeholder="Min ms" style={{ width: 95 }} />
            </div>

            <div className="scroll">
              {traceSummaries.length === 0 && (
                <div className="empty">No traces found. Click "Emit Trace + Log Sample" or inject an anomaly!</div>
              )}
              {traceSummaries.map((tr) => (
                <button
                  key={tr.trace_id}
                  type="button"
                  className={`alert-row ${selectedTraceId === tr.trace_id ? 'selected' : ''}`}
                  onClick={() => {
                    setSelectedTraceId(tr.trace_id)
                    onClearPinnedTrace?.()
                  }}
                >
                  <span className={`log-level ${tr.status === 'error' ? 'lvl-error' : 'lvl-info'}`}>{tr.status}</span>
                  <span className="alert-main">
                    <span className="alert-title-row">
                      <span className="alert-title" style={{ textTransform: 'none' }}>{tr.root_name}</span>
                      <span className="mono" style={{ color: tr.duration_ms > 400 ? 'var(--amber-soft)' : 'var(--cyan)', fontWeight: 700 }}>
                        {fmtNum(tr.duration_ms, 1)} ms
                      </span>
                    </span>
                    <span className="alert-sub">
                      <span className="mono">{tr.trace_id}</span>
                      <span>·</span>
                      <span>{tr.span_count} spans</span>
                      {tr.error_count > 0 && <span style={{ color: 'var(--rose-soft)' }}>· {tr.error_count} err</span>}
                      <span>·</span>
                      <span>{fmtTime(tr.timestamp)} IST</span>
                    </span>
                  </span>
                </button>
              ))}
            </div>
          </div>

          {/* Right: Interactive Waterfall Timeline */}
          <div className="card">
            <div className="card-head">
              <span className="card-title-group">
                <Icon name="activity" size={16} />
                Trace Waterfall Timeline
              </span>
              {waterfall && <span className="mono pill pill-cyan">{waterfall.trace_id}</span>}
            </div>

            {!waterfall ? (
              <div className="empty empty-state">
                <div className="empty-title">Select a trace to inspect its span waterfall</div>
                <div>View hierarchical span timings, latency attribution, bottleneck detection, and correlated logs.</div>
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                <div className="eval-summary" style={{ margin: 0 }}>
                  <div className="stat">
                    <div className="stat-value">{fmtNum(waterfall.total_duration_ms, 1)} ms</div>
                    <div className="stat-label">total trace duration</div>
                  </div>
                  <div className="stat">
                    <div className="stat-value">{waterfall.span_count}</div>
                    <div className="stat-label">spans across {waterfall.service_names.join(', ')}</div>
                  </div>
                  <div className="stat">
                    <div className="stat-value" style={{ color: waterfall.error_count > 0 ? 'var(--rose-soft)' : 'var(--emerald-soft)' }}>
                      {waterfall.error_count}
                    </div>
                    <div className="stat-label">error spans</div>
                  </div>
                  <div className="stat">
                    <div className="stat-value" style={{ fontSize: 16 }}>
                      {waterfall.bottleneck_span?.pct_of_trace}%
                    </div>
                    <div className="stat-label">bottleneck: {waterfall.bottleneck_span?.name}</div>
                  </div>
                </div>

                <div className="waterfall-wrap">
                  <div className="wf-ruler">
                    <span>Span Operation</span>
                    <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                      <span>0 ms</span>
                      <span>{fmtNum(waterfall.total_duration_ms / 2, 0)} ms</span>
                      <span>{fmtNum(waterfall.total_duration_ms, 0)} ms</span>
                    </div>
                    <span style={{ textAlign: 'right' }}>Duration</span>
                  </div>

                  {waterfall.spans.map((sp) => {
                    const isErr = sp.status !== 'ok'
                    const isBottleneck = sp.span_id && waterfall.bottleneck_span?.span_id === sp.span_id
                    return (
                      <div key={sp.id} className={`wf-row ${isErr ? 'is-error' : ''} ${isBottleneck && !isErr ? 'is-bottleneck' : ''}`}>
                        <div className="wf-op" style={{ paddingLeft: `${Math.min(sp.depth || 0, 4) * 14}px` }} title={sp.name}>
                          {sp.depth > 0 && <span className="subtle">↳</span>}
                          <span className={`log-level ${isErr ? 'lvl-error' : 'lvl-info'}`} style={{ padding: '1px 5px', fontSize: 9 }}>
                            {sp.status}
                          </span>
                          <span className="wf-op-name">{sp.name}</span>
                        </div>
                        <div className="wf-track">
                          <div
                            className={`wf-bar ${isErr ? 'bar-error' : isBottleneck ? 'bar-bottleneck' : ''}`}
                            style={{
                              left: `${Math.min(96, sp.pct_offset || 0)}%`,
                              width: `${Math.min(100 - Math.min(96, sp.pct_offset || 0), sp.pct_duration || 4)}%`,
                            }}
                          />
                        </div>
                        <div className="wf-dur">{fmtNum(sp.duration_ms, 1)} ms</div>
                      </div>
                    )
                  })}
                </div>

                <div>
                  <div className="section-label">
                    Correlated logs for {waterfall.trace_id}
                    <span className="hint">{waterfall.logs.length} event(s)</span>
                  </div>
                  {waterfall.logs.length === 0 ? (
                    <div className="hint">No logs linked to this trace_id yet.</div>
                  ) : (
                    <div className="table-wrap">
                      <table className="matrix-table">
                        <thead><tr><th>Time</th><th>Level</th><th>Pod</th><th>Message</th></tr></thead>
                        <tbody>
                          {waterfall.logs.map((l) => (
                            <tr key={l.id}>
                              <td className="mono">{fmtTime(l.timestamp)}</td>
                              <td><span className={`log-level lvl-${l.level}`}>{l.level}</span></td>
                              <td className="mono">{l.pod_name || '—'}</td>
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
          </div>
        </div>
      )}
    </div>
  )
}
