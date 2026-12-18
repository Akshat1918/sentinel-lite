import { useCallback, useEffect, useRef, useState } from 'react'
import { delJSON, getJSON, getToken, patchJSON, postJSON, putJSON, setToken } from './api'
import { fmtAge, fmtNum, fmtTime, pretty } from './format'
import { useLiveStream } from './hooks/useLiveStream'
import AlertFeed from './components/AlertFeed'
import EvalCard from './components/EvalCard'
import { Icon } from './components/Icons'
import IncidentDetail from './components/IncidentDetail'
import K8sPanel from './components/K8sPanel'
import LogsTracesPanel from './components/LogsTracesPanel'
import MetricCharts from './components/MetricCharts'
import SimControls from './components/SimControls'
import ToastStack from './components/ToastStack'

const MAX_POINTS = 120

function AuthScreen({ onAuthed }) {
  const [mode, setMode] = useState('login')
  const [email, setEmail] = useState('admin@sentinel.local')
  const [password, setPassword] = useState('admin123')
  const [name, setName] = useState('Admin')
  const [orgName, setOrgName] = useState('My Org')
  const [token, setResetToken] = useState('')
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true); setErr(''); setMsg('')
    try {
      if (mode === 'login') {
        const r = await postJSON('/api/auth/login', { email, password })
        setToken(r.access_token); onAuthed(r)
      } else if (mode === 'signup') {
        const r = await postJSON('/api/auth/signup', { name, email, password, org_name: orgName })
        setToken(r.access_token); onAuthed(r)
      } else if (mode === 'reset') {
        const r = await postJSON('/api/auth/password-reset/request', { email })
        setMsg(r.reset_token ? `Reset token (local demo): ${r.reset_token}` : 'If the account exists, a reset token was issued.')
        if (r.reset_token) setResetToken(r.reset_token)
      } else if (mode === 'confirm') {
        await postJSON('/api/auth/password-reset/confirm', { token, new_password: password })
        setMsg('Password updated. You can log in now.')
        setMode('login')
      }
    } catch (e2) {
      setErr(e2.message)
    } finally { setBusy(false) }
  }

  return (
    <div className="auth-wrap">
      <div className="auth-aurora auth-aurora-1" />
      <div className="auth-aurora auth-aurora-2" />
      <form className="card auth-card" onSubmit={submit}>
        <div className="brand-mark"><span className="brand-dot" />SentinelLite</div>
        <h2>{mode === 'signup' ? 'Create workspace' : mode === 'reset' ? 'Reset password' : mode === 'confirm' ? 'Set new password' : 'Observability Console'}</h2>
        <p className="hint">Real-time anomaly detection, Kubernetes discovery, logs & trace waterfalls, and explainable RCA.</p>

        <div className="filter-pills">
          <button type="button" className={`chip-btn ${mode === 'login' ? 'active' : ''}`} onClick={() => setMode('login')}>Sign in</button>
          <button type="button" className={`chip-btn ${mode === 'signup' ? 'active' : ''}`} onClick={() => setMode('signup')}>Create account</button>
          <button type="button" className={`chip-btn ${mode === 'reset' ? 'active' : ''}`} onClick={() => setMode('reset')}>Reset password</button>
        </div>

        {mode === 'signup' && (
          <>
            <label>Name<input value={name} onChange={(e) => setName(e.target.value)} required /></label>
            <label>Organization<input value={orgName} onChange={(e) => setOrgName(e.target.value)} required /></label>
          </>
        )}
        {(mode === 'login' || mode === 'signup' || mode === 'reset') && (
          <label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></label>
        )}
        {(mode === 'login' || mode === 'signup' || mode === 'confirm') && (
          <label>{mode === 'confirm' ? 'New password' : 'Password'}<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
        )}
        {mode === 'confirm' && <label>Reset token<input value={token} onChange={(e) => setResetToken(e.target.value)} required /></label>}

        {err && <div className="err">{err}</div>}
        {msg && <div className="active-inj">{msg}</div>}

        <button className="btn btn-primary" disabled={busy} type="submit">
          {busy ? 'Authenticating…' : mode === 'login' ? 'Sign in to console' : mode === 'signup' ? 'Create account & org' : mode === 'reset' ? 'Request reset token' : 'Update password'}
        </button>

        <div className="auth-links">
          <div className="hint">Demo admin: <span className="mono">admin@sentinel.local / admin123</span></div>
          {mode === 'reset' && <button type="button" className="link-btn" onClick={() => setMode('confirm')}>I have a token</button>}
        </div>
      </form>
    </div>
  )
}

