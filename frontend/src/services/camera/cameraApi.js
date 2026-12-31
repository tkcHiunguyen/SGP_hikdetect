import { deleteJson, getJson, postJson } from '../http.js'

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

function isConnectionId(id) {
  return typeof id === 'string' && /^[0-9a-f]{32}$/.test(id)
}

const AUTO_EXPOSURE_STATES = new Set([
  'off', 'waiting', 'adjusting', 'stable', 'limit', 'unchanged', 'unsupported_format', 'error',
])

function isGrayTarget(value) {
  return Number.isInteger(value) && value >= 0 && value <= 255
}

// Read the backend exposure loop separately from the camera firmware flag.
function readAutoExposure(data) {
  const { enabled, target_gray: targetGray, mean_gray: meanGray, exposure_us: exposureUs, status } = data ?? {}
  if (typeof enabled !== 'boolean' || !isGrayTarget(targetGray) || !AUTO_EXPOSURE_STATES.has(status)
    || (meanGray !== null && (!Number.isFinite(meanGray) || meanGray < 0 || meanGray > 255))
    || (exposureUs !== null && (!Number.isFinite(exposureUs) || exposureUs < 0))) {
    throw new SyntaxError('Invalid Auto Exposure status')
  }
  return { enabled, targetGray, meanGray, exposureUs, status }
}

function readAutoExposureResponse(data, deviceId, connectionId) {
  if (data?.device_id !== deviceId || data.connection_id !== connectionId) {
    throw new SyntaxError('Invalid Auto Exposure session')
  }
  return readAutoExposure(data)
}

// Socket.IO carries the same session-bound shape as the HTTP response.
export function readAutoExposureEvent(data) {
  if (!isDeviceId(data?.device_id) || !isConnectionId(data?.connection_id)) {
    throw new SyntaxError('Invalid Auto Exposure session')
  }
  return {
    deviceId: data.device_id,
    connectionId: data.connection_id,
    ...readAutoExposureResponse(data, data.device_id, data.connection_id),
  }
}

// Auto Exposure reads and partial writes verify the same session-bound response.
export async function getAutoExposureStatus(deviceId, connectionId, signal) {
  if (!isDeviceId(deviceId) || !isConnectionId(connectionId)) throw new SyntaxError('Invalid camera session')
  const query = new URLSearchParams({ device_id: deviceId, connection_id: connectionId })
  const timeout = AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000)
  const data = await getJson('/api/camera/auto-exposure?' + query, signal ? AbortSignal.any([signal, timeout]) : timeout)
  return readAutoExposureResponse(data, deviceId, connectionId)
}

export async function setAppAutoExposure(deviceId, connectionId, { enabled, targetGray }, signal) {
  if (!isDeviceId(deviceId) || !isConnectionId(connectionId) || (enabled === undefined && targetGray === undefined)
    || (enabled !== undefined && typeof enabled !== 'boolean') || (targetGray !== undefined && !isGrayTarget(targetGray))) {
    throw new SyntaxError('Invalid Auto Exposure settings')
  }
  const timeout = AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000)
  const data = await postJson('/api/camera/auto-exposure', {
    device_id: deviceId, connection_id: connectionId, enabled, target_gray: targetGray,
  }, AbortSignal.any([signal, timeout]))
  const result = readAutoExposureResponse(data, deviceId, connectionId)
  if ((enabled !== undefined && result.enabled !== enabled) || (targetGray !== undefined && result.targetGray !== targetGray)) {
    throw new SyntaxError('Missing Auto Exposure confirmation')
  }
  return result
}

// HTTP and Socket.IO must agree on the session that owns a live camera.
export function isConnectionStatus(status) {
  return typeof status?.connected === 'boolean' && typeof status.streaming === 'boolean'
    && (status.connected
      ? isDeviceId(status.device_id) && isConnectionId(status.connection_id)
      : !status.streaming && status.device_id === null && status.connection_id === null)
}

