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

export default function K8sPanel({ projectId, serviceId, serviceName, canControl, liveTick, onToast }) {
  const [overview, setOverview] = useState(null)
  const [nsFilter, setNsFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')
  const [loading, setLoading] = useState(false)
  const [expandedYaml, setExpandedYaml] = useState({})

  const [sigType, setSigType] = useState('cpu_throttling')
  const [sigPod, setSigPod] = useState('')
  const [sigNs, setSigNs] = useState('production')

  const [promUrl, setPromUrl] = useState('http://prometheus:9090')
  const [promBusy, setPromBusy] = useState(false)
  const [promPreview, setPromPreview] = useState('')

  const load = useCallback(async () => {
    if (!projectId) return
    setLoading(true)
    try {
      setOverview(await getJSON(`/api/projects/${projectId}/k8s/overview`))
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

  useEffect(() => {
    if (liveTick) load()
  }, [liveTick, load])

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
      onToast?.('Health signal recorded', `${pretty(sigType)} emitted`, 'success')
      load()
    } catch (err) {
      onToast?.('Failed to emit signal', err.message, 'error')
    }
  }

  const emitBurst = async () => {
    if (!serviceId) return
    try {
      const res = await postJSON('/api/simulate/telemetry-burst', { service_id: serviceId, type: 'cpu_spike' })
      onToast?.('K8s telemetry generated', `${res.logs} logs · ${res.traces} spans · ${res.health_signals} signal(s)`, 'success')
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
      await postJSON('/api/k8s/prometheus/sync', { prometheus_url: promUrl, service_id: serviceId, namespace: sigNs || 'production' })
      onToast?.('Prometheus sync complete', null, 'success')
      load()
    } catch (err) {
      onToast?.('Prometheus unreachable', err.message, 'error')
    } finally {
      setPromBusy(false)
    }
  }

  const summary = overview?.summary || { clusters: [], namespaces: [], nodes_count: 0, pods_count: 0, services_count: 0, critical_pods: 0, degraded_pods: 0 }
  const allPods = overview?.pods || []
  const pods = allPods.filter((p) => (nsFilter === 'all' || p.namespace === nsFilter) && (statusFilter === 'all' || p.status === statusFilter))
  const services = overview?.services || []

  return (
    <div className="tab-panel">
      <div className="section-head">
        <div>
          <div className="section-title">Kubernetes & Scaling</div>
          <div className="hint">Discovered clusters, pods, health signals, Prometheus exporter, and automated HPA scaling recommendations.</div>
        </div>
        <div className="head-actions">
          {canControl && (
            <button type="button" className="btn btn-primary btn-small" onClick={emitBurst}>
              <Icon name="terminal" size={14} />Generate K8s Sample
            </button>
          )}
          <button type="button" className="btn btn-ghost btn-small" onClick={load} disabled={loading}>
            <Icon name="refresh" size={14} className={loading ? 'spin' : ''} />Refresh
          </button>
        </div>
      </div>

      <div className="k8s-summary-grid">
        <div className="stat-cell">
          <div className="stat-lbl">Clusters / Namespaces</div>
          <div className="stat-val">{summary.clusters.length || 1} / {summary.namespaces.length || 1}</div>
          <div className="stat-sub">{summary.clusters.join(', ') || 'prod-us-east-1'}</div>
        </div>
        <div className="stat-cell">
          <div className="stat-lbl">Discovered Pods</div>
          <div className="stat-val">{summary.pods_count}</div>
          <div className="stat-sub">{summary.nodes_count || 1} node(s) · {summary.services_count} service(s)</div>
        </div>
        <div className="stat-cell">
          <div className="stat-lbl">Critical / Degraded</div>
          <div className={`stat-val ${summary.critical_pods > 0 ? 'tone-danger' : summary.degraded_pods > 0 ? 'tone-warn' : 'tone-good'}`}>
            {summary.critical_pods} / {summary.degraded_pods}
          </div>
          <div className="stat-sub">Real-time workload status</div>
        </div>
        <div className="stat-cell">
          <div className="stat-lbl">Prometheus Exporter</div>
          <div className="stat-val" style={{ fontSize: 16 }}>GET /metrics</div>
          <div className="stat-sub">
            <button type="button" className="link-btn" onClick={fetchPromPreview}>Inspect output →</button>
          </div>
        </div>
      </div>

      {promPreview && (
        <div className="card">
          <div className="card-head">
            <span className="card-title"><Icon name="terminal" size={15} />Prometheus /metrics Preview</span>
            <button type="button" className="btn btn-ghost btn-small" onClick={() => setPromPreview('')}>Close</button>
          </div>
          <pre className="code-box" style={{ margin: 0 }}>{promPreview}</pre>
        </div>
      )}

      <div className="card">
        <div className="card-head">
          <span className="card-title"><Icon name="boxes" size={15} />Discovered Pods <span className="count">{pods.length}</span></span>
          <div className="head-actions">
            <div className="filter-pills">
              {['all', 'healthy', 'degraded', 'critical'].map((st) => (
                <button key={st} type="button" className={`chip-btn ${statusFilter === st ? 'active' : ''}`} onClick={() => setStatusFilter(st)}>
                  {st}
                </button>
              ))}
            </div>
            {summary.namespaces.length > 0 && (
              <select value={nsFilter} onChange={(e) => setNsFilter(e.target.value)} style={{ padding: '6px 32px 6px 10px', fontSize: 12 }}>
                <option value="all">All namespaces</option>
                {summary.namespaces.map((ns) => <option key={ns} value={ns}>{ns}</option>)}
              </select>
            )}
          </div>
        </div>

        {pods.length === 0 ? (
          <div className="empty">No pods discovered yet.</div>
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
                  <div><div className="pod-stat-lbl">CPU</div><div className="pod-stat-val">{p.cpu_pct != null ? `${fmtNum(p.cpu_pct, 1)}%` : '—'}</div></div>
                  <div><div className="pod-stat-lbl">Memory</div><div className="pod-stat-val">{p.memory_pct != null ? `${fmtNum(p.memory_pct, 1)}%` : '—'}</div></div>
                  <div><div className="pod-stat-lbl">Latency</div><div className="pod-stat-val">{p.latency_ms != null ? `${fmtNum(p.latency_ms, 0)} ms` : '—'}</div></div>
                  <div><div className="pod-stat-lbl">Error Rate</div><div className="pod-stat-val">{p.error_rate_pct != null ? `${fmtNum(p.error_rate_pct, 2)}%` : '—'}</div></div>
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

      <div className="equal-grid">
        <div className="card">
          <div className="card-head">
            <span className="card-title"><Icon name="zap" size={15} />Scaling Recommendations</span>
            <span className="hint">HPA & container limits</span>
          </div>
          <div style={{ display: 'grid', gap: 14 }}>
            {services.map((svc) => {
              const s = svc.scaling_suggestion
              if (!s) return null
              const isOpen = !!expandedYaml[svc.service_id]
              return (
                <div key={svc.service_id} className="scale-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <div>
                      <strong style={{ fontSize: 13.5 }}>{s.service_name}</strong>
                      <span className="hint" style={{ marginLeft: 8 }}>{pretty(s.action)}</span>
                    </div>
                    <div className="head-actions">
                      <span className={`sev sev-${s.urgency === 'high' ? 'high' : s.urgency === 'medium' ? 'medium' : 'low'}`}>{s.urgency}</span>
                      <span className="pill">replicas {s.current_replicas} → {s.recommended_replicas}</span>
                    </div>
                  </div>
                  <div className="detail-text">{s.reason}</div>
                  <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', fontSize: 12 }}>
                    <span className="meta-kv"><span className="meta-k">CPU limit</span><span className="meta-v">{s.recommended_cpu_limit}</span></span>
                    <span className="meta-kv"><span className="meta-k">Mem limit</span><span className="meta-v">{s.recommended_memory_limit}</span></span>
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
                      <button type="button" className="link-btn" style={{ fontSize: 12 }} onClick={() => setExpandedYaml((p) => ({ ...p, [svc.service_id]: !isOpen }))}>
                        {isOpen ? 'Hide HPA manifest ▲' : 'View HPA v2 YAML ▼'}
                      </button>
                      {isOpen && (
                        <div style={{ marginTop: 8, position: 'relative' }}>
                          <pre className="code-box" style={{ margin: 0 }}>{s.hpa_yaml}</pre>
                          <button type="button" className="btn btn-ghost btn-small" style={{ position: 'absolute', top: 6, right: 6 }} onClick={() => copyText(s.hpa_yaml, 'HPA YAML copied')}>
                            Copy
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

        <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
          <div className="card">
            <div className="card-head">
              <span className="card-title"><Icon name="server" size={15} />Pod Health Signals</span>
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
              <span className="card-title"><Icon name="activity" size={15} />Prometheus Scrape Sync</span>
              <span className="hint">PromQL → SentinelLite</span>
            </div>
            <form className="inline-form" onSubmit={syncPrometheus}>
              <input value={promUrl} onChange={(e) => setPromUrl(e.target.value)} placeholder="http://prometheus:9090" style={{ flex: 1 }} />
              <button type="submit" className="btn btn-ghost btn-small" disabled={promBusy || !canControl || !serviceId}>
                {promBusy ? 'Syncing…' : 'Sync now'}
              </button>
            </form>
            <div className="hint">
              Or ingest directly via <span className="mono">POST /api/k8s/prometheus/ingest</span> with your service <span className="mono">X-API-Key</span>.
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