export default function App() {
  const [session, setSession] = useState(null)
  const [orgs, setOrgs] = useState([])
  const [projects, setProjects] = useState([])
  const [services, setServices] = useState([])
  const [orgId, setOrgId] = useState(null)
  const [projectId, setProjectId] = useState(null)
  const [serviceId, setServiceId] = useState(null)
  const [role, setRole] = useState('viewer')

  const [activeTab, setActiveTab] = useState('overview')
  const [pinnedTraceId, setPinnedTraceId] = useState('')
  const [tickPulse, setTickPulse] = useState(false)
  const [toasts, setToasts] = useState([])
  const toastSeq = useRef(1)

  const [metrics, setMetrics] = useState([])
  const [alerts, setAlerts] = useState([])
  const [incidents, setIncidents] = useState([])
  const [detail, setDetail] = useState(null)
  const [health, setHealth] = useState(null)
  const [now, setNow] = useState(Date.now())

  // admin & dependencies state
  const [members, setMembers] = useState([])
  const [apiKeys, setApiKeys] = useState([])
  const [settings, setSettings] = useState(null)
  const [audit, setAudit] = useState([])
  const [deps, setDeps] = useState([])
  const [adminMsg, setAdminMsg] = useState('')
  const [adminErr, setAdminErr] = useState('')
  const [newProject, setNewProject] = useState('')
  const [newService, setNewService] = useState('')
  const [newMemberEmail, setNewMemberEmail] = useState('')
  const [newMemberRole, setNewMemberRole] = useState('member')
  const [newKeyName, setNewKeyName] = useState('Ingestion key')
  const [createdKey, setCreatedKey] = useState('')
  const [depSource, setDepSource] = useState('')
  const [depTarget, setDepTarget] = useState('')
  const [depKind, setDepKind] = useState('http')

  const pushToast = useCallback((title, detailText = null, tone = 'info') => {
    const id = toastSeq.current++
    setToasts((prev) => [...prev.slice(-3), { id, title, detail: detailText, tone }])
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id))
    }, 3600)
  }, [])

  const selectedService = services.find((s) => s.id === serviceId) || null
  const canControl = role === 'admin' || role === 'member'
  const isAdmin = role === 'admin'

  const loadSession = useCallback(async () => {
    if (!getToken()) return
    try {
      const me = await getJSON('/api/auth/me')
      setSession(me.user)
      setOrgs(me.orgs || [])
      if (!orgId && me.orgs?.length) setOrgId(me.orgs[0].id)
    } catch {
      setToken(''); setSession(null)
    }
  }, [orgId])

  useEffect(() => { loadSession() }, [loadSession])

  useEffect(() => {
    if (!orgId) { setProjects([]); return }
    getJSON(`/api/orgs/${orgId}/projects`).then((ps) => {
      setProjects(ps)
      if (!projectId && ps.length) setProjectId(ps[0].id)
      const org = orgs.find((o) => o.id === orgId)
      setRole(org?.role || 'viewer')
    }).catch(() => {})
  }, [orgId, orgs]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!projectId) { setServices([]); return }
    getJSON(`/api/projects/${projectId}/services`).then((ss) => {
      setServices(ss)
      if (!serviceId && ss.length) setServiceId(ss[0].id)
      if (ss.length >= 2) {
        setDepSource((prev) => prev || String(ss[0].id))
        setDepTarget((prev) => prev || String(ss[1].id))
      } else if (ss.length === 1) {
        setDepSource(String(ss[0].id))
        setDepTarget(String(ss[0].id))
      }
    }).catch(() => {})
    getJSON(`/api/projects/${projectId}/settings`).then(setSettings).catch(() => setSettings(null))
    getJSON(`/api/projects/${projectId}/api-keys`).then(setApiKeys).catch(() => setApiKeys([]))
    getJSON(`/api/projects/${projectId}/dependencies`).then(setDeps).catch(() => setDeps([]))
  }, [projectId]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { if (orgId && isAdmin) getJSON(`/api/orgs/${orgId}/members`).then(setMembers).catch(() => setMembers([])) }, [orgId, isAdmin])
  useEffect(() => { if (orgId && isAdmin) getJSON(`/api/orgs/${orgId}/audit?limit=50`).then(setAudit).catch(() => setAudit([])) }, [orgId, isAdmin, adminMsg])

  const refresh = useCallback(async () => {
    if (!serviceId) return
    const [ms, al, inc] = await Promise.all([
      getJSON(`/api/metrics/latest?service_id=${serviceId}&limit=${MAX_POINTS}`),
      getJSON(`/api/alerts?limit=50&service_id=${serviceId}`),
      getJSON(`/api/incidents?limit=50&service_id=${serviceId}`),
    ])
    setMetrics(ms); setAlerts(al); setIncidents(inc)
  }, [serviceId])

  const refreshDetail = useCallback(async (id) => {
    if (id == null) return
    try { setDetail(await getJSON(`/api/incidents/${id}`)) } catch { /* ignore */ }
  }, [])

  const upsertIncident = useCallback((inc) => {
    setIncidents((prev) => [inc, ...prev.filter((i) => i.id !== inc.id)].sort((a, b) => b.id - a.id))
    setDetail((d) => (d && d.incident.id === inc.id ? { ...d, incident: inc } : d))
  }, [])

  const onEvent = useCallback((evt) => {
    if ((evt.type === 'metrics' || evt.type === 'alert' || evt.type === 'incident') && evt.data?.service_id !== serviceId) return
    switch (evt.type) {
      case 'metrics':
        setMetrics((prev) => prev.some((m) => m.timestamp === evt.data.timestamp) ? prev : [...prev, evt.data].slice(-MAX_POINTS))
        setTickPulse(true)
        setTimeout(() => setTickPulse(false), 750)
        break
      case 'alert':
        setAlerts((prev) => [evt.data, ...prev.filter((a) => a.id !== evt.data.id)].slice(0, 50))
        pushToast(`Alert: ${pretty(evt.data.cause_type)}`, `Severity ${evt.data.severity} · z=${evt.data.anomaly_score}`, evt.data.severity === 'high' ? 'error' : 'info')
        break
      case 'incident':
        upsertIncident(evt.data)
        break
      case 'metrics_batch': setMetrics(evt.data.slice(-MAX_POINTS)); break
      case 'alerts_batch': setAlerts(evt.data); break
      case 'incidents_batch': setIncidents(evt.data); break
      default: break
    }
  }, [serviceId, upsertIncident, pushToast])

  const { mode } = useLiveStream(onEvent, refresh, serviceId)

  useEffect(() => { if (serviceId) refresh().catch(() => {}) }, [refresh, serviceId])
  useEffect(() => { const check = () => getJSON('/health').then(setHealth).catch(() => setHealth(null)); check(); const t = setInterval(check, 10000); return () => clearInterval(t) }, [])
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t) }, [])
  useEffect(() => { if (detail || alerts.length === 0) return; const latest = alerts.find((a) => a.incident_id != null); if (latest) refreshDetail(latest.incident_id) }, [alerts, detail, refreshDetail])
  useEffect(() => { if (!detail || alerts.length === 0) return; if (alerts[0].incident_id === detail.incident.id) refreshDetail(detail.incident.id) }, [alerts]) // eslint-disable-line react-hooks/exhaustive-deps

  const logout = async () => {
    try { await postJSON('/api/auth/logout', {}) } catch { /* ignore */ }
    setToken(''); setSession(null); setMetrics([]); setAlerts([]); setIncidents([]); setDetail(null)
  }

  const openTraceInExplorer = (traceId) => {
    setPinnedTraceId(traceId)
    setActiveTab('telemetry')
  }

  const latest = metrics[metrics.length - 1]
  const prev = metrics[metrics.length - 2]
  const openIncidents = incidents.filter((i) => i.status !== 'resolved')
  const highOpen = openIncidents.filter((i) => i.severity === 'high').length
  const lastAlert = alerts[0]
  const isStale = latest && now - new Date(latest.timestamp).getTime() > 15000

  const derivedStatus = !health ? { label: 'Backend offline', tone: 'down', detail: 'Start the FastAPI backend on :8000, then refresh.' }
    : highOpen > 0 ? { label: 'Critical incident', tone: 'danger', detail: `${openIncidents.length} open incident${openIncidents.length === 1 ? '' : 's'} (${highOpen} high severity).` }
    : openIncidents.length > 0 ? { label: 'Degraded', tone: 'warn', detail: `${openIncidents.length} open incident${openIncidents.length === 1 ? '' : 's'} awaiting resolution.` }
    : isStale ? { label: 'Waiting for stream', tone: 'warn', detail: 'No fresh metric received in the last 15s.' }
    : { label: 'All systems operational', tone: 'ok', detail: 'Zero active incidents. Hybrid statistical + ML detection armed.' }

  const delta = (cur, old, digits = 0) => {
    if (cur == null || old == null) return '—'
    const d = cur - old
    return `${d > 0 ? '+' : ''}${fmtNum(d, digits)}`
  }

  const kpiCards = [
    { label: 'Throughput', value: `${fmtNum(latest?.requests_per_min, 0)}`, unit: 'rpm', sub: `Δ ${delta(latest?.requests_per_min, prev?.requests_per_min, 0)} rpm · ${fmtNum(latest?.requests, 0)}/tick`, tone: latest?.requests_per_min > 120 ? 'warn' : 'neutral' },
    { label: 'Latency', value: `${fmtNum(latest?.latency_ms, 0)}`, unit: 'ms', sub: `Δ ${delta(latest?.latency_ms, prev?.latency_ms, 0)} ms vs prev tick`, tone: latest?.latency_ms > 500 ? 'danger' : latest?.latency_ms > 300 ? 'warn' : 'neutral' },
    { label: 'Error rate', value: `${fmtNum(latest?.error_rate_pct, 2)}%`, unit: '', sub: `Δ ${delta(latest?.error_rate_pct, prev?.error_rate_pct, 2)}% vs prev tick`, tone: latest?.error_rate_pct > 8 ? 'danger' : latest?.error_rate_pct > 3 ? 'warn' : 'neutral' },
    { label: 'CPU / Mem', value: `${fmtNum(latest?.cpu_pct, 0)}%`, unit: `/ ${fmtNum(latest?.memory_pct, 0)}%`, sub: `Cluster resource utilization`, tone: (latest?.cpu_pct > 85 || latest?.memory_pct > 85) ? 'danger' : (latest?.cpu_pct > 75 || latest?.memory_pct > 75) ? 'warn' : 'good' },
    { label: 'Open incidents', value: String(openIncidents.length), unit: '', sub: highOpen > 0 ? `${highOpen} high severity` : `${alerts.length} alerts in feed`, tone: highOpen > 0 ? 'danger' : openIncidents.length > 0 ? 'warn' : 'good' },
    { label: 'Stream status', value: mode, unit: '', sub: latest ? `Fresh ${fmtAge(latest.timestamp)}` : 'No points yet', tone: mode === 'live' ? 'good' : mode === 'polling' ? 'warn' : 'neutral' },
  ]

  const doAdmin = async (fn, okMsg) => {
    setAdminErr(''); setAdminMsg('')
    try {
      await fn()
      setAdminMsg(okMsg)
      pushToast(okMsg, null, 'success')
    } catch (e) {
      setAdminErr(e.message)
      pushToast('Admin error', e.message, 'error')
    }
  }

  if (!session) {
    return (
      <AuthScreen
        onAuthed={(r) => {
          setSession(r.user)
          setOrgs(r.orgs || [])
          if (r.orgs?.[0]) setOrgId(r.orgs[0].id)
        }}
      />
    )
  }

  return (
    <div className="app">
      {/* Sticky Top Command Bar */}
      <header className="topbar">
        <div className="topbar-main">
          <div className="brand-row">
            <div className="brand-mark"><span className="brand-dot" />SentinelLite</div>
            <span className={`status-pill tone-${derivedStatus.tone}`}><span className="status-dot" />{derivedStatus.label}</span>
            <span className={`stream-pill ${mode === 'live' ? 'pill-on' : mode === 'polling' ? 'pill-warn' : 'pill-off'}`}>
              <span className="dot" />{mode === 'live' ? 'WebSocket live' : mode === 'polling' ? 'Polling fallback' : 'Connecting…'}
            </span>
          </div>

          <div className="header-meta">
            <div className="tenant-selectors">
              <div className="select-pill">
                <span>Org</span>
                <select value={orgId || ''} onChange={(e) => { setOrgId(Number(e.target.value)); setProjectId(null); setServiceId(null); setDetail(null) }}>
                  {orgs.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                </select>
              </div>
              <div className="select-pill">
                <span>Project</span>
                <select value={projectId || ''} onChange={(e) => { setProjectId(Number(e.target.value)); setServiceId(null); setDetail(null) }}>
                  {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </div>
              <div className="select-pill">
                <span>Service</span>
                <select value={serviceId || ''} onChange={(e) => { setServiceId(Number(e.target.value)); setDetail(null); setMetrics([]); setAlerts([]); setIncidents([]) }}>
                  {services.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
              </div>
            </div>

            <div className="user-chip">
              <span>{session.email}</span>
              <span className="role-tag">{role}</span>
            </div>
            <button type="button" className="btn btn-ghost btn-small" onClick={logout} title="Sign out">
              <Icon name="logout" size={14} />Logout
            </button>
          </div>
        </div>

        <nav className="nav-tabs" aria-label="Workspace navigation">
          <button type="button" className={`nav-tab ${activeTab === 'overview' ? 'active' : ''}`} onClick={() => setActiveTab('overview')}>
            <Icon name="activity" size={15} />Overview & Incidents
            {openIncidents.length > 0 && <span className={`nav-badge ${highOpen > 0 ? 'danger' : 'warn'}`}>{openIncidents.length}</span>}
          </button>
          <button type="button" className={`nav-tab ${activeTab === 'k8s' ? 'active' : ''}`} onClick={() => setActiveTab('k8s')}>
            <Icon name="boxes" size={15} />Kubernetes & Scaling
          </button>
          <button type="button" className={`nav-tab ${activeTab === 'telemetry' ? 'active' : ''}`} onClick={() => setActiveTab('telemetry')}>
            <Icon name="trace" size={15} />Logs & Traces
          </button>
          <button type="button" className={`nav-tab ${activeTab === 'chaos' ? 'active' : ''}`} onClick={() => setActiveTab('chaos')}>
            <Icon name="zap" size={15} />Simulator & Eval
          </button>
          <button type="button" className={`nav-tab ${activeTab === 'admin' ? 'active' : ''}`} onClick={() => setActiveTab('admin')}>
            <Icon name="settings" size={15} />Settings & Admin
          </button>

          <div className="nav-spacer" />
          <div className="clock-chip">
            {new Date(now).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false })} IST
          </div>
        </nav>
      </header>

      {/* TAB 1: OVERVIEW & INCIDENTS */}
      {activeTab === 'overview' && (
        <div className="tab-panel">
          <section className={`status-banner tone-${derivedStatus.tone} stagger-1`}>
            <div className="status-banner-left">
              <span className="status-banner-title">{derivedStatus.label}</span>
              <span className="status-banner-detail">{derivedStatus.detail}</span>
            </div>
            <div className="status-banner-right">
              <span>Backend: <strong>{health ? 'connected' : 'offline'}</strong></span>
              <span>Service: <strong className="mono">{selectedService?.name || '—'}</strong></span>
              <span>Last alert: <strong>{lastAlert ? `${pretty(lastAlert.cause_type)} · ${fmtAge(lastAlert.event_ts)}` : 'none'}</strong></span>
            </div>
          </section>

          <section className="kpi-grid stagger-2">
            {kpiCards.map((c) => (
              <div key={c.label} className={`kpi-card tone-${c.tone} ${tickPulse ? 'pulse-tick' : ''}`}>
                <div className="kpi-label">{c.label}</div>
                <div className="kpi-value">
                  {c.value} {c.unit && <span className="unit" style={{ fontSize: 13 }}>{c.unit}</span>}
                </div>
                <div className="kpi-sub">{c.sub}</div>
              </div>
            ))}
          </section>

          {latest && (latest.pod_name || latest.namespace || latest.cluster || latest.trace_id) && (
            <section className="context-strip stagger-2">
              <div className="context-chips">
                <span className="meta-label" style={{ color: 'var(--cyan)' }}>Live K8s & Trace Context</span>
                {latest.cluster && <span className="ctx-chip"><span className="lbl">cluster</span><span className="mono">{latest.cluster}</span></span>}
                {latest.namespace && <span className="ctx-chip"><span className="lbl">ns</span><span className="mono">{latest.namespace}</span></span>}
                {latest.pod_name && <span className="ctx-chip"><span className="lbl">pod</span><span className="mono">{latest.pod_name}</span></span>}
                {latest.node_name && <span className="ctx-chip"><span className="lbl">node</span><span className="mono">{latest.node_name}</span></span>}
              </div>
              {latest.trace_id && (
                <button type="button" className="trace-link" onClick={() => openTraceInExplorer(latest.trace_id)}>
                  <Icon name="trace" size={12} />Latest trace: {latest.trace_id}
                </button>
              )}
            </section>
          )}

          <div className="stagger-3">
            <MetricCharts metrics={metrics} alerts={alerts} />
          </div>

          <section className="bottom stagger-4">
            <AlertFeed alerts={alerts} selectedIncidentId={detail?.incident?.id} onSelect={(id) => refreshDetail(id)} />
            <IncidentDetail
              detail={detail}
              canControl={canControl}
              onOpenTrace={openTraceInExplorer}
              onToast={pushToast}
              onChanged={() => { refresh(); if (detail) refreshDetail(detail.incident.id) }}
            />
          </section>
        </div>
      )}

      {/* TAB 2: KUBERNETES & SCALING */}
      {activeTab === 'k8s' && (
        <K8sPanel
          projectId={projectId}
          serviceId={serviceId}
          serviceName={selectedService?.name}
          canControl={canControl}
          onToast={pushToast}
        />
      )}

      {/* TAB 3: LOGS & TRACES */}
      {activeTab === 'telemetry' && (
        <LogsTracesPanel
          serviceId={serviceId}
          serviceName={selectedService?.name}
          canControl={canControl}
          pinnedTraceId={pinnedTraceId}
          onClearPinnedTrace={() => setPinnedTraceId('')}
          onToast={pushToast}
        />
      )}

      {/* TAB 4: SIMULATOR & EVAL */}
      {activeTab === 'chaos' && (
        <div className="tab-panel">
          <div className="section-head">
            <div>
              <div className="section-title">Anomaly Simulation & Detector Evaluation</div>
              <div className="hint">Inject realistic failure profiles or run the 9-minute walk-forward detection benchmark.</div>
            </div>
          </div>
          <section className="equal-grid stagger-1">
            <SimControls
              serviceId={serviceId}
              serviceName={selectedService?.name}
              canControl={canControl}
              onActivity={refresh}
              onToast={pushToast}
            />
            <EvalCard
              serviceId={serviceId}
              projectId={projectId}
              canControl={canControl}
              onToast={pushToast}
            />
          </section>
        </div>
      )}

      {/* TAB 5: SETTINGS & ADMIN */}
      {activeTab === 'admin' && (
        <div className="tab-panel">
          {adminErr && <div className="err">{adminErr}</div>}
          {adminMsg && <div className="active-inj">{adminMsg}</div>}

          <section className="card stagger-1">
            <div className="card-head">
              <span className="card-title-group"><Icon name="settings" size={16} />Project Thresholds & Service API Keys</span>
              <span className="hint">{isAdmin ? 'Admin edit access' : 'Read-only for your role'}</span>
            </div>
            <div className="admin-grid">
              <div>
                <div className="section-label" style={{ marginTop: 0 }}>Detection thresholds & incident timers</div>
                {settings && (
                  <div className="settings-grid">
                    {[
                      ['z_flag', 'Z flag'], ['z_strong_single', 'Z strong single'], ['z_corroborate', 'Z corroborate'], ['if_min_corroborate', 'IF min corroborate'],
                      ['z_strong', 'Z strong severity'], ['cooldown_seconds', 'Cooldown (s)'], ['merge_seconds', 'Merge (s)'], ['resolve_seconds', 'Auto-resolve (s)'],
                    ].map(([k, label]) => (
                      <label key={k} className="setting-field">
                        <span>{label}</span>
                        <input type="number" step="any" value={settings[k]} disabled={!isAdmin} onChange={(e) => setSettings({ ...settings, [k]: Number(e.target.value) })} />
                      </label>
                    ))}
                  </div>
                )}
                {isAdmin && settings && (
                  <button type="button" className="btn btn-primary btn-small" onClick={() => doAdmin(async () => { const s = await putJSON(`/api/projects/${projectId}/settings`, settings); setSettings(s) }, 'Detection settings saved')}>
                    Save settings
                  </button>
                )}
              </div>

              <div>
                <div className="section-label" style={{ marginTop: 0 }}>API keys (per service)</div>
                <div className="hint" style={{ marginBottom: 10 }}>
                  Authenticate <span className="mono">POST /api/metrics</span>, <span className="mono">/api/logs</span>, <span className="mono">/api/traces</span>, and <span className="mono">/api/k8s/health-signals</span> with header <span className="mono">X-API-Key</span>.
                </div>
                {isAdmin && (
                  <div className="inline-form">
                    <input value={newKeyName} onChange={(e) => setNewKeyName(e.target.value)} placeholder="Key name" />
                    <button
                      type="button"
                      className="btn btn-primary btn-small"
                      disabled={!serviceId}
                      onClick={() => doAdmin(async () => {
                        const r = await postJSON(`/api/projects/${projectId}/services/${serviceId}/api-keys`, { name: newKeyName })
                        setCreatedKey(r.key)
                        setApiKeys(await getJSON(`/api/projects/${projectId}/api-keys`))
                      }, 'API key created')}
                    >
                      Create key for {selectedService?.name}
                    </button>
                  </div>
                )}
                {createdKey && (
                  <div className="action-box" style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                    <span>New key: <span className="mono">{createdKey}</span></span>
                    <button type="button" className="btn btn-ghost btn-small" onClick={() => { navigator.clipboard.writeText(createdKey); pushToast('API key copied', null, 'success') }}>
                      <Icon name="copy" size={13} />Copy
                    </button>
                  </div>
                )}
                <div className="table-wrap">
                  <table className="matrix-table">
                    <thead><tr><th>Name</th><th>Service</th><th>Prefix</th><th>Last used</th><th>Status</th><th /></tr></thead>
                    <tbody>
                      {apiKeys.map((k) => (
                        <tr key={k.id}>
                          <td>{k.name}</td>
                          <td>{k.service_name || k.service_id}</td>
                          <td className="mono">{k.key_prefix}</td>
                          <td className="mono">{k.last_used_at ? fmtTime(k.last_used_at) : '—'}</td>
                          <td><span className={`matrix-status ${k.revoked_at ? 'tone-danger' : 'ok'}`}>{k.revoked_at ? 'revoked' : 'active'}</span></td>
                          <td>
                            {isAdmin && !k.revoked_at && (
                              <button type="button" className="btn btn-ghost btn-small" onClick={() => doAdmin(async () => { await postJSON(`/api/projects/${projectId}/api-keys/${k.id}/revoke`, {}); setApiKeys(await getJSON(`/api/projects/${projectId}/api-keys`)) }, 'Key revoked')}>
                                Revoke
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                      {apiKeys.length === 0 && <tr><td colSpan="6" className="hint">No API keys created yet.</td></tr>}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </section>

          <section className="card stagger-2">
            <div className="card-head">
              <span className="card-title-group"><Icon name="trace" size={16} />Service Dependency Map (Blast Radius)</span>
              <span className="hint">Defines upstream/downstream impact edges</span>
            </div>
            {isAdmin && services.length >= 2 && (
              <div className="inline-form">
                <select value={depSource} onChange={(e) => setDepSource(e.target.value)}>
                  {services.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
                <Icon name="arrow-right" size={14} />
                <select value={depTarget} onChange={(e) => setDepTarget(e.target.value)}>
                  {services.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
                <select value={depKind} onChange={(e) => setDepKind(e.target.value)}>
                  <option value="http">http</option>
                  <option value="grpc">grpc</option>
                  <option value="sql">sql</option>
                  <option value="cache">cache</option>
                </select>
                <button
                  type="button"
                  className="btn btn-primary btn-small"
                  onClick={() => doAdmin(async () => {
                    await postJSON(`/api/projects/${projectId}/dependencies`, { source_service_id: Number(depSource), target_service_id: Number(depTarget), kind: depKind })
                    setDeps(await getJSON(`/api/projects/${projectId}/dependencies`))
                  }, 'Dependency edge added')}
                >
                  Add dependency
                </button>
              </div>
            )}
            <div className="table-wrap">
              <table className="matrix-table">
                <thead><tr><th>Upstream Source</th><th>Kind</th><th>Downstream Target</th><th /></tr></thead>
                <tbody>
                  {deps.map((d) => (
                    <tr key={d.id}>
                      <td className="mono">{d.source_service_name || d.source_service_id}</td>
                      <td><span className="pill pill-violet">{d.kind}</span></td>
                      <td className="mono">{d.target_service_name || d.target_service_id}</td>
                      <td>
                        {isAdmin && (
                          <button type="button" className="btn btn-ghost btn-small" onClick={() => doAdmin(async () => { await delJSON(`/api/projects/${projectId}/dependencies/${d.id}`); setDeps(await getJSON(`/api/projects/${projectId}/dependencies`)) }, 'Dependency removed')}>
                            Remove
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {deps.length === 0 && <tr><td colSpan="4" className="hint">No service dependencies mapped yet. Add a second service below to map edges.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>

          {isAdmin && (
            <section className="card stagger-3">
              <div className="card-head">
                <span className="card-title-group"><Icon name="server" size={16} />Organization Admin · Projects, Services, Members & Audit Log</span>
                <span className="pill pill-violet">RBAC: admin</span>
              </div>
              <div className="admin-grid">
                <div>
                  <div className="section-label" style={{ marginTop: 0 }}>Create project / service</div>
                  <div className="inline-form">
                    <input value={newProject} onChange={(e) => setNewProject(e.target.value)} placeholder="New project name" />
                    <button type="button" className="btn btn-ghost btn-small" onClick={() => doAdmin(async () => { await postJSON(`/api/orgs/${orgId}/projects`, { name: newProject }); setNewProject(''); setProjects(await getJSON(`/api/orgs/${orgId}/projects`)) }, 'Project created')}>Add project</button>
                  </div>
                  <div className="inline-form">
                    <input value={newService} onChange={(e) => setNewService(e.target.value)} placeholder="New service name" />
                    <button type="button" className="btn btn-ghost btn-small" disabled={!projectId} onClick={() => doAdmin(async () => { await postJSON(`/api/projects/${projectId}/services`, { name: newService }); setNewService(''); setServices(await getJSON(`/api/projects/${projectId}/services`)) }, 'Service created')}>Add service</button>
                  </div>

                  <div className="section-label">Members & roles</div>
                  <div className="inline-form">
                    <input value={newMemberEmail} onChange={(e) => setNewMemberEmail(e.target.value)} placeholder="member@email" />
                    <select value={newMemberRole} onChange={(e) => setNewMemberRole(e.target.value)}>
                      <option value="admin">admin</option>
                      <option value="member">member</option>
                      <option value="viewer">viewer</option>
                    </select>
                    <button type="button" className="btn btn-ghost btn-small" onClick={() => doAdmin(async () => { await postJSON(`/api/orgs/${orgId}/members`, { email: newMemberEmail, role: newMemberRole }); setNewMemberEmail(''); setMembers(await getJSON(`/api/orgs/${orgId}/members`)) }, 'Member added')}>Add member</button>
                  </div>
                  <div className="table-wrap">
                    <table className="matrix-table">
                      <thead><tr><th>Email</th><th>Name</th><th>Role</th><th /></tr></thead>
                      <tbody>
                        {members.map((m) => (
                          <tr key={m.id}>
                            <td>{m.email}</td>
                            <td>{m.name}</td>
                            <td>
                              <select value={m.role} onChange={(e) => doAdmin(async () => { await patchJSON(`/api/orgs/${orgId}/members/${m.user_id}`, { role: e.target.value }); setMembers(await getJSON(`/api/orgs/${orgId}/members`)) }, 'Role updated')}>
                                <option value="admin">admin</option>
                                <option value="member">member</option>
                                <option value="viewer">viewer</option>
                              </select>
                            </td>
                            <td>
                              <button type="button" className="btn btn-ghost btn-small" onClick={() => doAdmin(async () => { await delJSON(`/api/orgs/${orgId}/members/${m.user_id}`); setMembers(await getJSON(`/api/orgs/${orgId}/members`)) }, 'Member removed')}>Remove</button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                <div>
                  <div className="section-label" style={{ marginTop: 0 }}>Security & admin audit log</div>
                  <div className="table-wrap" style={{ maxHeight: 420, overflowY: 'auto' }}>
                    <table className="matrix-table">
                      <thead><tr><th>Time</th><th>User</th><th>Action</th><th>Target</th></tr></thead>
                      <tbody>
                        {audit.map((a) => (
                          <tr key={a.id}>
                            <td className="mono">{fmtTime(a.created_at)}</td>
                            <td>{a.user_email || '—'}</td>
                            <td className="mono">{a.action}</td>
                            <td className="mono">{a.target_type || ''}{a.target_id ? `#${a.target_id}` : ''}</td>
                          </tr>
                        ))}
                        {audit.length === 0 && <tr><td colSpan="4" className="hint">No audit events recorded yet.</td></tr>}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            </section>
          )}
        </div>
      )}

      <footer className="footer">
        SentinelLite · Real-Time Anomaly Detection, Kubernetes Discovery, Logs & Traces · Times shown in IST, stored in UTC
      </footer>

      <ToastStack toasts={toasts} onDismiss={(id) => setToasts((prev) => prev.filter((t) => t.id !== id))} />
    </div>
  )
}