export function isCameraList(results) {
  return Array.isArray(results) && results.every(device =>
    isCamera(device) && (device.device_id == null || isDeviceId(device.device_id)))
}

// Image Quality accepts partial camera support and preserves the SDK's exact limits.
function readParameter(parameter) {
  const { value, min, max, step, writable } = parameter ?? {}
  if (![value, min, max].every(Number.isFinite) || value < min || value > max
    || (step != null && (!Number.isFinite(step) || step <= 0))) return null
  return { value, min, max, step: step ?? null, writable: writable === true }
}

// Validate manual input and recheck queued edits against the latest SDK limits.
export function isImageQualityValue({ min, max, step }, value) {
  if (!Number.isFinite(value) || value < min || value > max) return false
  if (step == null) return true
  const steps = (value - min) / step
  return Math.abs(steps - Math.round(steps)) < 1e-9
}

export async function getImageQuality(deviceId, connectionId, signal) {
  if (!isDeviceId(deviceId) || !isConnectionId(connectionId)) throw new SyntaxError('Invalid camera session')
  const query = new URLSearchParams({ device_id: deviceId, connection_id: connectionId })
  const timeout = AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000)
  const requestSignal = signal ? AbortSignal.any([signal, timeout]) : timeout
  const data = await getJson('/api/camera/image-quality?' + query, requestSignal)
  return readImageQuality(data, deviceId, connectionId)
}

// Send one edited field and require a fresh SDK reading for that field.
const QUALITY_PARAMETERS = { exposureUs: 'exposure_us', gainDb: 'gain_db', frameRate: 'frame_rate' }

export async function setImageQuality(deviceId, connectionId, key, value) {
  if (!isDeviceId(deviceId) || !isConnectionId(connectionId)
    || !Object.hasOwn(QUALITY_PARAMETERS, key) || !Number.isFinite(value)) {
    throw new SyntaxError('Invalid Image Quality update')
  }
  const data = await postJson('/api/camera/image-quality', {
    device_id: deviceId, connection_id: connectionId, parameter: QUALITY_PARAMETERS[key], value,
  }, AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000))
  const result = readImageQuality(data, deviceId, connectionId)
  if (!result.fields[key]) throw new SyntaxError('Missing Image Quality confirmation')
  return result
}

function readImageQuality(data, deviceId, connectionId) {
  if (data?.device_id !== deviceId || data.connection_id !== connectionId
    || !(data.auto_exposure === null || typeof data.auto_exposure === 'boolean')) {
    throw new SyntaxError('Invalid Image Quality response')
  }
  const exposureUs = readParameter(data.exposure_us)
  if (exposureUs && data.auto_exposure) exposureUs.writable = false
  return {
    fields: { exposureUs, gainDb: readParameter(data.gain_db), frameRate: readParameter(data.frame_rate) },
    appAutoExposure: data.app_auto_exposure === undefined ? null : readAutoExposure(data.app_auto_exposure),
  }
}

// Persist the confirmed camera configuration in UserSet1 and select it at startup.
export async function saveCameraUserSet({ deviceId, connectionId, streaming, expectedImageQuality }) {
  const expected = Object.fromEntries(Object.entries(QUALITY_PARAMETERS)
    .map(([key, name]) => [name, expectedImageQuality?.[key]]))
  if (!isDeviceId(deviceId) || !isConnectionId(connectionId) || typeof streaming !== 'boolean'
    || !Object.values(expected).some(Number.isFinite)
    || Object.values(expected).some(value => value !== null && !Number.isFinite(value))) {
    throw new SyntaxError('Invalid UserSet save request')
  }
  const data = await postJson('/api/camera/user-set-save', {
    device_id: deviceId, connection_id: connectionId, streaming, expected_image_quality: expected,
  }, AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000))
  if (!isConnectionStatus(data) || !data.connected || data.device_id !== deviceId
    || data.connection_id !== connectionId || data.user_set !== 'UserSet1'
    || typeof data.startup_set !== 'boolean' || (!streaming && data.streaming)) {
    throw new SyntaxError('Invalid UserSet save response')
  }
  return data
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
  if (!isConnectionStatus(result) || !result.connected
    || result.device_id !== body.device_id || typeof result.message !== 'string') {
    throw new SyntaxError('Invalid connection data')
  }
  return result
}

