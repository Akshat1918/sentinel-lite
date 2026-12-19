import { useCallback, useEffect, useRef, useState } from 'react'
import { delJSON, getJSON, getToken, patchJSON, postJSON, putJSON, setToken } from './api'
import { fmtAge, fmtNum, fmtTime, pretty } from './format'
import { useLiveStream } from './hooks/useLiveStream'
import AlertFeed from './components/AlertFeed'
import EvalCard from './components/EvalCard'
import GuideDrawer from './components/GuideDrawer'
import { Icon } from './components/Icons'
import IncidentDetail from './components/IncidentDetail'
import K8sPanel from './components/K8sPanel'
import LogsTracesPanel from './components/LogsTracesPanel'
import MetricCharts from './components/MetricCharts'
import ServiceMapPanel from './components/ServiceMapPanel'
import SimControls from './components/SimControls'
import ToastStack from './components/ToastStack'

const MAX_POINTS = 120

function Sparkline({ values, color = '#3b82f6' }) {
  if (!values || values.length < 2) return null
  const pts = values.slice(-24)
  const min = Math.min(...pts)
  const max = Math.max(...pts)
  const span = max - min || 1
  const coords = pts
    .map((v, i) => {
      const x = (i / (pts.length - 1)) * 72
      const y = 18 - ((v - min) / span) * 14
      return `${x.toFixed(1)},${y.toFixed(1)}`
    })
    .join(' ')
  return (
    <svg className="sparkline" width="72" height="20" viewBox="0 0 72 20" aria-hidden="true">
      <polyline fill="none" stroke={color} strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" points={coords} />
    </svg>
  )
}

const TAB_TITLES = {
  overview: 'Overview & Incidents',
  topology: 'Service Map & Distributed RCA',
  k8s: 'Kubernetes & Scaling',
  telemetry: 'Logs & Traces',
  chaos: 'Simulator & Evaluation',
  admin: 'Settings & Admin',
}

const TAB_SHORT_TITLES = {
  overview: 'Overview',
  topology: 'Map & RCA',
  k8s: 'Kubernetes',
  telemetry: 'Logs & Traces',
  chaos: 'Simulator',
  admin: 'Admin',
}

const MOBILE_TABS = [
  { id: 'overview', label: 'Overview', icon: 'activity' },
  { id: 'topology', label: 'Map & RCA', icon: 'network' },
  { id: 'k8s', label: 'K8s', icon: 'boxes' },
  { id: 'telemetry', label: 'Logs & Traces', icon: 'trace' },
  { id: 'chaos', label: 'Simulator', icon: 'zap' },
  { id: 'admin', label: 'Admin', icon: 'settings' },
]

function BrandLogo() {
  return (
    <div className="brand-lockup">
      <div className="brand-emblem" aria-hidden="true">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none">
          <path
            d="M3 12h4l2.5-6 4 12 2.5-6H21"
            stroke="url(#sl-pulse)"
            strokeWidth="2.4"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <defs>
            <linearGradient id="sl-pulse" x1="3" y1="12" x2="21" y2="12" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#60a5fa" />
              <stop offset="60%" stopColor="#93c5fd" />
              <stop offset="100%" stopColor="#34d399" />
            </linearGradient>
          </defs>
        </svg>
      </div>
      <div className="brand-copy">
        <span className="brand-name">SentinelLite</span>
        <span className="brand-sub">AIOps Console</span>
      </div>
    </div>
  )
}

