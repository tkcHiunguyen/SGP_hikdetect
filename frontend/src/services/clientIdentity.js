const CLIENT_UID_STORAGE_KEY = 'hik-client-uid'
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

let cachedClientUid = null

function generateUuid() {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return globalThis.crypto.randomUUID().toLowerCase()
  }
  const bytes = new Uint8Array(16)
  if (typeof globalThis.crypto?.getRandomValues === 'function') {
    globalThis.crypto.getRandomValues(bytes)
  } else {
    for (let i = 0; i < bytes.length; i += 1) bytes[i] = Math.floor(Math.random() * 256)
  }
  bytes[6] = (bytes[6] & 0x0f) | 0x40
  bytes[8] = (bytes[8] & 0x3f) | 0x80
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}

// Persist a single UUID per browser profile or desktop webview instance.
export function getOrCreateClientUid() {
  if (cachedClientUid) return cachedClientUid
  try {
    const stored = globalThis.localStorage?.getItem(CLIENT_UID_STORAGE_KEY)
    if (typeof stored === 'string' && UUID_PATTERN.test(stored)) {
      cachedClientUid = stored.toLowerCase()
      return cachedClientUid
    }
  } catch {
    // Storage access can fail in private contexts; fall back to an in-memory UUID.
  }
  const created = generateUuid()
  cachedClientUid = created
  try {
    globalThis.localStorage?.setItem(CLIENT_UID_STORAGE_KEY, created)
  } catch {
    // Ignore storage quota or security errors.
  }
  return created
}

export function resetCachedClientUid() {
  cachedClientUid = null
}

function detectClientType() {
  if (typeof globalThis.window === 'undefined') return 'web'
  return 'pywebview' in globalThis.window || Boolean(globalThis.window.chrome?.webview) ? 'desktop' : 'web'
}

function detectOsName(userAgent) {
  const platform = globalThis.navigator?.userAgentData?.platform
  if (typeof platform === 'string' && platform.trim()) return platform.trim().slice(0, 64)
  const ua = userAgent.toLowerCase()
  if (ua.includes('windows')) return 'Windows'
  if (ua.includes('android')) return 'Android'
  if (ua.includes('iphone') || ua.includes('ipad')) return 'iOS'
  if (ua.includes('mac os x') || ua.includes('macintosh')) return 'macOS'
  if (ua.includes('linux')) return 'Linux'
  return null
}

function detectBrowserName(userAgent, clientType) {
  if (clientType === 'desktop') return 'WebView2'
  if (userAgent.includes('Edg/')) return 'Edge'
  if (userAgent.includes('Firefox/')) return 'Firefox'
  if (userAgent.includes('Chrome/') && !userAgent.includes('Chromium/')) return 'Chrome'
  if (userAgent.includes('Safari/') && !userAgent.includes('Chrome/')) return 'Safari'
  return null
}

function detectScreenResolution() {
  const width = Math.round(Number(globalThis.screen?.width))
  const height = Math.round(Number(globalThis.screen?.height))
  if (!Number.isFinite(width) || !Number.isFinite(height) || width < 10 || height < 10) return null
  return `${width}x${height}`
}

function detectDevicePixelRatio() {
  const ratio = Number(globalThis.window?.devicePixelRatio ?? globalThis.devicePixelRatio)
  if (!Number.isFinite(ratio) || ratio <= 0 || ratio > 16) return null
  return Math.round(ratio * 100) / 100
}

function detectTimezone() {
  try {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone
    return typeof zone === 'string' && zone.trim() ? zone.trim().slice(0, 64) : null
  } catch {
    return null
  }
}

// Collect standard browser/webview metadata for Socket.IO handshake client tracking.
export function collectClientMetadata() {
  const userAgent = typeof globalThis.navigator?.userAgent === 'string' ? globalThis.navigator.userAgent : ''
  const clientType = detectClientType()
  return {
    client_uid: getOrCreateClientUid(),
    client_type: clientType,
    os_name: detectOsName(userAgent),
    browser_name: detectBrowserName(userAgent, clientType),
    screen_resolution: detectScreenResolution(),
    device_pixel_ratio: detectDevicePixelRatio(),
    timezone: detectTimezone(),
  }
}
