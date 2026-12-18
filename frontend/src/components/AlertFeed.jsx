import { useState } from 'react'
import { fmtAge, fmtTime, pretty } from '../format'
import { Icon } from './Icons'

export default function AlertFeed({ alerts, incidents = [], selectedIncidentId, onSelect }) {
  const [mode, setMode] = useState('alerts')
  const [sevFilter, setSevFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')
  const [q, setQ] = useState('')

  const qLower = q.trim().toLowerCase()

  const filteredAlerts = alerts.filter((a) => {
    if (sevFilter !== 'all' && a.severity !== sevFilter) return false
    if (qLower && !`${a.cause_type} ${a.service_name} ${a.pod_name || ''}`.toLowerCase().includes(qLower)) return false
    return true
  })

  const filteredIncidents = incidents.filter((inc) => {
    if (statusFilter !== 'all' && inc.status !== statusFilter) return false
    if (qLower && !`${inc.title} ${inc.cause_type} ${inc.service_name}`.toLowerCase().includes(qLower)) return false
    return true
  })

  return (
    <div className="card feed">
      <div className="card-head">
        <div className="filter-pills">
          <button type="button" className={`chip-btn ${mode === 'alerts' ? 'active' : ''}`} onClick={() => setMode('alerts')} style={{ padding: '5px 10px' }}>
            Alerts ({filteredAlerts.length})
          </button>
          <button type="button" className={`chip-btn ${mode === 'incidents' ? 'active' : ''}`} onClick={() => setMode('incidents')} style={{ padding: '5px 10px' }}>
            Incidents ({filteredIncidents.length})
          </button>
        </div>

        <div className="filter-pills">
          {mode === 'alerts'
            ? ['all', 'high', 'medium', 'low'].map((s) => (
                <button key={s} type="button" className={`chip-btn ${sevFilter === s ? 'active' : ''}`} onClick={() => setSevFilter(s)}>
                  {s}
                </button>
              ))
            : ['all', 'open', 'ack', 'resolved'].map((st) => (
                <button key={st} type="button" className={`chip-btn ${statusFilter === st ? 'active' : ''}`} onClick={() => setStatusFilter(st)}>
                  {st}
                </button>
              ))}
        </div>
      </div>

      <div className="search-input-wrap" style={{ marginBottom: 12 }}>
        <Icon name="search" size={14} />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Filter ${mode} by cause or pod...`} />
      </div>

      <div className="scroll">
        {mode === 'alerts' && filteredAlerts.length === 0 && (
          <div className="empty empty-state">
            <div className="empty-title">{alerts.length === 0 ? 'No alerts' : 'No matching alerts'}</div>
            <div>{alerts.length === 0 ? 'Baseline is healthy. Inject a scenario or wait for an anomaly.' : 'Try clearing your filter.'}</div>
          </div>
        )}

        {mode === 'alerts' &&
          filteredAlerts.map((a) => (
            <button
              key={a.id}
              type="button"
              className={`alert-row ${a.incident_id === selectedIncidentId ? 'selected' : ''}`}
              onClick={() => a.incident_id && onSelect(a.incident_id)}
              title="Open incident"
            >
              <span className={`sev sev-${a.severity}`}>{a.severity}</span>
              <span className="alert-main">
                <span className="alert-title-row">
                  <span className="alert-title">{pretty(a.cause_type)}</span>
                  <span className="alert-age">{fmtAge(a.event_ts)}</span>
                </span>
                <span className="alert-sub">
                  <span>{a.service_name}</span>
                  <span>· {fmtTime(a.event_ts)} IST</span>
                  <span className="mono">· z={a.anomaly_score}</span>
                  {a.pod_name && <span className="pill" style={{ padding: '1px 6px', fontSize: 10 }}>{a.pod_name}</span>}
                </span>
              </span>
            </button>
          ))}

        {mode === 'incidents' && filteredIncidents.length === 0 && (
          <div className="empty empty-state">
            <div className="empty-title">No matching incidents</div>
            <div>Grouped incidents appear here when anomalies trigger.</div>
          </div>
        )}

        {mode === 'incidents' &&
          filteredIncidents.map((inc) => (
            <button
              key={inc.id}
              type="button"
              className={`alert-row ${inc.id === selectedIncidentId ? 'selected' : ''}`}
              onClick={() => onSelect(inc.id)}
              title="Inspect incident"
            >
              <span className={`status status-${inc.status}`}>{inc.status}</span>
              <span className="alert-main">
                <span className="alert-title-row">
                  <span className="alert-title">#{inc.id} {pretty(inc.cause_type)}</span>
                  <span className="alert-age">{fmtAge(inc.last_seen_at)}</span>
                </span>
                <span className="alert-sub">
                  <span className={`sev sev-${inc.severity}`} style={{ padding: '1px 6px' }}>{inc.severity}</span>
                  <span>{inc.alert_count} alert{inc.alert_count === 1 ? '' : 's'}</span>
                  <span>· {fmtTime(inc.started_at)} IST</span>
                </span>
              </span>
            </button>
          ))}
      </div>
    </div>
  )
}
