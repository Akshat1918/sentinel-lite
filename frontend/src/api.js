const TOKEN_KEY = 'sentinel_token'

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || ''
}
export function setToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

async function handle(res) {
  if (!res.ok) {
    let msg = `Request failed (${res.status})`
    try {
      const data = await res.json()
      if (data && data.detail) {
        msg = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
      }
    } catch {
      /* ignore parse errors */
    }
    const err = new Error(msg)
    err.status = res.status
    throw err
  }
  if (res.status === 204) return null
  return res.json()
}

function authHeaders(extra = {}) {
  const t = getToken()
  return {
    ...(t ? { Authorization: `Bearer ${t}` } : {}),
    ...extra,
  }
}

export const getJSON = (url) => fetch(url, { headers: authHeaders() }).then(handle)

export const postJSON = (url, body = {}) =>
  fetch(url, {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(body),
  }).then(handle)

export const putJSON = (url, body = {}) =>
  fetch(url, {
    method: 'PUT',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(body),
  }).then(handle)

export const patchJSON = (url, body = {}) =>
  fetch(url, {
    method: 'PATCH',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(body),
  }).then(handle)

export const delJSON = (url) =>
  fetch(url, { method: 'DELETE', headers: authHeaders() }).then(handle)

export function wsUrl(path) {
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  const t = getToken()
  const sep = path.includes('?') ? '&' : '?'
  return `${proto}://${window.location.host}${path}${sep}token=${encodeURIComponent(t)}`
}
