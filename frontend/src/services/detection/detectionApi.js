import { deleteJson, getJson, postJson, putJson } from '../http.js'

export const DEFAULT_PAPER_CHECK_CONFIG = Object.freeze({
  paperCheckEnabled: true,
  paperResizeScale: 0.1,
  paperConfirmFrames: 2,
  paperReleaseFrames: 3,
  paperBrightnessTolerance: 18,
  paperAcceptRatio: 0.9,
  paperFlattenEnabled: false,
})

const PAPER_STATES = new Set([
  'PAPER_CHECK_DISABLED',
  'PAPER_REFERENCE_REQUIRED',
  'PAPER_ROI_REQUIRED',
  'PAPER_ROI_INVALID',
  'PAPER_REFERENCE_MISMATCH',
  'PAPER_FLATTEN_REFERENCE_REQUIRED',
  'PAPER_PRESENT',
  'PAPER_BREAK_SUSPECTED',
])

function readNumberPair(raw, integerOnly = false) {
  if (!Array.isArray(raw) || raw.length !== 2) return null
  const valid = integerOnly
    ? raw.every(value => Number.isInteger(value) && value > 0)
    : raw.every(value => typeof value === 'number' && Number.isFinite(value))
  return valid ? [raw[0], raw[1]] : null
}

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
    paperState: typeof raw.paper_state === 'string' && PAPER_STATES.has(raw.paper_state) ? raw.paper_state : null,
    paperAcceptedRatio: typeof raw.paper_accepted_ratio === 'number' && Number.isFinite(raw.paper_accepted_ratio)
      ? raw.paper_accepted_ratio
      : null,
    paperAcceptRatio: typeof raw.paper_accept_ratio === 'number' && Number.isFinite(raw.paper_accept_ratio)
      ? raw.paper_accept_ratio
      : null,
    paperBrightnessRange: readNumberPair(raw.paper_brightness_range),
    paperConfirmFrames: Number.isInteger(raw.paper_confirm_frames) ? raw.paper_confirm_frames : null,
    paperReleaseFrames: Number.isInteger(raw.paper_release_frames) ? raw.paper_release_frames : null,
    paperFlattenApplied: typeof raw.paper_flatten_applied === 'boolean' ? raw.paper_flatten_applied : null,
    paperAllowDownstream: typeof raw.paper_allow_downstream === 'boolean' ? raw.paper_allow_downstream : null,
    paperCandidate: typeof raw.paper_candidate === 'boolean' ? raw.paper_candidate : null,
    paperResizeShape: readNumberPair(raw.paper_resize_shape, true),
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

export function readPaperCheckConfig(raw) {
  if (!raw || typeof raw !== 'object') return { ...DEFAULT_PAPER_CHECK_CONFIG }
  return {
    paperCheckEnabled: typeof raw.paper_check_enabled === 'boolean'
      ? raw.paper_check_enabled
      : DEFAULT_PAPER_CHECK_CONFIG.paperCheckEnabled,
    paperResizeScale: typeof raw.paper_resize_scale === 'number' && Number.isFinite(raw.paper_resize_scale)
      ? raw.paper_resize_scale
      : DEFAULT_PAPER_CHECK_CONFIG.paperResizeScale,
    paperConfirmFrames: Number.isInteger(raw.paper_confirm_frames) && raw.paper_confirm_frames >= 1
      ? raw.paper_confirm_frames
      : DEFAULT_PAPER_CHECK_CONFIG.paperConfirmFrames,
    paperReleaseFrames: Number.isInteger(raw.paper_release_frames) && raw.paper_release_frames >= 1
      ? raw.paper_release_frames
      : DEFAULT_PAPER_CHECK_CONFIG.paperReleaseFrames,
    paperBrightnessTolerance: typeof raw.paper_brightness_tolerance === 'number'
      && Number.isFinite(raw.paper_brightness_tolerance)
      ? raw.paper_brightness_tolerance
      : DEFAULT_PAPER_CHECK_CONFIG.paperBrightnessTolerance,
    paperAcceptRatio: typeof raw.paper_accept_ratio === 'number' && Number.isFinite(raw.paper_accept_ratio)
      ? raw.paper_accept_ratio
      : DEFAULT_PAPER_CHECK_CONFIG.paperAcceptRatio,
    paperFlattenEnabled: typeof raw.paper_flatten_enabled === 'boolean'
      ? raw.paper_flatten_enabled
      : DEFAULT_PAPER_CHECK_CONFIG.paperFlattenEnabled,
  }
}

export function readDetectionConfigResponse(raw) {
  if (
    !raw
    || typeof raw !== 'object'
    || typeof raw.device_id !== 'string'
    || typeof raw.connection_id !== 'string'
  ) {
    throw new SyntaxError('Invalid detection config response')
  }
  return {
    deviceId: raw.device_id,
    connectionId: raw.connection_id,
    paperCheck: readPaperCheckConfig(raw.paper_check),
    version: Number.isInteger(raw.version) ? raw.version : 0,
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

export async function getDetectionConfig(deviceId, connectionId, signal) {
  const query = queryParams({ device_id: deviceId, connection_id: connectionId })
  return readDetectionConfigResponse(await getJson(`/api/detection/config?${query}`, signal))
}

export async function updateDetectionConfig({ deviceId, connectionId, paperCheck }, signal) {
  const payload = {
    device_id: deviceId,
    connection_id: connectionId,
    paper_check: {
      paper_check_enabled: Boolean(paperCheck.paperCheckEnabled),
      paper_resize_scale: Number(paperCheck.paperResizeScale),
      paper_confirm_frames: Math.round(Number(paperCheck.paperConfirmFrames)),
      paper_release_frames: Math.round(Number(paperCheck.paperReleaseFrames)),
      paper_brightness_tolerance: Number(paperCheck.paperBrightnessTolerance),
      paper_accept_ratio: Number(paperCheck.paperAcceptRatio),
      paper_flatten_enabled: Boolean(paperCheck.paperFlattenEnabled),
    },
  }
  return readDetectionConfigResponse(await putJson('/api/detection/config', payload, signal))
}
