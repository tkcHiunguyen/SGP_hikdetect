import { readDetectionConfiguration, readDetectionStatus } from './detectionApi.js'

// Subscribe to backend detection state and configuration events.
export function listenForDetectionEvents(socket, handlers) {
  function receiveState(raw) {
    try {
      handlers.onState?.(readDetectionStatus(raw))
    } catch {
      console.log('[Socket.IO] detection-state received invalid data')
    }
  }

  function receiveConfiguration(raw) {
    try {
      handlers.onConfiguration?.(readDetectionConfiguration(raw))
    } catch {
      console.log('[Socket.IO] detection-configuration received invalid data')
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
  socket.on('detection-configuration', receiveConfiguration)
  socket.on('detection-error', receiveError)
  socket.on('disconnect', handleDisconnect)

  return () => {
    socket.off('detection-state', receiveState)
    socket.off('detection-configuration', receiveConfiguration)
    socket.off('detection-error', receiveError)
    socket.off('disconnect', handleDisconnect)
  }
}
