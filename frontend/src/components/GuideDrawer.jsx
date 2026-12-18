import { useState } from 'react'
import { postJSON } from '../api'
import { fmtNum } from '../format'
import { Icon } from './Icons'

const TAB_GUIDE = {
  overview: {
    title: 'Overview & Incidents',
    summary: 'Watch live 3-second metrics, synchronized hover charts, alert markers, and root-cause evidence for each incident.',
    tips: [
      'Hover over any chart to sync crosshairs across all 6 charts.',
      'Switch between Alerts and Incidents on the bottom left.',
      'Inside any incident, open Diagnosis & Playbook, Logs & Traces, or K8s & Blast Radius.',
    ],
  },
  topology: {
    title: 'Service Map & Distributed RCA',
    summary: 'Inspect upstream/downstream service dependencies, transitive blast radius, and multi-service failure chains.',
    tips: [
      'Hover or click any service node to trace connected edges.',
      'Click "Simulate Multi-Service Cascade" to watch a failure ripple across api-gateway → auth-api → user-db.',
    ],
  },
  k8s: {
    title: 'Kubernetes & Scaling',
    summary: 'Track discovered clusters, namespaces, pods, OOM/throttling signals, Prometheus metrics, and HPA scaling commands.',
    tips: [
      'Click "Generate K8s Sample" or emit a health signal to see pod status change.',
      'Copy ready-to-run kubectl commands and HPA v2 YAML directly from Scaling Recommendations.',
    ],
  },
  telemetry: {
    title: 'Logs & Traces',
    summary: 'Search structured logs, inspect normalized error clusters, and open span-by-span trace waterfalls.',
    tips: [
      'Click any blue trace_id badge to jump straight to its waterfall timeline.',
      'The slowest child span is automatically highlighted as the latency bottleneck.',
    ],
  },
  chaos: {
    title: 'Simulator & Evaluation',
    summary: 'Inject realistic failure scenarios or run the deterministic 540-second evaluation benchmark.',
    tips: [
      'Space failure injections ~60s apart so each gets a distinct incident.',
      'Run evaluation runs safely on an isolated eval-sim service without touching live auth-api charts.',
    ],
  },
  admin: {
    title: 'Settings & Admin',
    summary: 'Tune z-score detection thresholds, manage per-service API keys, members/RBAC, and inspect the audit log.',
    tips: [
      'Demo users can click "Create Free Account" to spin up an isolated workspace and generate X-API-Key tokens.',
    ],
  },
}

const FAQS = [
  {
    q: 'How does detection avoid false alerts?',
    a: 'Alerts require either a strong single spike (|z| > 5.0), two metrics corroborating (|z| > 3.2), or an Isolation Forest anomaly backed by ≥2 metrics (|z| > 2.2). Flagged ticks are excluded from the rolling baseline.',
  },
  {
    q: 'How do I monitor my own app?',
    a: 'Create a free account (Sign up), open Settings & Admin, generate an X-API-Key for your service, and POST JSON ticks to /api/metrics, /api/logs, /api/traces, and /api/k8s/health-signals.',
  },
  {
    q: 'How does RCA work?',
    a: 'SentinelLite uses explainable rule-based pattern matching over signed z-scores, paired with log/trace/K8s correlation and multi-hop service dependency traversal.',
  },
]