// Disconnect and Reboot must both release the device and end acquisition.
export function disconnectDevice(deviceId) {
  return postDeviceRelease('/api/camera/disconnect-device', { device_id: deviceId })
}

export async function rebootCamera(deviceId, connectionId) {
  if (!isConnectionId(connectionId)) throw new SyntaxError('Invalid camera connection ID')
  try {
    return await postDeviceRelease('/api/camera/reboot-device', { device_id: deviceId, connection_id: connectionId })
  } catch (error) {
    // The command was accepted. Only the SDK handle still needs cleanup.
    const status = error.body
    if (error.status === 503 && status?.error?.code === 'REBOOT_CLEANUP_FAILED'
      && isConnectionStatus(status) && !status.connected) return { ...status, cleanupFailed: true }
    throw error
  }
}

async function postDeviceRelease(path, body) {
  if (!isDeviceId(body.device_id)) throw new SyntaxError('Invalid camera ID')
  const result = await postJson(path, body, AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000))
  if (!isConnectionStatus(result) || result.connected) {
    throw new SyntaxError('Invalid disconnection data')
  }
  return result
}

const RECORDING_STATES = new Set(['idle', 'recording', 'ready', 'error'])

function isRecordingId(id) {
  return typeof id === 'string' && /^[0-9a-f]{32}$/.test(id)
}

// Validate MP4 recording snapshots shared by HTTP and Socket.IO.
export function readRecordingStatus(data) {
  const {
    device_id: deviceId = null,
    connection_id: connectionId = null,
    state,
    recording,
    recording_id: recordingId = null,
    filename = null,
    started_at_unix_ms: startedAtUnixMs = null,
    size_bytes: sizeBytes = null,
    encoded_frames: encodedFrames = 0,
    dropped_frames: droppedFrames = 0,
    duration_seconds: durationSeconds = 0,
    error = null,
  } = data ?? {}
  if (!RECORDING_STATES.has(state) || typeof recording !== 'boolean'
    || (deviceId !== null && !isDeviceId(deviceId))
    || (connectionId !== null && !isConnectionId(connectionId))
    || (recordingId !== null && !isRecordingId(recordingId))
    || (filename !== null && typeof filename !== 'string')
    || (startedAtUnixMs !== null && (!Number.isInteger(startedAtUnixMs) || startedAtUnixMs < 0))
    || (sizeBytes !== null && (!Number.isInteger(sizeBytes) || sizeBytes < 0))
    || !Number.isInteger(encodedFrames) || encodedFrames < 0
    || !Number.isInteger(droppedFrames) || droppedFrames < 0
    || !Number.isFinite(durationSeconds) || durationSeconds < 0
    || (error !== null && typeof error !== 'string')) {
    throw new SyntaxError('Invalid recording status')
  }
  return {
    deviceId, connectionId, state, recording, recordingId, filename, startedAtUnixMs,
    sizeBytes, encodedFrames, droppedFrames, durationSeconds, error,
  }
}

export async function getRecordingStatus() {
  const data = await getJson('/api/camera/recording', AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000))
  return readRecordingStatus(data)
}

export async function startCameraRecording(deviceId, connectionId) {
  if (!isDeviceId(deviceId) || !isConnectionId(connectionId)) throw new SyntaxError('Invalid camera session')
  const data = await postJson('/api/camera/start-recording', {
    device_id: deviceId, connection_id: connectionId,
  }, AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000))
  return readRecordingStatus(data)
}

export async function stopCameraRecording(deviceId, connectionId) {
  if (!isDeviceId(deviceId) || !isConnectionId(connectionId)) throw new SyntaxError('Invalid camera session')
  const data = await postJson('/api/camera/stop-recording', {
    device_id: deviceId, connection_id: connectionId,
  }, AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000))
  return readRecordingStatus(data)
}

