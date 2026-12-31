import { io } from 'socket.io-client'
import { collectClientMetadata } from './clientIdentity.js'

export const socket = io({
  autoConnect: false,
  auth: cb => cb(collectClientMetadata()),
})

socket.on('connect_error', error => console.log('[Socket.IO] connect_error', error.message))
socket.on('disconnect', reason => {
  if (reason !== 'io client disconnect') console.log('[Socket.IO] disconnect', reason)
})
