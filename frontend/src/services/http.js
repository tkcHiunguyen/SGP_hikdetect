import { getOrCreateClientUid } from './clientIdentity.js'

// Preserve the HTTP status and optional error body for camera action handlers.
async function requestJson(path, options) {
  const headers = { 'x-client-id': getOrCreateClientUid(), ...options?.headers }
  const response = await fetch(path, { cache: 'no-store', ...options, headers })
  if (!response.ok) {
    const error = new Error(`HTTP ${response.status}`)
    error.status = response.status
    error.body = await response.json().catch(() => null)
    throw error
  }
  return response.json()
}

export function getJson(path, signal) {
  return requestJson(path, { signal })
}

export function postJson(path, body, signal) {
  return requestJson(path, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
}

export function putJson(path, body, signal) {
  return requestJson(path, {
    method: 'PUT',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
}

export function deleteJson(path, signal) {
  return requestJson(path, { method: 'DELETE', signal })
}
