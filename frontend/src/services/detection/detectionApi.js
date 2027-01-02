import { deleteJson, getJson, postJson } from '../http.js'

function readRoi(raw) {
  if (raw == null) return null
  if (
    typeof raw !== 'object'
    || !Number.isInteger(raw.x)
    || !Number.isInteger(raw.y)
    || !Number.isInteger(raw.width)
    || !Number.isInteger(raw.height)
  ) {
    return null
  }
  return { x: raw.x, y: raw.y, width: raw.width, height: raw.height }
}

function queryParams(params) {
  return new URLSearchParams(params).toString()
}

export function readDetectionStatus(raw) {
  if (!raw || typeof raw !== 'object') throw new SyntaxError('Invalid detection status')
  return {
    state: ['idle', 'running', 'error'].includes(raw.state) ? raw.state : 'idle',
    running: raw.running === true,
    deviceId: typeof raw.device_id === 'string' ? raw.device_id : null,
    connectionId: typeof raw.connection_id === 'string' ? raw.connection_id : null,
    streamEpoch: Number.isSafeInteger(raw.stream_epoch) ? raw.stream_epoch : null,
    runId: typeof raw.run_id === 'string' ? raw.run_id : null,
    roi: readRoi(raw.roi),
    inputFps: Number.isFinite(raw.input_fps) ? raw.input_fps : 0,
    processingFps: Number.isFinite(raw.processing_fps) ? raw.processing_fps : 0,
    processedFrames: Number.isInteger(raw.processed_frames) ? raw.processed_frames : 0,
    skippedFrames: Number.isInteger(raw.skipped_frames) ? raw.skipped_frames : 0,
    lastElapsedMs: Number.isFinite(raw.last_elapsed_ms) ? raw.last_elapsed_ms : 0,
    frameIndex: Number.isSafeInteger(raw.frame_index) ? raw.frame_index : null,
    error: typeof raw.error === 'string' && raw.error ? raw.error : null,
  }
}

export function readPaperSnapshot(raw) {
  if (
    !raw
    || typeof raw !== 'object'
    || typeof raw.snapshot_id !== 'string'
    || typeof raw.image_url !== 'string'
    || !Number.isInteger(raw.width)
    || !Number.isInteger(raw.height)
  ) {
    throw new SyntaxError('Invalid paper snapshot response')
  }
  return {
    id: raw.snapshot_id,
    deviceId: typeof raw.device_id === 'string' ? raw.device_id : null,
    connectionId: typeof raw.connection_id === 'string' ? raw.connection_id : null,
    width: raw.width,
    height: raw.height,
    frameIndex: Number.isSafeInteger(raw.frame_index) ? raw.frame_index : null,
    capturedAtUnixMs: Number.isSafeInteger(raw.captured_at_unix_ms) ? raw.captured_at_unix_ms : null,
    imageUrl: raw.image_url,
  }
}

function readPaperReferenceData(raw) {
  if (raw == null) return null
  if (typeof raw !== 'object') throw new SyntaxError('Invalid paper reference data')
  const crop = readRoi(raw.crop)
  if (
    !crop
    || !Number.isInteger(raw.source_width)
    || !Number.isInteger(raw.source_height)
    || !Number.isFinite(raw.level)
    || !Number.isFinite(raw.sigma)
    || typeof raw.context_url !== 'string'
    || typeof raw.preview_url !== 'string'
  ) {
    throw new SyntaxError('Invalid paper reference fields')
  }
  return {
    sourceWidth: raw.source_width,
    sourceHeight: raw.source_height,
    frameIndex: Number.isSafeInteger(raw.frame_index) ? raw.frame_index : null,
    capturedAtUnixMs: Number.isSafeInteger(raw.captured_at_unix_ms) ? raw.captured_at_unix_ms : null,
    crop,
    level: raw.level,
    sigma: raw.sigma,
    previewUrl: raw.preview_url,
    contextUrl: raw.context_url,
    version: Number.isInteger(raw.version) ? raw.version : 1,
  }
}

export function readPaperReferenceResponse(raw) {
  if (
    !raw
    || typeof raw !== 'object'
    || typeof raw.device_id !== 'string'
    || typeof raw.connection_id !== 'string'
  ) {
    throw new SyntaxError('Invalid paper reference response')
  }
  return {
    deviceId: raw.device_id,
    connectionId: raw.connection_id,
    sample: readPaperReferenceData(raw.sample),
  }
}

export async function getDetectionStatus(signal) {
  return readDetectionStatus(await getJson('/api/detection/status', signal))
}

export async function startDetection({ deviceId, connectionId, roi = null }, signal) {
  const payload = {
    device_id: deviceId,
    connection_id: connectionId,
    roi: roi ? { x: roi.x, y: roi.y, width: roi.width, height: roi.height } : null,
  }
  return readDetectionStatus(await postJson('/api/detection/start', payload, signal))
}

export async function stopDetection({ deviceId = null, connectionId = null } = {}, signal) {
  const payload = {
    device_id: deviceId,
    connection_id: connectionId,
  }
  return readDetectionStatus(await postJson('/api/detection/stop', payload, signal))
}

export async function getPaperReference(deviceId, connectionId, signal) {
  const query = queryParams({ device_id: deviceId, connection_id: connectionId })
  return readPaperReferenceResponse(await getJson(`/api/detection/paper-reference?${query}`, signal))
}

export async function capturePaperSnapshot({ deviceId, connectionId, fresh = false }, signal) {
  const payload = {
    device_id: deviceId,
    connection_id: connectionId,
    fresh: Boolean(fresh),
  }
  return readPaperSnapshot(await postJson('/api/detection/paper-reference/snapshot', payload, signal))
}

export async function applyPaperReference({ deviceId, connectionId, snapshotId, crop }, signal) {
  const payload = {
    device_id: deviceId,
    connection_id: connectionId,
    snapshot_id: snapshotId,
    crop: { x: crop.x, y: crop.y, width: crop.width, height: crop.height },
  }
  return readPaperReferenceResponse(await postJson('/api/detection/paper-reference', payload, signal))
}

export async function clearPaperReference({ deviceId, connectionId }, signal) {
  const query = queryParams({ device_id: deviceId, connection_id: connectionId })
  return readPaperReferenceResponse(await deleteJson(`/api/detection/paper-reference?${query}`, signal))
}
