import { useCallback, useEffect, useMemo, useState } from 'react'
import { delJSON, getJSON, postJSON } from '../api'
import { fmtNum, fmtTime, pretty } from '../format'
import { Icon } from './Icons'

const STATUS_COLOR = {
  healthy: '#22c55e',
  degraded: '#f59e0b',
  critical: '#ef4444',
}

export default function ServiceMapPanel({
  projectId,
  serviceId,
  canControl,
  isAdmin,
  liveTick,
  onSelectIncident,
  onToast,
  onRefreshServices,
}) {
  const [topo, setTopo] = useState(null)
  const [selectedId, setSelectedId] = useState(serviceId)
  const [hoveredId, setHoveredId] = useState(null)
  const [selectedDetail, setSelectedDetail] = useState(null)
  const [loading, setLoading] = useState(false)
  const [cascading, setCascading] = useState(false)

  const [srcSvc, setSrcSvc] = useState('')
  const [tgtSvc, setTgtSvc] = useState('')
  const [kind, setKind] = useState('http')

  const load = useCallback(async () => {
    if (!projectId) return
    setLoading(true)
    try {
      const data = await getJSON(`/api/projects/${projectId}/topology`)
      setTopo(data)
      if (!selectedId && data.nodes?.length) {
        setSelectedId(data.nodes[0].service_id)
      }
      if (data.nodes?.length >= 2) {
        setSrcSvc((p) => p || String(data.nodes[0].service_id))
        setTgtSvc((p) => p || String(data.nodes[1].service_id))
      }
    } catch {
      /* ignore */
    } finally {
      setLoading(false)
    }
  }, [projectId, selectedId])

  useEffect(() => {
    load()
    const timer = setInterval(load, 8000)
    return () => clearInterval(timer)
  }, [load])

  useEffect(() => {
    if (liveTick) load()
  }, [liveTick, load])

  const selectedNode = useMemo(
    () => (topo?.nodes || []).find((n) => n.service_id === selectedId) || topo?.nodes?.[0] || null,
    [topo, selectedId],
  )

  useEffect(() => {
    const incId = selectedNode?.latest_incident_id
    if (!incId) {
      setSelectedDetail(null)
      return
    }
    getJSON(`/api/incidents/${incId}`)
      .then(setSelectedDetail)
      .catch(() => setSelectedDetail(null))
  }, [selectedNode?.latest_incident_id])

  const runCascade = async () => {
    if (!serviceId) return
    setCascading(true)
    try {
      const res = await postJSON('/api/simulate/cascade', { service_id: serviceId })
      onToast?.('Multi-service cascade simulated', `Chain: ${res.chain.join(' → ')}`, 'success')
      onRefreshServices?.()
      await load()
    } catch (e) {
      onToast?.('Cascade simulation failed', e.message, 'error')
    } finally {
      setCascading(false)
    }
  }

  const addEdge = async (e) => {
    e.preventDefault()
    if (!srcSvc || !tgtSvc || srcSvc === tgtSvc) return
    try {
      await postJSON(`/api/projects/${projectId}/dependencies`, {
        source_service_id: Number(srcSvc),
        target_service_id: Number(tgtSvc),
        kind,
      })
      onToast?.('Dependency added', null, 'success')
      load()
    } catch (err) {
      onToast?.('Failed to add edge', err.message, 'error')
    }
  }

  const removeEdge = async (edgeId) => {
    try {
      await delJSON(`/api/projects/${projectId}/dependencies/${edgeId}`)
      onToast?.('Dependency removed', null, 'success')
      load()
    } catch (err) {
      onToast?.('Failed to remove edge', err.message, 'error')
    }
  }

  // Compute SVG layout positions per topological layer
  const layout = useMemo(() => {
    const nodes = topo?.nodes || []
    const byLayer = {}
    nodes.forEach((n) => {
      const l = n.layer || 0
      byLayer[l] = byLayer[l] || []
      byLayer[l].push(n)
    })
    const layers = Object.keys(byLayer).map(Number).sort((a, b) => a - b)
    const maxRows = Math.max(1, ...layers.map((l) => byLayer[l].length))
    const colW = 235
    const rowH = 112
    const padX = 24
    const padY = 28
    const nodeW = 178
    const nodeH = 78
    const width = Math.max(680, layers.length * colW + padX * 2 - (colW - nodeW))
    const height = Math.max(220, maxRows * rowH + padY * 2)

    const pos = {}
    layers.forEach((l, colIdx) => {
      const colNodes = byLayer[l]
      const colOffset = ((maxRows - colNodes.length) * rowH) / 2
      colNodes.forEach((n, rowIdx) => {
        pos[n.service_id] = {
          x: padX + colIdx * colW,
          y: padY + colOffset + rowIdx * rowH,
        }
      })
    })
    return { pos, width, height, nodeW, nodeH }
  }, [topo])

  const nodes = topo?.nodes || []
  const edges = topo?.edges || []
  const chains = topo?.causal_chains || []
  const fb = topo?.feedback_summary || { total: 0, helpful_pct: null, accuracy_pct: null, recent: [] }
  const corr = selectedDetail?.correlation || {}

  return (
    <div className="tab-panel">
      <div className="section-head">
        <div>
          <div className="section-title">Service Dependency Map & Distributed RCA</div>
          <div className="hint">Cross-service correlation, multi-hop blast radius, causal propagation, and operator feedback accuracy.</div>
        </div>
        <div className="head-actions">
          {canControl && (
            <button type="button" className="btn btn-primary btn-small" onClick={runCascade} disabled={cascading || !serviceId}>
              <Icon name="network" size={14} />{cascading ? 'Simulating…' : 'Simulate Multi-Service Cascade'}
            </button>
          )}
          <button type="button" className="btn btn-ghost btn-small" onClick={load} disabled={loading}>
            <Icon name="refresh" size={14} className={loading ? 'spin' : ''} />Refresh
          </button>
        </div>
      </div>

      {/* Interactive Dependency Graph + Selected Service Inspector */}
      <div className="bottom" style={{ gridTemplateColumns: 'minmax(0, 1.45fr) minmax(0, 1fr)' }}>
        <div className="card">
          <div className="card-head">
            <span className="card-title"><Icon name="network" size={15} />Topology & Blast Radius Graph</span>
            <span className="hint">{nodes.length} service(s) · {edges.length} edge(s)</span>
          </div>

          <div className="topo-svg-wrap">
            {nodes.length === 0 ? (
              <div className="empty">No services discovered in this project.</div>
            ) : (
              <svg style={{ width: '100%', height: 'auto', display: 'block' }} viewBox={`0 0 ${layout.width} ${layout.height}`}>
                <defs>
                  <marker id="arrow-normal" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="#4b5563" />
                  </marker>
                  <marker id="arrow-impact" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="#ef4444" />
                  </marker>
                </defs>

                {edges.map((e) => {
                  const p1 = layout.pos[e.source_service_id]
                  const p2 = layout.pos[e.target_service_id]
                  if (!p1 || !p2) return null
                  const x1 = p1.x + layout.nodeW
                  const y1 = p1.y + layout.nodeH / 2
                  const x2 = p2.x
                  const y2 = p2.y + layout.nodeH / 2
                  const mx = (x1 + x2) / 2
                  const pathD = `M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`
                  const stroke = e.cascading ? '#ef4444' : e.impacted ? '#f59e0b' : '#4b5563'
                  const edgeActive = !hoveredId || e.source_service_id === hoveredId || e.target_service_id === hoveredId
                  return (
                    <g key={e.id} style={{ opacity: edgeActive ? 1 : 0.22, transition: 'opacity 0.16s ease' }}>
                      <path
                        d={pathD}
                        fill="none"
                        stroke={stroke}
                        strokeWidth={e.cascading ? 2.2 : 1.5}
                        strokeDasharray={e.cascading ? '5 4' : undefined}
                        markerEnd={e.cascading ? 'url(#arrow-impact)' : 'url(#arrow-normal)'}
                      />
                      <rect x={mx - 20} y={(y1 + y2) / 2 - 10} width="40" height="18" rx="4" fill="#0d0f14" stroke="#23262f" />
                      <text x={mx} y={(y1 + y2) / 2 + 3} textAnchor="middle" fill="#8e95a2" fontSize="10" fontFamily="JetBrains Mono, monospace">
                        {e.kind}
                      </text>
                    </g>
                  )
                })}

                {nodes.map((n) => {
                  const p = layout.pos[n.service_id]
                  if (!p) return null
                  const isSel = selectedNode?.service_id === n.service_id
                  const isConnected = !hoveredId || hoveredId === n.service_id || edges.some((e) => (e.source_service_id === hoveredId && e.target_service_id === n.service_id) || (e.target_service_id === hoveredId && e.source_service_id === n.service_id))
                  const dotCol = STATUS_COLOR[n.status] || '#8e95a2'
                  const borderCol = isSel ? '#3b82f6' : n.status === 'critical' ? '#ef4444' : n.status === 'degraded' ? '#f59e0b' : '#23262f'
                  return (
                    <g
                      key={n.service_id}
                      className="topo-node"
                      style={{ opacity: isConnected ? 1 : 0.3, transition: 'opacity 0.16s ease' }}
                      transform={`translate(${p.x}, ${p.y})`}
                      onClick={() => setSelectedId(n.service_id)}
                      onMouseEnter={() => setHoveredId(n.service_id)}
                      onMouseLeave={() => setHoveredId(null)}
                    >
                      <rect
                        width={layout.nodeW}
                        height={layout.nodeH}
                        rx="8"
                        fill={isSel ? '#161921' : '#111318'}
                        stroke={borderCol}
                        strokeWidth={isSel ? 2 : 1.2}
                      />
                      <circle cx="16" cy="22" r="4.5" fill={dotCol} />
                      <text x="28" y="26" fill="#f4f4f5" fontSize="13" fontWeight="600" fontFamily="Inter, sans-serif">
                        {n.service_name}
                      </text>
                      <text x="16" y="48" fill="#8e95a2" fontSize="11" fontFamily="JetBrains Mono, monospace">
                        {n.metrics ? `${fmtNum(n.metrics.latency_ms, 0)}ms · ${fmtNum(n.metrics.error_rate_pct, 1)}% err` : 'no telemetry'}
                      </text>
                      <text x="16" y="66" fill={n.open_incidents > 0 ? '#fca5a5' : '#636976'} fontSize="11" fontFamily="Inter, sans-serif">
                        {n.open_incidents > 0 ? `${n.open_incidents} open (${n.worst_severity})` : 'healthy'}
                      </text>
                    </g>
                  )
                })}
              </svg>
            )}
          </div>
        </div>

        {/* Selected Node Inspector */}
        <div className="card">
          <div className="card-head">
            <span className="card-title"><Icon name="zap" size={15} />Causal RCA Inspector</span>
            {selectedNode && (
              <span className={`pill ${selectedNode.status === 'healthy' ? 'pill-on' : selectedNode.status === 'degraded' ? 'pill-warn' : 'pill-off'}`}>
                <span className="dot" />{selectedNode.service_name}
              </span>
            )}
          </div>

          {!selectedNode ? (
            <div className="empty">Click a service node in the graph to inspect its dependencies and root cause.</div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              <div className="snapshot" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
                <div className="snap-cell">
                  <span className="snap-key">Status</span>
                  <span className="snap-val" style={{ color: STATUS_COLOR[selectedNode.status] }}>{selectedNode.status}</span>
                </div>
                <div className="snap-cell">
                  <span className="snap-key">Open Incidents</span>
                  <span className="snap-val">{selectedNode.open_incidents}</span>
                </div>
                <div className="snap-cell">
                  <span className="snap-key">Latency / Err</span>
                  <span className="snap-val">
                    {selectedNode.metrics ? `${fmtNum(selectedNode.metrics.latency_ms, 0)} ms / ${fmtNum(selectedNode.metrics.error_rate_pct, 2)}%` : '—'}
                  </span>
                </div>
                <div className="snap-cell">
                  <span className="snap-key">RCA Confidence</span>
                  <span className="snap-val">{selectedNode.confidence != null ? `${Math.round(selectedNode.confidence * 100)}%` : '—'}</span>
                </div>
              </div>

              {corr.root_cause_assessment ? (
                <div className="reason-row">
                  <div><strong>Likely root service:</strong> <span className="mono">{corr.root_cause_assessment.likely_root_service}</span></div>
                  {corr.root_cause_assessment.causal_chain?.length > 1 && (
                    <div><strong>Causal path:</strong> <span className="mono">{corr.root_cause_assessment.causal_chain.join(' → ')}</span></div>
                  )}
                  <div className="hint">{corr.root_cause_assessment.reason}</div>
                  {corr.blast_radius_services?.length > 0 && (
                    <div><strong>Transitive blast radius:</strong> <span className="mono">{corr.blast_radius_services.join(', ')}</span></div>
                  )}
                </div>
              ) : (
                <div className="hint">No active incident on {selectedNode.service_name}. Click "Simulate Multi-Service Cascade" to test cross-service RCA.</div>
              )}

              {corr.confidence_breakdown?.length > 0 && (
                <div>
                  <div className="section-label" style={{ marginTop: 0 }}>Confidence score breakdown</div>
                  <div style={{ display: 'grid', gap: 6 }}>
                    {corr.confidence_breakdown.map((f, i) => (
                      <div key={i} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, padding: '5px 8px', background: 'var(--well)', border: '1px solid var(--border)', borderRadius: 6 }}>
                        <span>{f.label}</span>
                        <span className="mono" style={{ color: f.delta >= 0 ? 'var(--green)' : 'var(--amber)' }}>
                          {f.delta >= 0 ? `+${Math.round(f.delta * 100)}%` : `${Math.round(f.delta * 100)}%`}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {selectedNode.latest_incident_id && onSelectIncident && (
                <button
                  type="button"
                  className="btn btn-primary btn-small"
                  onClick={() => onSelectIncident(selectedNode.service_id, selectedNode.latest_incident_id)}
                >
                  Open Incident #{selectedNode.latest_incident_id} in Overview →
                </button>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Causal Chains + Dependency Edge Editor + RCA Feedback Loop */}
      <div className="equal-grid">
        <div className="card">
          <div className="card-head">
            <span className="card-title"><Icon name="alert" size={15} />Cross-Service Causal Chains & Edges</span>
            <span className="count">{chains.length} active chain(s)</span>
          </div>

          {chains.length > 0 && (
            <div style={{ display: 'grid', gap: 8, marginBottom: 16 }}>
              {chains.map((c, idx) => (
                <div key={idx} className="reason-row">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                    <span className="mono"><strong>{c.root_service}</strong> → {c.impacted_service} ({c.kind})</span>
                    <span className="sev sev-high">cascade</span>
                  </div>
                  <div className="hint">{pretty(c.root_cause)} propagated to {pretty(c.downstream_cause)}</div>
                </div>
              ))}
            </div>
          )}

          {isAdmin && nodes.length >= 2 && (
            <form className="inline-form" onSubmit={addEdge}>
              <select value={srcSvc} onChange={(e) => setSrcSvc(e.target.value)} style={{ minWidth: 110 }}>
                {nodes.map((n) => <option key={n.service_id} value={n.service_id}>{n.service_name}</option>)}
              </select>
              <Icon name="arrow-right" size={14} />
              <select value={tgtSvc} onChange={(e) => setTgtSvc(e.target.value)} style={{ minWidth: 110 }}>
                {nodes.map((n) => <option key={n.service_id} value={n.service_id}>{n.service_name}</option>)}
              </select>
              <select value={kind} onChange={(e) => setKind(e.target.value)} style={{ minWidth: 80 }}>
                <option value="http">http</option>
                <option value="sql">sql</option>
                <option value="grpc">grpc</option>
                <option value="cache">cache</option>
              </select>
              <button type="submit" className="btn btn-ghost btn-small">Add edge</button>
            </form>
          )}

          <div className="table-wrap">
            <table className="matrix-table">
              <thead><tr><th>Source</th><th>Protocol</th><th>Target</th><th /></tr></thead>
              <tbody>
                {edges.map((e) => (
                  <tr key={e.id}>
                    <td className="mono">{e.source_service_name}</td>
                    <td><span className="pill">{e.kind}</span></td>
                    <td className="mono">{e.target_service_name}</td>
                    <td>
                      {isAdmin && (
                        <button type="button" className="btn btn-ghost btn-small" onClick={() => removeEdge(e.id)}>Remove</button>
                      )}
                    </td>
                  </tr>
                ))}
                {edges.length === 0 && <tr><td colSpan="4" className="hint">No dependency edges mapped yet.</td></tr>}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <div className="card-head">
            <span className="card-title"><Icon name="check" size={15} />RCA Feedback Loop & Accuracy</span>
            <span className="hint">{fb.total} review(s)</span>
          </div>
          <div className="eval-summary" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', marginTop: 0 }}>
            <div className="stat">
              <div className="stat-value">{fb.total}</div>
              <div className="stat-label">feedback reviews</div>
            </div>
            <div className="stat">
              <div className="stat-value" style={{ color: 'var(--green)' }}>{fb.helpful_pct != null ? `${fb.helpful_pct}%` : '—'}</div>
              <div className="stat-label">marked helpful</div>
            </div>
            <div className="stat">
              <div className="stat-value" style={{ color: 'var(--accent-soft)' }}>{fb.accuracy_pct != null ? `${fb.accuracy_pct}%` : '—'}</div>
              <div className="stat-label">accurate root cause</div>
            </div>
          </div>

          <div className="scroll" style={{ maxHeight: 260 }}>
            {fb.recent.length === 0 ? (
              <div className="hint">No operator feedback recorded yet. Submit feedback inside any Incident's K8s & Blast Radius tab.</div>
            ) : (
              fb.recent.map((r) => (
                <div key={r.id} className="reason-row">
                  <div className="reason-top">
                    <span><strong>#{r.incident_id} · {r.service_name}</strong> ({pretty(r.cause_type)})</span>
                    <span className="mono subtle">{fmtTime(r.created_at)} IST</span>
                  </div>
                  <div className="hint">
                    {r.helpful ? 'Helpful' : 'Not helpful'} · {r.correct_cause ? 'Cause accurate' : 'Cause inaccurate'}
                    {r.notes ? ` — "${r.notes}"` : ''}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