export async function discardCameraRecording(recordingId) {
  if (!isRecordingId(recordingId)) throw new SyntaxError('Invalid recording ID')
  return deleteJson(`/api/camera/recording-files/${recordingId}`, AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000))
}

export function getRecordingDownloadUrl(recordingId) {
  if (!isRecordingId(recordingId)) throw new SyntaxError('Invalid recording ID')
  return `/api/camera/recording-files/${recordingId}`
}

// Start acquisition and Stop acquisition must preserve the connected device ID.
export async function setCameraStreaming(deviceId, enabled) {
  if (!isDeviceId(deviceId) || typeof enabled !== 'boolean') throw new SyntaxError('Invalid stream request')
  const action = enabled ? 'start-stream' : 'stop-stream'
  const result = await postJson(`/api/camera/${action}`, { device_id: deviceId },
    AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000))
  if (!isConnectionStatus(result) || result.device_id !== deviceId || result.streaming !== enabled) {
    throw new SyntaxError('Invalid camera stream status')
  }
  return result
}

function readRoiRect(rect) {
  if (rect === null || rect === undefined) return null
  const { x, y, width, height } = rect
  if (![x, y, width, height].every(Number.isInteger) || x < 0 || y < 0 || width < 8 || height < 8) {
    throw new SyntaxError('Invalid camera ROI rectangle')
  }
  return { x, y, width, height }
}

function readCameraRoiResponse(data, deviceId, connectionId) {
  if (data?.device_id !== deviceId || data.connection_id !== connectionId || typeof data.enabled !== 'boolean') {
    throw new SyntaxError('Invalid camera ROI session')
  }
  const rect = readRoiRect(data.rect)
  const frameWidth = data.frame_width ?? null
  const frameHeight = data.frame_height ?? null
  if ((frameWidth !== null && (!Number.isInteger(frameWidth) || frameWidth < 1))
    || (frameHeight !== null && (!Number.isInteger(frameHeight) || frameHeight < 1))) {
    throw new SyntaxError('Invalid camera ROI frame size')
  }
  return { deviceId, connectionId, enabled: data.enabled, rect, frameWidth, frameHeight }
}

export function readCameraRoiEvent(data) {
  if (!isDeviceId(data?.device_id) || !isConnectionId(data?.connection_id)) {
    throw new SyntaxError('Invalid camera ROI event')
  }
  return readCameraRoiResponse(data, data.device_id, data.connection_id)
}

export async function getCameraRoi(deviceId, connectionId, signal) {
  if (!isDeviceId(deviceId) || !isConnectionId(connectionId)) throw new SyntaxError('Invalid camera session')
  const query = new URLSearchParams({ device_id: deviceId, connection_id: connectionId })
  const timeout = AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000)
  const data = await getJson('/api/camera/roi?' + query, signal ? AbortSignal.any([signal, timeout]) : timeout)
  return readCameraRoiResponse(data, deviceId, connectionId)
}

export async function saveCameraRoi({ deviceId, connectionId, enabled, rect, frameWidth, frameHeight }, signal) {
  if (!isDeviceId(deviceId) || !isConnectionId(connectionId) || typeof enabled !== 'boolean'
    || !Number.isInteger(frameWidth) || frameWidth < 8 || !Number.isInteger(frameHeight) || frameHeight < 8) {
    throw new SyntaxError('Invalid camera ROI update')
  }
  const cleanRect = readRoiRect(rect)
  if (!cleanRect) throw new SyntaxError('Invalid camera ROI rectangle')
  const timeout = AbortSignal.timeout(REQUEST_TIMEOUT_SECONDS * 1000)
  const data = await postJson('/api/camera/roi', {
    device_id: deviceId,
    connection_id: connectionId,
    enabled,
    rect: cleanRect,
    frame_width: frameWidth,
    frame_height: frameHeight,
  }, signal ? AbortSignal.any([signal, timeout]) : timeout)
  return readCameraRoiResponse(data, deviceId, connectionId)
}
