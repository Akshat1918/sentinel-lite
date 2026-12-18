// API timestamps are UTC ISO strings. Display them in IST (Asia/Kolkata).
const TZ = 'Asia/Kolkata'

export const fmtTime = (value) =>
  new Date(value).toLocaleTimeString('en-IN', {
    timeZone: TZ,
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })

export const fmtClock = (value) =>
  new Date(value).toLocaleTimeString('en-IN', {
    timeZone: TZ,
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
  })

export const fmtFull = (value) =>
  new Date(value).toLocaleString('en-IN', {
    timeZone: TZ,
    hour12: false,
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })

export const fmtTick = (ms) =>
  new Date(ms).toLocaleTimeString('en-IN', {
    timeZone: TZ,
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })

export const fmtNum = (v, digits = 1) => {
  if (v == null || Number.isNaN(Number(v))) return '—'
  const n = Number(v)
  return n.toLocaleString('en-IN', { maximumFractionDigits: digits, minimumFractionDigits: digits })
}

export const fmtAge = (iso) => {
  if (!iso) return '—'
  const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000))
  if (s < 60) return `${s}s ago`
  const m = Math.floor(s / 60)
  const r = s % 60
  if (m < 60) return `${m}m ${r}s ago`
  return `${Math.floor(m / 60)}h ${m % 60}m ago`
}

export const pretty = (s) => (s || '').replaceAll('_', ' ')
