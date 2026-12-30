import { getJson } from '../http.js'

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

function readBackgroundSample(raw) {
  if (raw == null) return null
  if (typeof raw !== 'object' || typeof raw.preview_png !== 'string') return null
  return {
    cameraId: String(raw.camera_id ?? ''),
    sourceWidth: Number(raw.source_width ?? 0),
    sourceHeight: Number(raw.source_height ?? 0),
    frameIndex: Number(raw.frame_index ?? 0),
    crop: Array.isArray(raw.crop) ? raw.crop.map(Number) : [],
    level: Number(raw.level ?? 0),
    sigma: Number(raw.sigma ?? 0),
    previewPng: raw.preview_png,
    hasContextPng: Boolean(raw.has_context_png),
  }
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
    configVersion: Number.isInteger(raw.config_version) ? raw.config_version : 1,
    hasBackgroundReference: raw.has_background_reference === true,
    inputFps: Number.isFinite(raw.input_fps) ? raw.input_fps : 0,
    processingFps: Number.isFinite(raw.processing_fps) ? raw.processing_fps : 0,
    processedFrames: Number.isInteger(raw.processed_frames) ? raw.processed_frames : 0,
    skippedFrames: Number.isInteger(raw.skipped_frames) ? raw.skipped_frames : 0,
    totalSpots: Number.isInteger(raw.total_spots) ? raw.total_spots : 0,
    lastResultId: typeof raw.last_result_id === 'string' ? raw.last_result_id : null,
    error: typeof raw.error === 'string' && raw.error ? raw.error : null,
  }
}

export function readDetectionConfiguration(raw) {
  if (!raw || typeof raw !== 'object' || !raw.settings || typeof raw.settings !== 'object') {
    throw new SyntaxError('Invalid detection configuration')
  }
  return {
    version: Number.isInteger(raw.version) ? raw.version : 1,
    persisted: raw.persisted === true,
    settings: { ...raw.settings },
    backgroundSample: readBackgroundSample(raw.background_sample),
  }
}

export async function getDetectionStatus(signal) {
  return readDetectionStatus(await getJson('/api/detection/status', signal))
}

export async function getDetectionConfiguration(signal) {
  return readDetectionConfiguration(await getJson('/api/detection/configuration', signal))
}
