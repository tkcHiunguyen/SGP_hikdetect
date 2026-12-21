import { io } from 'socket.io-client'

export const socket = io({ autoConnect: false })

socket.on('connect_error', error => console.log('[Socket.IO] connect_error', error.message))
socket.on('disconnect', reason => {
  if (reason !== 'io client disconnect') console.log('[Socket.IO] disconnect', reason)
})