function AuthScreen({ onAuthed, initialMode = 'login' }) {
  const [mode, setMode] = useState(initialMode)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [orgName, setOrgName] = useState('My Org')
  const [token, setResetToken] = useState('')
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => { setMode(initialMode) }, [initialMode])

  const loginAsDemo = async () => {
    setBusy(true); setErr(''); setMsg('')
    try {
      const r = await postJSON('/api/auth/login', { email: 'demo@sentinel.local', password: 'demo1234' })
      setToken(r.access_token); onAuthed(r)
    } catch (e2) {
      setErr(e2.message)
    } finally { setBusy(false) }
  }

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
      <form className="card auth-card" onSubmit={submit}>
        <BrandLogo />
        <h2>{mode === 'signup' ? 'Create account' : mode === 'reset' ? 'Reset password' : mode === 'confirm' ? 'Set new password' : 'Sign in'}</h2>
        <p className="hint" style={{ margin: 0 }}>Real-time service monitoring, Kubernetes discovery, logs, traces, and distributed RCA.</p>

        {mode === 'login' && (
          <button type="button" className="btn btn-accent" disabled={busy} onClick={loginAsDemo}>
            {busy ? 'Opening demo…' : 'Open Interactive Live Demo'}
          </button>
        )}

        <div className="filter-pills">
          <button type="button" className={`chip-btn ${mode === 'login' ? 'active' : ''}`} onClick={() => setMode('login')}>Sign in</button>
          <button type="button" className={`chip-btn ${mode === 'signup' ? 'active' : ''}`} onClick={() => setMode('signup')}>Sign up</button>
          <button type="button" className={`chip-btn ${mode === 'reset' ? 'active' : ''}`} onClick={() => setMode('reset')}>Reset password</button>
        </div>

        {mode === 'signup' && (
          <>
            <label>Name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name" required /></label>
            <label>Organization<input value={orgName} onChange={(e) => setOrgName(e.target.value)} required /></label>
          </>
        )}
        {(mode === 'login' || mode === 'signup' || mode === 'reset') && (
          <label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" required /></label>
        )}
        {(mode === 'login' || mode === 'signup' || mode === 'confirm') && (
          <label>{mode === 'confirm' ? 'New password' : 'Password'}<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" required /></label>
        )}
        {mode === 'confirm' && <label>Reset token<input value={token} onChange={(e) => setResetToken(e.target.value)} required /></label>}

        {err && <div className="err">{err}</div>}
        {msg && <div className="active-inj">{msg}</div>}

        <button className="btn btn-primary" disabled={busy} type="submit">
          {busy ? 'Please wait…' : mode === 'login' ? 'Sign in with email' : mode === 'signup' ? 'Create account' : mode === 'reset' ? 'Request reset token' : 'Update password'}
        </button>

        <div className="auth-links">
          <span className="hint">Demo includes live monitoring & simulations. Sign up free for custom API keys.</span>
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
  const [authMode, setAuthMode] = useState('login')
  const [pinnedTraceId, setPinnedTraceId] = useState('')
  const [paused, setPaused] = useState(false)
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const [liveTick, setLiveTick] = useState(0)
  const [guideOpen, setGuideOpen] = useState(false)
  const [tickPulse, setTickPulse] = useState(false)
  const [toasts, setToasts] = useState([])
  const toastSeq = useRef(1)

  const [metrics, setMetrics] = useState([])
  const [alerts, setAlerts] = useState([])
  const [incidents, setIncidents] = useState([])
  const [detail, setDetail] = useState(null)
  const [health, setHealth] = useState(null)
  const [now, setNow] = useState(Date.now())

  const [members, setMembers] = useState([])
  const [apiKeys, setApiKeys] = useState([])
  const [settings, setSettings] = useState(null)
  const [audit, setAudit] = useState([])
  const [adminMsg, setAdminMsg] = useState('')
  const [adminErr, setAdminErr] = useState('')
  const [newProject, setNewProject] = useState('')
  const [newService, setNewService] = useState('')
  const [newMemberEmail, setNewMemberEmail] = useState('')
  const [newMemberRole, setNewMemberRole] = useState('member')
  const [newKeyName, setNewKeyName] = useState('Ingestion key')
  const [createdKey, setCreatedKey] = useState('')

  const pushToast = useCallback((title, detailText = null, tone = 'info') => {
    const id = toastSeq.current++
    setToasts((prev) => [...prev.slice(-3), { id, title, detail: detailText, tone }])
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id))
    }, 3400)
  }, [])

  const selectedOrg = orgs.find((o) => o.id === orgId) || null
  const selectedProject = projects.find((p) => p.id === projectId) || null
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

  const refreshServices = useCallback(() => {
    if (!projectId) return
    getJSON(`/api/projects/${projectId}/services`).then((ss) => {
      setServices(ss)
      if (!serviceId && ss.length) setServiceId(ss[0].id)
    }).catch(() => {})
  }, [projectId, serviceId])

  useEffect(() => {
    if (!projectId) { setServices([]); return }
    refreshServices()
    getJSON(`/api/projects/${projectId}/settings`).then(setSettings).catch(() => setSettings(null))
  }, [projectId]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (projectId && isAdmin) {
      getJSON(`/api/projects/${projectId}/api-keys`).then(setApiKeys).catch(() => setApiKeys([]))
    } else {
      setApiKeys([])
    }
  }, [projectId, isAdmin])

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
        if (paused) return
        setMetrics((prev) => prev.some((m) => m.timestamp === evt.data.timestamp) ? prev : [...prev, evt.data].slice(-MAX_POINTS))
        setTickPulse(true)
        setTimeout(() => setTickPulse(false), 550)
        break
      case 'alert':
        setAlerts((prev) => [evt.data, ...prev.filter((a) => a.id !== evt.data.id)].slice(0, 50))
        setLiveTick((n) => n + 1)
        pushToast(`Alert: ${pretty(evt.data.cause_type)}`, `Severity ${evt.data.severity} · z=${evt.data.anomaly_score}`, evt.data.severity === 'high' ? 'error' : 'info')
        break
      case 'incident':
        upsertIncident(evt.data)
        setLiveTick((n) => n + 1)
        break
      case 'log':
      case 'trace':
      case 'health_signal':
        setLiveTick((n) => n + 1)
        break
      case 'metrics_batch':
        if (!paused) setMetrics(evt.data.slice(-MAX_POINTS))
        break
      case 'alerts_batch': setAlerts(evt.data); break
      case 'incidents_batch': setIncidents(evt.data); break
      default: break
    }
  }, [serviceId, paused, upsertIncident, pushToast])

  const { mode } = useLiveStream(onEvent, refresh, serviceId)

  useEffect(() => { if (serviceId) refresh().catch(() => {}) }, [refresh, serviceId])
  useEffect(() => { const check = () => getJSON('/health').then(setHealth).catch(() => setHealth(null)); check(); const t = setInterval(check, 10000); return () => clearInterval(t) }, [])
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t) }, [])
  useEffect(() => { if (detail || alerts.length === 0) return; const latest = alerts.find((a) => a.incident_id != null); if (latest) refreshDetail(latest.incident_id) }, [alerts, detail, refreshDetail])
  useEffect(() => { if (!detail || alerts.length === 0) return; if (alerts[0].incident_id === detail.incident.id) refreshDetail(detail.incident.id) }, [alerts]) // eslint-disable-line react-hooks/exhaustive-deps

  const logout = async (nextAuthMode = 'login') => {
    try { await postJSON('/api/auth/logout', {}) } catch { /* ignore */ }
    setAuthMode(nextAuthMode)
    setToken(''); setSession(null); setMetrics([]); setAlerts([]); setIncidents([]); setDetail(null)
  }

  const openTraceInExplorer = (traceId) => {
    setPinnedTraceId(traceId)
    setActiveTab('telemetry')
  }

  const openIncidentInOverview = async (targetServiceId, incId) => {
    if (targetServiceId && targetServiceId !== serviceId) {
      setServiceId(targetServiceId)
    }
    setActiveTab('overview')
    await refreshDetail(incId)
  }

  const latest = metrics[metrics.length - 1]
  const prev = metrics[metrics.length - 2]
  const openIncidents = incidents.filter((i) => i.status !== 'resolved')
  const highOpen = openIncidents.filter((i) => i.severity === 'high').length
  const lastAlert = alerts[0]
  const isStale = latest && now - new Date(latest.timestamp).getTime() > 15000

  const derivedStatus = !health ? { label: 'Backend offline', tone: 'down' }
    : highOpen > 0 ? { label: `${openIncidents.length} open (${highOpen} high)`, tone: 'danger' }
    : openIncidents.length > 0 ? { label: `${openIncidents.length} degraded`, tone: 'warn' }
    : isStale ? { label: 'Waiting for stream', tone: 'warn' }
    : { label: 'Operational', tone: 'ok' }

  const delta = (cur, old, digits = 0) => {
    if (cur == null || old == null) return '—'
    const d = cur - old
    return `${d > 0 ? '+' : ''}${fmtNum(d, digits)}`
  }

  const statCells = [
    { label: 'Throughput', value: `${fmtNum(latest?.requests_per_min, 0)} rpm`, sub: `Δ ${delta(latest?.requests_per_min, prev?.requests_per_min, 0)} · ${fmtNum(latest?.requests, 0)}/tick`, tone: latest?.requests_per_min > 120 ? 'warn' : 'neutral', spark: metrics.map((m) => Number(m.requests_per_min) || 0), sparkColor: '#3b82f6' },
    { label: 'Latency', value: `${fmtNum(latest?.latency_ms, 0)} ms`, sub: `Δ ${delta(latest?.latency_ms, prev?.latency_ms, 0)} ms`, tone: latest?.latency_ms > 500 ? 'danger' : latest?.latency_ms > 300 ? 'warn' : 'neutral', spark: metrics.map((m) => Number(m.latency_ms) || 0), sparkColor: '#f59e0b' },
    { label: 'Error rate', value: `${fmtNum(latest?.error_rate_pct, 2)}%`, sub: `Δ ${delta(latest?.error_rate_pct, prev?.error_rate_pct, 2)}%`, tone: latest?.error_rate_pct > 8 ? 'danger' : latest?.error_rate_pct > 3 ? 'warn' : 'neutral', spark: metrics.map((m) => Number(m.error_rate_pct) || 0), sparkColor: '#ef4444' },
    { label: 'CPU / Mem', value: `${fmtNum(latest?.cpu_pct, 0)}% / ${fmtNum(latest?.memory_pct, 0)}%`, sub: 'Container utilization', tone: (latest?.cpu_pct > 85 || latest?.memory_pct > 85) ? 'danger' : (latest?.cpu_pct > 75 || latest?.memory_pct > 75) ? 'warn' : 'good', spark: metrics.map((m) => Number(m.cpu_pct) || 0), sparkColor: '#22c55e' },
    { label: 'Open incidents', value: String(openIncidents.length), sub: `${alerts.length} alerts · ${lastAlert ? fmtAge(lastAlert.event_ts) : 'none'}`, tone: highOpen > 0 ? 'danger' : openIncidents.length > 0 ? 'warn' : 'good' },
    { label: 'Stream', value: paused ? 'paused' : mode, sub: latest ? `Updated ${fmtAge(latest.timestamp)}` : 'No points yet', tone: paused ? 'warn' : mode === 'live' ? 'good' : mode === 'polling' ? 'warn' : 'neutral' },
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

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') {
        setMobileNavOpen(false)
        setGuideOpen(false)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  if (!session) {
    return (
      <AuthScreen
        initialMode={authMode}
        onAuthed={(r) => {
          setAuthMode('login')
          setSession(r.user)
          setOrgs(r.orgs || [])
          if (r.orgs?.[0]) setOrgId(r.orgs[0].id)
        }}
      />
    )
  }

  const goTab = (tab) => {
    setActiveTab(tab)
    setMobileNavOpen(false)
  }

  return (
    <div className="shell">
      {mobileNavOpen && (
        <div
          className="sidebar-backdrop"
          onClick={() => setMobileNavOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Left Navigation Sidebar (Desktop sticky / Mobile slide-over drawer) */}
      <aside className={`sidebar ${mobileNavOpen ? 'open' : ''}`} aria-label="Primary navigation">
        <div className="sidebar-head">
          <BrandLogo />
          <button
            type="button"
            className="btn btn-ghost btn-small mobile-close-btn"
            onClick={() => setMobileNavOpen(false)}
            aria-label="Close navigation"
          >
            <Icon name="x" size={16} />
          </button>
        </div>

        <div className="workspace-card">
          <div className="workspace-card-head">
            <span className="workspace-eyebrow">Workspace</span>
            <span className={`workspace-state tone-${derivedStatus.tone}`}>
              <span className="workspace-state-dot" />
              {openIncidents.length > 0 ? `${openIncidents.length} open` : 'healthy'}
            </span>
          </div>

          <div className="workspace-tree">
            <label className="ws-row ws-row-root">
              <span className="ws-icon"><Icon name="building" size={13} /></span>
              <span className="ws-meta">
                <span className="ws-lbl">Org</span>
                <select value={orgId || ''} onChange={(e) => { setOrgId(Number(e.target.value)); setProjectId(null); setServiceId(null); setDetail(null) }}>
                  {orgs.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                </select>
              </span>
            </label>

            <label className="ws-row ws-row-child">
              <span className="ws-icon"><Icon name="folder" size={13} /></span>
              <span className="ws-meta">
                <span className="ws-lbl">Project</span>
                <select value={projectId || ''} onChange={(e) => { setProjectId(Number(e.target.value)); setServiceId(null); setDetail(null) }}>
                  {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </span>
            </label>

            <label className="ws-row ws-row-child ws-row-service">
              <span className={`ws-svc-dot tone-${derivedStatus.tone}`} aria-hidden="true" />
              <span className="ws-meta">
                <span className="ws-lbl">Service</span>
                <select className="mono" value={serviceId || ''} onChange={(e) => { setServiceId(Number(e.target.value)); setDetail(null); setMetrics([]); setAlerts([]); setIncidents([]) }}>
                  {services.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
              </span>
            </label>
          </div>
        </div>

        <nav className="sidebar-nav" aria-label="Workspace sections">
          <div className="nav-section">
            <div className="nav-group-label">Monitoring</div>
            <div className="nav-list">
              <button type="button" className={`nav-item ${activeTab === 'overview' ? 'active' : ''}`} onClick={() => goTab('overview')}>
                <span className="nav-item-left"><Icon name="activity" size={15} /><span>Overview & Incidents</span></span>
                {openIncidents.length > 0 && <span className="nav-count">{openIncidents.length}</span>}
              </button>
              <button type="button" className={`nav-item ${activeTab === 'topology' ? 'active' : ''}`} onClick={() => goTab('topology')}>
                <span className="nav-item-left"><Icon name="network" size={15} /><span>Service Map & RCA</span></span>
              </button>
              <button type="button" className={`nav-item ${activeTab === 'k8s' ? 'active' : ''}`} onClick={() => goTab('k8s')}>
                <span className="nav-item-left"><Icon name="boxes" size={15} /><span>Kubernetes & Scaling</span></span>
              </button>
              <button type="button" className={`nav-item ${activeTab === 'telemetry' ? 'active' : ''}`} onClick={() => goTab('telemetry')}>
                <span className="nav-item-left"><Icon name="trace" size={15} /><span>Logs & Traces</span></span>
              </button>
            </div>
          </div>

          <div className="nav-section nav-section-sep">
            <div className="nav-group-label">Operations</div>
            <div className="nav-list">
              <button type="button" className={`nav-item ${activeTab === 'chaos' ? 'active' : ''}`} onClick={() => goTab('chaos')}>
                <span className="nav-item-left"><Icon name="zap" size={15} /><span>Simulator & Eval</span></span>
              </button>
              <button type="button" className={`nav-item ${activeTab === 'admin' ? 'active' : ''}`} onClick={() => goTab('admin')}>
                <span className="nav-item-left"><Icon name="settings" size={15} /><span>Settings & Admin</span></span>
              </button>
            </div>
          </div>
        </nav>

        <div className="sidebar-foot">
          <div className="account-card">
            <div className={`account-avatar role-${role}`} aria-hidden="true">
              {(session.name || session.email || 'U').charAt(0).toUpperCase()}
            </div>
            <div className="account-info">
              <div className="account-email" title={session.email}>{session.email}</div>
              <span className={`role-badge role-${role}`}>{role}</span>
            </div>
            <button
              type="button"
              className="account-logout"
              onClick={() => logout('login')}
              title="Sign out"
              aria-label="Sign out"
            >
              <Icon name="logout" size={15} />
            </button>
          </div>
        </div>
      </aside>

      {/* Main Column */}
      <div className="main-col">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="btn btn-ghost btn-small mobile-menu-btn"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open navigation menu"
            >
              <Icon name="menu" size={16} />
            </button>
            <span className="crumb crumb-full">{TAB_TITLES[activeTab]}</span>
            <span className="crumb crumb-short">{TAB_SHORT_TITLES[activeTab]}</span>
            <span className="crumb-sep topbar-hide-md">/</span>
            <span className="crumb-muted mono topbar-hide-md">{selectedOrg?.name || 'Org'} / {selectedProject?.name || 'Project'} / {selectedService?.name || 'service'}</span>
          </div>
          <div className="topbar-right">
            {role === 'viewer' && <span className="pill topbar-hide-sm">Read-only demo</span>}
            {session.email === 'demo@sentinel.local' && <span className="pill pill-cyan topbar-hide-sm">Interactive demo</span>}
            <span className={`status-chip tone-${derivedStatus.tone}`}>
              <span className="status-dot" />
              <span className="status-chip-label">{derivedStatus.label}</span>
            </span>
            <span className={`status-chip ${mode === 'live' ? 'tone-ok' : mode === 'polling' ? 'tone-warn' : 'tone-down'}`}>
              <span className="status-dot" />
              <span className="status-chip-label">{mode === 'live' ? 'WS live' : mode === 'polling' ? 'Polling' : 'Syncing'}</span>
            </span>
            <span className="mono subtle topbar-hide-sm">
              {new Date(now).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false })} IST
            </span>
            <button type="button" className="btn btn-ghost btn-small guide-btn" onClick={() => setGuideOpen(true)} aria-label="Open guide">
              <Icon name="help" size={14} />
              <span className="guide-btn-label">Guide</span>
            </button>
          </div>
        </header>

        {/* Scrollable Quick Navigation Strip (Mobile / Tablet only) */}
        <nav className="mobile-tab-bar" aria-label="Quick navigation">
          {MOBILE_TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              className={`mobile-tab-pill ${activeTab === t.id ? 'active' : ''}`}
              onClick={() => goTab(t.id)}
            >
              <Icon name={t.icon} size={13} />
              <span>{t.label}</span>
              {t.id === 'overview' && openIncidents.length > 0 && (
                <span className="nav-count">{openIncidents.length}</span>
              )}
            </button>
          ))}
        </nav>

        <main className="workspace">
          {/* OVERVIEW & INCIDENTS */}
          {activeTab === 'overview' && (
            <div className="tab-panel">
              <section className="stat-strip">
                {statCells.map((c) => (
                  <div key={c.label} className={`stat-cell ${tickPulse ? 'tick-flash' : ''}`}>
                    <div className="stat-head">
                      <div className="stat-lbl">{c.label}</div>
                      {c.spark && <Sparkline values={c.spark} color={c.sparkColor} />}
                    </div>
                    <div className={`stat-val tone-${c.tone}`}>{c.value}</div>
                    <div className="stat-sub">{c.sub}</div>
                  </div>
                ))}
              </section>

              {latest && (latest.pod_name || latest.namespace || latest.cluster || latest.trace_id) && (
                <section className="meta-bar">
                  <div className="meta-items">
                    {latest.cluster && <span className="meta-kv"><span className="meta-k">Cluster</span><span className="meta-v">{latest.cluster}</span></span>}
                    {latest.namespace && <span className="meta-kv"><span className="meta-k">Namespace</span><span className="meta-v">{latest.namespace}</span></span>}
                    {latest.pod_name && <span className="meta-kv"><span className="meta-k">Pod</span><span className="meta-v">{latest.pod_name}</span></span>}
                    {latest.node_name && <span className="meta-kv"><span className="meta-k">Node</span><span className="meta-v">{latest.node_name}</span></span>}
                  </div>
                  {latest.trace_id && (
                    <button type="button" className="trace-link" onClick={() => openTraceInExplorer(latest.trace_id)}>
                      <Icon name="trace" size={12} />Latest trace: {latest.trace_id}
                    </button>
                  )}
                </section>
              )}

              <MetricCharts metrics={metrics} alerts={alerts} paused={paused} onTogglePause={() => setPaused((p) => !p)} />

              <section className="bottom">
                <AlertFeed alerts={alerts} incidents={incidents} selectedIncidentId={detail?.incident?.id} onSelect={(id) => refreshDetail(id)} />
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

          {/* PHASE 5: SERVICE MAP & DISTRIBUTED RCA */}
          {activeTab === 'topology' && (
            <ServiceMapPanel
              projectId={projectId}
              serviceId={serviceId}
              canControl={canControl}
              isAdmin={isAdmin}
              liveTick={liveTick}
              onSelectIncident={openIncidentInOverview}
              onRefreshServices={refreshServices}
              onToast={pushToast}
            />
          )}

          {/* PHASE 3: KUBERNETES & SCALING */}
          {activeTab === 'k8s' && (
            <K8sPanel
              projectId={projectId}
              serviceId={serviceId}
              serviceName={selectedService?.name}
              canControl={canControl}
              liveTick={liveTick}
              onToast={pushToast}
            />
          )}

          {/* PHASE 4: LOGS & TRACES */}
          {activeTab === 'telemetry' && (
            <LogsTracesPanel
              serviceId={serviceId}
              serviceName={selectedService?.name}
              canControl={canControl}
              liveTick={liveTick}
              pinnedTraceId={pinnedTraceId}
              onClearPinnedTrace={() => setPinnedTraceId('')}
              onToast={pushToast}
            />
          )}

          {/* SIMULATOR & EVAL */}
          {activeTab === 'chaos' && (
            <div className="tab-panel">
              <div className="section-head">
                <div>
                  <div className="section-title">Anomaly Simulator & Evaluation</div>
                  <div className="hint">Inject failure scenarios or run the deterministic 540s detection benchmark.</div>
                </div>
              </div>
              <section className="equal-grid">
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

          {/* SETTINGS & ADMIN */}
          {activeTab === 'admin' && (
            <div className="tab-panel">
              {adminErr && <div className="err">{adminErr}</div>}
              {adminMsg && <div className="active-inj">{adminMsg}</div>}

              <section className="card">
                <div className="card-head">
                  <span className="card-title"><Icon name="settings" size={15} />Project Thresholds & API Keys</span>
                  <span className="hint">{isAdmin ? 'Admin access' : 'Read-only'}</span>
                </div>
                <div className="admin-grid">
                  <div>
                    <div className="section-label" style={{ marginTop: 0 }}>Detection settings</div>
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
                      <button type="button" className="btn btn-primary btn-small" onClick={() => doAdmin(async () => { const s = await putJSON(`/api/projects/${projectId}/settings`, settings); setSettings(s) }, 'Settings saved')}>
                        Save settings
                      </button>
                    )}
                  </div>

                  <div>
                    <div className="section-label" style={{ marginTop: 0 }}>API keys (per service)</div>
                    <div className="hint" style={{ marginBottom: 12 }}>
                      Send header <span className="mono">X-API-Key</span> on <span className="mono">/api/metrics</span>, <span className="mono">/api/logs</span>, <span className="mono">/api/traces</span>, and <span className="mono">/api/k8s/health-signals</span>.
                    </div>
                    {!isAdmin && (
                      <div className="action-box" style={{ marginBottom: 14, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                        <div>
                          <div style={{ fontWeight: 600 }}>Want to monitor your own app and generate API keys?</div>
                          <div className="hint">Create a free workspace account to get your own isolated org, services, and ingestion keys.</div>
                        </div>
                        <button type="button" className="btn btn-accent btn-small" onClick={() => logout('signup')}>
                          Create Free Account →
                        </button>
                      </div>
                    )}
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
                          Create key ({selectedService?.name})
                        </button>
                      </div>
                    )}
                    {createdKey && (
                      <div className="action-box" style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <span style={{ wordBreak: 'break-all' }}>New key: <span className="mono">{createdKey}</span></span>
                        <button type="button" className="btn btn-ghost btn-small" onClick={() => { navigator.clipboard.writeText(createdKey); pushToast('API key copied', null, 'success') }}>
                          <Icon name="copy" size={13} />Copy
                        </button>
                      </div>
                    )}
                    {isAdmin && (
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
                                  {!k.revoked_at && (
                                    <button type="button" className="btn btn-ghost btn-small" onClick={() => doAdmin(async () => { await postJSON(`/api/projects/${projectId}/api-keys/${k.id}/revoke`, {}); setApiKeys(await getJSON(`/api/projects/${projectId}/api-keys`)) }, 'Key revoked')}>
                                      Revoke
                                    </button>
                                  )}
                                </td>
                              </tr>
                            ))}
                            {apiKeys.length === 0 && <tr><td colSpan="6" className="hint">No API keys created.</td></tr>}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                </div>
              </section>

              {isAdmin && (
                <section className="card">
                  <div className="card-head">
                    <span className="card-title"><Icon name="server" size={15} />Organization · Projects, Services, Members & Audit Log</span>
                    <span className="pill">RBAC: admin</span>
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
                      <div className="section-label" style={{ marginTop: 0 }}>Audit log</div>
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
        </main>
      </div>

      <GuideDrawer
        open={guideOpen}
        onClose={() => setGuideOpen(false)}
        activeTab={activeTab}
        serviceId={serviceId}
        serviceName={selectedService?.name}
        latest={latest}
        openIncidents={openIncidents}
        detail={detail}
        canControl={canControl}
        onNavigate={(tab) => { setActiveTab(tab); setGuideOpen(false) }}
        onToast={pushToast}
        onActivity={() => { refresh(); refreshServices() }}
      />

      <ToastStack toasts={toasts} onDismiss={(id) => setToasts((prev) => prev.filter((t) => t.id !== id))} />
    </div>
  )
}
