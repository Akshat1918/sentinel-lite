import { useState } from 'react'
import { fmtAge, fmtTime, pretty } from '../format'
import { Icon } from './Icons'

export default function AlertFeed({ alerts, selectedIncidentId, onSelect }) {
  const [sevFilter, setSevFilter] = useState('all')
  const filtered = sevFilter === 'all' ? alerts : alerts.filter((a) => a.severity === sevFilter)

  return (
    <div className="card feed">
      <div className="card-head">
        <span className="card-title-group">
          <Icon name="alert" size={16} />
          Alerts Feed
          <span className="count">{filtered.length}</span>
        </span>
        <div className="filter-pills">
          {['all', 'high', 'medium', 'low'].map((s) => (
            <button
              key={s}
              type="button"
              className={`chip-btn ${sevFilter === s ? 'active' : ''}`}
              onClick={() => setSevFilter(s)}
            >
              {s}
            </button>
          ))}
        </div>
      </div>
      <div className="scroll">
        {filtered.length === 0 && (
          <div className="empty empty-state">
            <div className="empty-title">{alerts.length === 0 ? 'All clear — zero alerts' : 'No matching alerts'}</div>
            <div>{alerts.length === 0 ? 'System baseline is healthy. Inject a scenario or wait for a real anomaly.' : `No ${sevFilter} severity alerts in this window.`}</div>
          </div>
        )}
        {filtered.map((a) => (
          <button
            key={a.id}
            type="button"
            className={`alert-row ${a.incident_id === selectedIncidentId ? 'selected' : ''}`}
            onClick={() => a.incident_id && onSelect(a.incident_id)}
            title="Inspect incident details"
          >
            <span className={`sev sev-${a.severity}`}>{a.severity}</span>
            <span className="alert-main">
              <span className="alert-title-row">
                <span className="alert-title">{pretty(a.cause_type)}</span>
                <span className="alert-age">{fmtAge(a.event_ts)}</span>
              </span>
              <span className="alert-sub">
                <span>{a.service_name}</span>
                <span>·</span>
                <span>{fmtTime(a.event_ts)} IST</span>
                <span>·</span>
                <span className="mono">z={a.anomaly_score}</span>
                {a.pod_name && <span className="pill pill-muted" style={{ padding: '1px 7px', fontSize: 10 }}>{a.pod_name}</span>}
              </span>
            </span>
          </button>
        ))}
      </div>
    </div>
  )
}
