import { getJson, postJson } from '../http.js'

const REQUEST_TIMEOUT_SECONDS = 15
const SCAN_HTTP_ERRORS = {
  408: 'Scan timed out',
  502: 'Cannot reach backend',
  503: 'MVS SDK scan failed',
  504: 'Scan timed out',
}
const CONNECT_FIELDS = [
  'device_id', 'model', 'serial', 'ip', 'transport', 'device_user',
  'mac_address', 'subnet_mask', 'gateway', 'manufacturer', 'version', 'occupy_user',
]

// Shared device validation for HTTP scans and Socket.IO updates.
function isCamera(device) {
  return typeof device?.model === 'string' && typeof device.serial === 'string'
    && typeof device.transport === 'string' && (device.ip === null || typeof device.ip === 'string')
}

export function isDeviceId(id) {
  return typeof id === 'string' && id.trim() !== '' && id.length <= 128
}

export function isCameraList(results) {
  return Array.isArray(results) && results.every(device =>
    isCamera(device) && (device.device_id == null || isDeviceId(device.device_id)))
}

// Refresh device list. Translate scan failures into messages for the camera store.
export async function scanDevices() {
  const signal = AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000)
  try {
    const results = await getJson('/api/camera/scan-devices', signal)
    if (!isCameraList(results)) throw new SyntaxError('Invalid camera data')
    return results
  } catch (error) {
    let message = 'Camera scan failed'
    if (signal.aborted || error.name === 'TimeoutError') message = `Scan timed out (${REQUEST_TIMEOUT_SECONDS} s)`
    else if (error.name === 'AbortError') message = 'Scan cancelled'
    else if (error.status) message = SCAN_HTTP_ERRORS[error.status] ?? `Scan failed (HTTP ${error.status})`
    else if (error instanceof SyntaxError) message = 'Invalid camera data'
    else if (error instanceof TypeError) message = 'Cannot reach backend'
    throw new Error(message, { cause: error })
  }
}

// Connect device. Send only camera fields from the selected card.
export async function connectDevice(device) {
  if (!isCamera(device) || !isDeviceId(device.device_id)
    || !CONNECT_FIELDS.every(field => device[field] === null || typeof device[field] === 'string')) {
    throw new SyntaxError('Invalid camera data')
  }

  const body = Object.fromEntries(CONNECT_FIELDS.map(field => [field, device[field]]))
  const result = await postJson('/api/camera/connect-device', body, AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000))
  if (result?.connected !== true || typeof result.streaming !== 'boolean'
    || result.device_id !== body.device_id || typeof result.message !== 'string') {
    throw new SyntaxError('Invalid connection data')
  }
  return result
}

// Disconnect device. Require both the camera connection and acquisition to be closed.
export async function disconnectDevice(deviceId) {
  if (!isDeviceId(deviceId)) throw new SyntaxError('Invalid camera ID')
  const result = await postJson('/api/camera/disconnect-device', { device_id: deviceId },
    AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000))
  if (result?.connected !== false || result.streaming !== false || result.device_id !== null) {
    throw new SyntaxError('Invalid disconnection data')
  }
  return result
}

// Start acquisition and Stop acquisition must preserve the connected device ID.
export async function setCameraStreaming(deviceId, enabled) {
  if (!isDeviceId(deviceId) || typeof enabled !== 'boolean') throw new SyntaxError('Invalid stream request')
  const action = enabled ? 'start-stream' : 'stop-stream'
  const result = await postJson(`/api/camera/${action}`, { device_id: deviceId },
    AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000))
  if (result?.connected !== true || result.device_id !== deviceId || result.streaming !== enabled) {
    throw new SyntaxError('Invalid camera stream status')
  }
  return result
}