export default function GuideDrawer({
  open,
  onClose,
  activeTab,
  serviceId,
  serviceName,
  latest,
  openIncidents,
  detail,
  canControl,
  onNavigate,
  onToast,
  onActivity,
}) {
  const [busy, setBusy] = useState('')
  const [openFaq, setOpenFaq] = useState(0)

  if (!open) return null

  const guide = TAB_GUIDE[activeTab] || TAB_GUIDE.overview
  const topInc = detail?.incident || openIncidents?.[0]

  const runQuickDemo = async (action) => {
    if (!serviceId) return
    setBusy(action)
    try {
      if (action === 'latency') {
        await postJSON('/api/simulate/inject', { service_id: serviceId, type: 'latency_spike' })
        onToast?.('Latency spike injected', 'Watch Overview charts & Alerts update in ~3s', 'success')
        onNavigate('overview')
      } else if (action === 'cascade') {
        const r = await postJSON('/api/simulate/cascade', { service_id: serviceId })
        onToast?.('Multi-service cascade triggered', r.chain.join(' → '), 'success')
        onNavigate('topology')
      } else if (action === 'burst') {
        await postJSON('/api/simulate/telemetry-burst', { service_id: serviceId, type: 'error_burst' })
        onToast?.('Error trace & log sample emitted', 'Inspect it in Logs & Traces', 'success')
        onNavigate('telemetry')
      }
      onActivity?.()
    } catch (e) {
      onToast?.('Action failed', e.message, 'error')
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside className="drawer" onClick={(e) => e.stopPropagation()} aria-label="Operations Guide">
        <div className="drawer-head">
          <div>
            <div style={{ fontWeight: 700, fontSize: 15 }}>Operations Guide</div>
            <div className="hint">Live status context & interactive walkthrough</div>
          </div>
          <button type="button" className="btn btn-ghost btn-small" onClick={onClose}>Close</button>
        </div>

        <div className="drawer-body">
          <div className="reason-row">
            <div className="section-label" style={{ marginTop: 0 }}>Live Service Snapshot ({serviceName || 'service'})</div>
            {latest ? (
              <div className="hint" style={{ color: 'var(--text-soft)' }}>
                Current latency is <span className="mono">{fmtNum(latest.latency_ms, 0)} ms</span>, error rate is{' '}
                <span className="mono">{fmtNum(latest.error_rate_pct, 2)}%</span>, throughput is{' '}
                <span className="mono">{fmtNum(latest.requests_per_min, 0)} rpm</span>, CPU{' '}
                <span className="mono">{fmtNum(latest.cpu_pct, 1)}%</span>.{' '}
                {openIncidents.length > 0
                  ? `${openIncidents.length} open incident(s) — latest is #${topInc?.id} (${(topInc?.cause_type || '').replaceAll('_', ' ')}).`
                  : 'All signals are currently within baseline.'}
              </div>
            ) : (
              <div className="hint">Waiting for initial telemetry tick…</div>
            )}
          </div>

          <div className="reason-row">
            <div className="section-label" style={{ marginTop: 0 }}>Current View: {guide.title}</div>
            <div className="detail-text" style={{ fontSize: 12.5 }}>{guide.summary}</div>
            <ul className="playbook-list" style={{ marginTop: 4, fontSize: 12 }}>
              {guide.tips.map((t, i) => <li key={i}>{t}</li>)}
            </ul>
          </div>

          {canControl && (
            <div>
              <div className="section-label" style={{ marginTop: 0 }}>1-Click Guided Scenarios</div>
              <div style={{ display: 'grid', gap: 8 }}>
                <button type="button" className="btn btn-inject" disabled={!!busy || !serviceId} onClick={() => runQuickDemo('latency')}>
                  <span>1. Inject 30s Latency Spike</span>
                  <span className="btn-hint">{busy === 'latency' ? 'running…' : 'Overview →'}</span>
                </button>
                <button type="button" className="btn btn-inject" disabled={!!busy || !serviceId} onClick={() => runQuickDemo('cascade')}>
                  <span>2. Simulate 3-Service Cascade</span>
                  <span className="btn-hint">{busy === 'cascade' ? 'running…' : 'Service Map →'}</span>
                </button>
                <button type="button" className="btn btn-inject" disabled={!!busy || !serviceId} onClick={() => runQuickDemo('burst')}>
                  <span>3. Emit Error Log & Trace Span</span>
                  <span className="btn-hint">{busy === 'burst' ? 'running…' : 'Logs & Traces →'}</span>
                </button>
              </div>
            </div>
          )}

          <div>
            <div className="section-label" style={{ marginTop: 0 }}>Quick Reference</div>
            <div style={{ display: 'grid', gap: 6 }}>
              {FAQS.map((item, idx) => (
                <div key={idx} className="reason-row" style={{ cursor: 'pointer' }} onClick={() => setOpenFaq(openFaq === idx ? -1 : idx)}>
                  <div style={{ fontWeight: 600, fontSize: 12.5, display: 'flex', justifyContent: 'space-between' }}>
                    <span>{item.q}</span>
                    <span className="subtle">{openFaq === idx ? '−' : '+'}</span>
                  </div>
                  {openFaq === idx && <div className="hint" style={{ marginTop: 4 }}>{item.a}</div>}
                </div>
              ))}
            </div>
          </div>
        </div>
      </aside>
    </div>
  )
}
