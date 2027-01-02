import {
  readDetectionConfigResponse,
  readDetectionStatus,
  readPaperReferenceResponse,
} from './detectionApi.js'

// Subscribe to backend detection state, config, paper reference and error events.
export function listenForDetectionEvents(socket, handlers) {
  function receiveState(raw) {
    try {
      handlers.onState?.(readDetectionStatus(raw))
    } catch {
      console.log('[Socket.IO] detection-state received invalid data')
    }
  }

  function receiveConfig(raw) {
    try {
      handlers.onConfig?.(readDetectionConfigResponse(raw))
    } catch {
      console.log('[Socket.IO] detection-config received invalid data')
    }
  }

  function receivePaperReference(raw) {
    try {
      handlers.onPaperReference?.(readPaperReferenceResponse(raw))
    } catch {
      console.log('[Socket.IO] detection-paper-reference received invalid data')
    }
  }

  function receiveError(raw) {
    const message = typeof raw?.message === 'string' && raw.message ? raw.message : 'Detection error'
    handlers.onError?.(message, raw)
  }

  function handleDisconnect() {
    handlers.onDisconnect?.()
  }

  socket.on('detection-state', receiveState)
  socket.on('detection-config', receiveConfig)
  socket.on('detection-paper-reference', receivePaperReference)
  socket.on('detection-error', receiveError)
  socket.on('disconnect', handleDisconnect)

  return () => {
    socket.off('detection-state', receiveState)
    socket.off('detection-config', receiveConfig)
    socket.off('detection-paper-reference', receivePaperReference)
    socket.off('detection-error', receiveError)
    socket.off('disconnect', handleDisconnect)
  }
}
