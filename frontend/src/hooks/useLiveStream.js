import { useEffect, useRef, useState } from 'react'
import { getJSON, wsUrl } from '../api'

const MAX_POINTS = 120

/**
 * Live stream hook.
 *  - Primary: WebSocket /ws/live (token + service scoped)
 *  - Reconnects with exponential backoff (1s, 2s, 4s, 8s)
 *  - After 3 failed attempts: falls back to polling every 3s
 */
export function useLiveStream(onEvent, refresh, serviceId) {
  const [mode, setMode] = useState('connecting')
  const cb = useRef(onEvent)
  cb.current = onEvent
  const refreshRef = useRef(refresh)
  refreshRef.current = refresh

  useEffect(() => {
    if (!serviceId) {
      setMode('idle')
      return
    }
    let ws = null
    let closed = false
    let attempts = 0
    let reconnectTimer = null
    let pollTimer = null

    const poll = async () => {
      try {
        const [ms, al, inc] = await Promise.all([
          getJSON(`/api/metrics/latest?service_id=${serviceId}&limit=${MAX_POINTS}`),
          getJSON(`/api/alerts?limit=50&service_id=${serviceId}`),
          getJSON(`/api/incidents?limit=50&service_id=${serviceId}`),
        ])
        cb.current({ type: 'metrics_batch', data: ms })
        cb.current({ type: 'alerts_batch', data: al })
        cb.current({ type: 'incidents_batch', data: inc })
      } catch {
        /* backend may be down; polling will retry */
      }
    }

    const startPolling = () => {
      if (pollTimer) return
      setMode('polling')
      poll()
      pollTimer = setInterval(poll, 3000)
    }

    const connect = () => {
      if (closed) return
      try {
        ws = new WebSocket(wsUrl(`/ws/live?service_id=${serviceId}`))
      } catch {
        startPolling()
        return
      }
      ws.onopen = () => {
        attempts = 0
        setMode('live')
        refreshRef.current?.().catch(() => {})
      }
      ws.onmessage = (e) => {
        try {
          const msg = JSON.parse(e.data)
          if (msg.type === 'heartbeat') return
          cb.current(msg)
        } catch {
          /* ignore malformed frames */
        }
      }
      ws.onclose = () => {
        if (closed) return
        attempts += 1
        if (attempts > 3) {
          startPolling()
          return
        }
        setMode('connecting')
        reconnectTimer = setTimeout(connect, Math.min(1000 * 2 ** (attempts - 1), 8000))
      }
      ws.onerror = () => {
        try {
          ws.close()
        } catch {
          /* ignore */
        }
      }
    }

    connect()
    return () => {
      closed = true
      clearTimeout(reconnectTimer)
      clearInterval(pollTimer)
      try {
        if (ws) ws.close()
      } catch {
        /* ignore */
      }
    }
  }, [serviceId])

  return { mode }
}
