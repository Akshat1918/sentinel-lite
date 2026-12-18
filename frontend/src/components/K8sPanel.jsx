import { useCallback, useEffect, useState } from 'react'
import { getJSON, postJSON } from '../api'
import { fmtAge, fmtNum, fmtTime, pretty } from '../format'
import { Icon } from './Icons'

const SIGNAL_TYPES = [
  { value: 'cpu_throttling', label: 'CPU throttling' },
  { value: 'oom_killed', label: 'OOMKilled' },
  { value: 'restart', label: 'Pod restart' },
  { value: 'pod_down', label: 'Pod down' },
]

export default function K8sPanel({ projectId, serviceId, serviceName, canControl, onToast }) {
  const [overview, setOverview] = useState(null)
  const [nsFilter, setNsFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')
  const [loading, setLoading] = useState(false)
  const [expandedYaml, setExpandedYaml] = useState({})

  // Signal emitter
  const [sigType, setSigType] = useState('cpu_throttling')
  const [sigPod, setSigPod] = useState('')
  const [sigNs, setSigNs] = useState('production')

  // Prometheus sync
  const [promUrl, setPromUrl] = useState('http://prometheus:9090')
  const [promBusy, setPromBusy] = useState(false)
  const [promPreview, setPromPreview] = useState('')

  const load = useCallback(async () => {
    if (!projectId) return
    setLoading(true)
    try {
      const data = await getJSON(`/api/projects/${projectId}/k8s/overview`)
      setOverview(data)
    } catch {
      /* ignore */
    } finally {
      setLoading(false)
    }
  }, [projectId])

  useEffect(() => {
    load()
    const timer = setInterval(load, 8000)
    return () => clearInterval(timer)
  }, [load])

  const copyText = async (txt, label = 'Copied') => {
    try {
      await navigator.clipboard.writeText(txt)
      onToast?.(label, 'Copied to clipboard', 'success')
    } catch {
      onToast?.('Copy failed', 'Clipboard unavailable', 'error')
    }
  }

  const emitSignal = async (e) => {
    e.preventDefault()
    if (!serviceId) return
    try {
      await postJSON(`/api/services/${serviceId}/health-signals`, {
        signal_type: sigType,
        pod_name: sigPod || `${serviceName || 'auth-api'}-7d9f6c8b4-xk2p9`,
        namespace: sigNs || 'production',
        cluster: 'prod-us-east-1',
        value: 1,
        details: { source: 'k8s-console' },
      })
      onToast?.('Health signal recorded', `${pretty(sigType)} emitted for ${serviceName}`, 'success')
      load()
    } catch (err) {
      onToast?.('Failed to emit signal', err.message, 'error')
    }
  }

  const emitBurst = async () => {
    if (!serviceId) return
    try {
      const res = await postJSON('/api/simulate/telemetry-burst', { service_id: serviceId, type: 'cpu_spike' })
      onToast?.('K8s telemetry burst generated', `${res.logs} logs · ${res.traces} spans · ${res.health_signals} health signal`, 'success')
      load()
    } catch (err) {
      onToast?.('Burst failed', err.message, 'error')
    }
  }

  const fetchPromPreview = async () => {
    try {
      const res = await fetch('/metrics')
      const txt = await res.text()
      setPromPreview(txt.split('\n').slice(0, 26).join('\n'))
    } catch {
      setPromPreview('# Failed to load /metrics')
    }
  }

  const syncPrometheus = async (e) => {
    e.preventDefault()
    if (!serviceId) return
    setPromBusy(true)
    try {
      await postJSON('/api/k8s/prometheus/sync', {
        prometheus_url: promUrl,
        service_id: serviceId,
        namespace: sigNs || 'production',
      })
      onToast?.('Prometheus sync complete', 'Sample ingested into anomaly pipeline', 'success')
      load()
    } catch (err) {
      onToast?.('Prometheus unreachable', err.message, 'error')
    } finally {
      setPromBusy(false)
    }
  }

  const summary = overview?.summary || { clusters: [], namespaces: [], nodes_count: 0, pods_count: 0, services_count: 0, critical_pods: 0, degraded_pods: 0 }
  const allPods = overview?.pods || []
  const pods = allPods.filter((p) => {
    if (nsFilter !== 'all' && p.namespace !== nsFilter) return false
    if (statusFilter !== 'all' && p.status !== statusFilter) return false
    return true
  })
  const services = overview?.services || []

  return (
    <div className="tab-panel">
      <div className="section-head">
        <div>
          <div className="section-title">Kubernetes Cluster & Service Discovery</div>
          <div className="hint">Discovered clusters, namespaces, nodes, pods, health signals, Prometheus integration & automated HPA scaling advice.</div>
        </div>
        <div className="head-actions">
          {canControl && (
            <button type="button" className="btn btn-primary btn-small" onClick={emitBurst}>
              <Icon name="sparkles" size={14} />Generate K8s Demo Burst
            </button>
          )}
          <button type="button" className="btn btn-ghost btn-small" onClick={load} disabled={loading}>
            <Icon name="refresh" size={14} className={loading ? 'spin' : ''} />Refresh
          </button>
        </div>
      </div>

      {/* Topology Summary Cards */}
      <div className="k8s-summary-grid stagger-1">
        <div className="kpi-card">
          <div className="kpi-label">Clusters & Namespaces</div>
          <div className="kpi-value">{summary.clusters.length || 1} / {summary.namespaces.length || 1}</div>
          <div className="kpi-sub">{summary.clusters.join(', ') || 'prod-us-east-1'} · {summary.namespaces.join(', ') || 'production'}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Discovered Pods</div>
          <div className="kpi-value">{summary.pods_count}</div>
          <div className="kpi-sub">Across {summary.nodes_count || 1} node(s) · {summary.services_count} services</div>
        </div>
        <div className={`kpi-card ${summary.critical_pods > 0 ? 'tone-danger' : 'tone-good'}`}>
          <div className="kpi-label">Critical Pods</div>
          <div className="kpi-value">{summary.critical_pods}</div>
          <div className="kpi-sub">{summary.degraded_pods} degraded pod(s)</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Prometheus Exporter</div>
          <div className="kpi-value" style={{ fontSize: 18 }}>GET /metrics</div>
          <div className="kpi-sub">
            <button type="button" className="link-btn" onClick={fetchPromPreview}>Preview exposition format →</button>
          </div>
        </div>
      </div>

      {promPreview && (
        <div className="card stagger-1">
          <div className="card-head">
            <span className="card-title-group"><Icon name="terminal" size={15} />Prometheus `/metrics` Exposition Preview</span>
            <button type="button" className="btn btn-ghost btn-small" onClick={() => setPromPreview('')}>Close</button>
          </div>
          <pre className="code-box" style={{ margin: 0 }}>{promPreview}</pre>
        </div>
      )}

      {/* Discovered Pods Grid */}
      <div className="card stagger-2">
        <div className="card-head">
          <span className="card-title-group"><Icon name="boxes" size={16} />Pod Fleet & Workload Health <span className="count">{pods.length}</span></span>
          <div className="head-actions">
            <div className="filter-pills">
              {['all', 'healthy', 'degraded', 'critical'].map((st) => (
                <button key={st} type="button" className={`chip-btn ${statusFilter === st ? 'active' : ''}`} onClick={() => setStatusFilter(st)}>
                  {st}
                </button>
              ))}
            </div>
            {summary.namespaces.length > 0 && (
              <select value={nsFilter} onChange={(e) => setNsFilter(e.target.value)} style={{ padding: '5px 10px', fontSize: 12 }}>
                <option value="all">All namespaces</option>
                {summary.namespaces.map((ns) => <option key={ns} value={ns}>{ns}</option>)}
              </select>
            )}
          </div>
        </div>

        {pods.length === 0 ? (
          <div className="empty">No pods discovered yet. Start the simulator or ingest metrics with `pod_name` and `namespace`.</div>
        ) : (
          <div className="pod-grid">
            {pods.map((p) => (
              <div key={`${p.service_id}-${p.display_name}`} className={`pod-card status-${p.status}`}>
                <div className="pod-head">
                  <div>
                    <div className="pod-name">{p.pod_name || p.display_name}</div>
                    <div className="hint mono">{p.namespace} · {p.node_name} · {p.service_name}</div>
                  </div>
                  <span className={`pill ${p.status === 'healthy' ? 'pill-on' : p.status === 'degraded' ? 'pill-warn' : 'pill-off'}`}>
                    <span className="dot" />{p.status}
                  </span>
                </div>

                <div className="pod-metrics">
                  <div className="pod-stat">
                    <div className="pod-stat-lbl">CPU</div>
                    <div className="pod-stat-val">{p.cpu_pct != null ? `${fmtNum(p.cpu_pct, 1)}%` : '—'}</div>
                  </div>
                  <div className="pod-stat">
                    <div className="pod-stat-lbl">Memory</div>
                    <div className="pod-stat-val">{p.memory_pct != null ? `${fmtNum(p.memory_pct, 1)}%` : '—'}</div>
                  </div>
                  <div className="pod-stat">
                    <div className="pod-stat-lbl">Latency</div>
                    <div className="pod-stat-val">{p.latency_ms != null ? `${fmtNum(p.latency_ms, 0)} ms` : '—'}</div>
                  </div>
                  <div className="pod-stat">
                    <div className="pod-stat-lbl">Error Rate</div>
                    <div className="pod-stat-val">{p.error_rate_pct != null ? `${fmtNum(p.error_rate_pct, 2)}%` : '—'}</div>
                  </div>
                </div>

                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 6 }}>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    {p.restarts > 0 && <span className="sev sev-medium">restarts: {p.restarts}</span>}
                    {p.oom_killed > 0 && <span className="sev sev-high">OOMKilled: {p.oom_killed}</span>}
                    {p.cpu_throttling > 0 && <span className="sev sev-medium">throttled: {p.cpu_throttling}</span>}
                    {p.pod_down > 0 && <span className="sev sev-high">down: {p.pod_down}</span>}
                    {p.restarts === 0 && p.oom_killed === 0 && p.cpu_throttling === 0 && p.pod_down === 0 && (
                      <span className="hint">0 restarts · 0 OOM</span>
                    )}
                  </div>
                  <span className="hint mono">{p.last_seen ? fmtAge(p.last_seen) : '—'}</span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Scaling Suggestions + Health Signal Controls */}
      <div className="equal-grid stagger-3">
        <div className="card">
          <div className="card-head">
            <span className="card-title-group"><Icon name="zap" size={16} />Scaling Suggestions (HPA / Resources)</span>
            <span className="hint">Computed from CPU, memory, throttling & OOMs</span>
          </div>
          <div style={{ display: 'grid', gap: 12 }}>
            {services.map((svc) => {
              const s = svc.scaling_suggestion
              if (!s) return null
              const isOpen = !!expandedYaml[svc.service_id]
              return (
                <div key={svc.service_id} className={`scale-card urgency-${s.urgency}`}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <div>
                      <strong style={{ fontSize: 14 }}>{s.service_name}</strong>
                      <span className="hint" style={{ marginLeft: 8 }}>{pretty(s.action)}</span>
                    </div>
                    <div className="head-actions">
                      <span className={`sev sev-${s.urgency === 'high' ? 'high' : s.urgency === 'medium' ? 'medium' : 'low'}`}>{s.urgency}</span>
                      <span className="pill pill-cyan">
                        replicas {s.current_replicas} → {s.recommended_replicas}
                      </span>
                    </div>
                  </div>
                  <div className="detail-text">{s.reason}</div>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', fontSize: 12 }}>
                    <span className="ctx-chip"><span className="lbl">CPU limit</span><span className="mono">{s.recommended_cpu_limit}</span></span>
                    <span className="ctx-chip"><span className="lbl">Mem limit</span><span className="mono">{s.recommended_memory_limit}</span></span>
                  </div>
                  {s.kubectl_command && (
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                      <code className="code-box" style={{ flex: 1 }}>{s.kubectl_command}</code>
                      <button type="button" className="btn btn-ghost btn-small" onClick={() => copyText(s.kubectl_command, 'kubectl copied')}>
                        <Icon name="copy" size={13} />
                      </button>
                    </div>
                  )}
                  {s.hpa_yaml && (
                    <div>
                      <button
                        type="button"
                        className="link-btn"
                        style={{ fontSize: 12 }}
                        onClick={() => setExpandedYaml((p) => ({ ...p, [svc.service_id]: !isOpen }))}
                      >
                        {isOpen ? 'Hide HPA manifest ▲' : 'View generated HPA v2 YAML ▼'}
                      </button>
                      {isOpen && (
                        <div style={{ marginTop: 8, position: 'relative' }}>
                          <pre className="code-box" style={{ margin: 0 }}>{s.hpa_yaml}</pre>
                          <button
                            type="button"
                            className="btn btn-ghost btn-small"
                            style={{ position: 'absolute', top: 6, right: 6 }}
                            onClick={() => copyText(s.hpa_yaml, 'HPA YAML copied')}
                          >
                            <Icon name="copy" size={12} />Copy
                          </button>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <div className="card">
            <div className="card-head">
              <span className="card-title-group"><Icon name="server" size={16} />Pod Health Signals</span>
              <span className="hint">restarts · OOMKilled · throttling</span>
            </div>
            {canControl && (
              <form className="inline-form" onSubmit={emitSignal} style={{ display: 'grid', gridTemplateColumns: '1.1fr 1.2fr 0.9fr auto', gap: 8 }}>
                <select value={sigType} onChange={(e) => setSigType(e.target.value)} style={{ minWidth: 0 }}>
                  {SIGNAL_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
                </select>
                <input value={sigPod} onChange={(e) => setSigPod(e.target.value)} placeholder={`${serviceName || 'auth-api'}-pod`} style={{ minWidth: 0 }} />
                <input value={sigNs} onChange={(e) => setSigNs(e.target.value)} placeholder="production" style={{ minWidth: 0 }} />
                <button type="submit" className="btn btn-primary btn-small">Emit</button>
              </form>
            )}
            <div className="scroll" style={{ maxHeight: 240 }}>
              {services.flatMap((s) => s.recent_health_signals || []).length === 0 ? (
                <div className="hint">No pod health signals recorded yet.</div>
              ) : (
                services
                  .flatMap((s) => s.recent_health_signals || [])
                  .sort((a, b) => b.id - a.id)
                  .slice(0, 15)
                  .map((sig) => (
                    <div key={sig.id} className="reason-row">
                      <div className="reason-top">
                        <span>
                          <span className={`sev ${sig.signal_type === 'oom_killed' || sig.signal_type === 'pod_down' ? 'sev-high' : 'sev-medium'}`} style={{ marginRight: 8 }}>
                            {pretty(sig.signal_type)}
                          </span>
                          <span className="mono">{sig.pod_name || sig.service_name}</span>
                        </span>
                        <span className="mono subtle">{fmtTime(sig.timestamp)} IST</span>
                      </div>
                      <div className="hint">ns: {sig.namespace || 'default'} · service: {sig.service_name}</div>
                    </div>
                  ))
              )}
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <span className="card-title-group"><Icon name="activity" size={16} />Prometheus Live Scrape Sync</span>
              <span className="hint">PromQL → SentinelLite</span>
            </div>
            <form className="inline-form" onSubmit={syncPrometheus}>
              <input value={promUrl} onChange={(e) => setPromUrl(e.target.value)} placeholder="http://prometheus:9090" style={{ flex: 1 }} />
              <button type="submit" className="btn btn-ghost btn-small" disabled={promBusy || !canControl || !serviceId}>
                {promBusy ? 'Syncing…' : 'Sync from Prometheus'}
              </button>
            </form>
            <div className="hint">
              Or push K8s/Prometheus samples directly to <span className="mono">POST /api/k8s/prometheus/ingest</span> using your service <span className="mono">X-API-Key</span>.
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
