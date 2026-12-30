import { getJson, postJson } from '../http.js'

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
