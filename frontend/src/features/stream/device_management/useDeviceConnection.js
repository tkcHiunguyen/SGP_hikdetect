import { nextTick, onScopeDispose, ref } from 'vue'
import { useToast } from '../../../components/ui/useToast.js'

const MIN_CONNECTION_LOADING_MS = 1000

export function useDeviceConnection(cameras) {
  const toast = useToast()
  const connectionNotice = ref('')
  let closeTimer
  onScopeDispose(() => {
    clearTimeout(closeTimer)
    connectionNotice.value = ''
  })

  // Link button label for the current camera and any pending request.
  function connectionLabel(device) {
    const name = `${device.model} ${device.ip || device.serial}`
    if (device.selectionKey && device.device_id === cameras.connectingDeviceId) return `Connecting to ${name}`
    if (device.selectionKey && device.device_id === cameras.disconnectingDeviceId) return `Disconnecting from ${name}`
    if (device.selectionKey && device.device_id === cameras.connectedDeviceId) return `Disconnect ${name}`
    return `Connect ${name}`
  }

  // Connect or Disconnect the clicked camera and keep its progress dialog visible for the minimum duration.
  async function handleConnection(device) {
    if (connectionNotice.value || cameras.connectionBusy) return
    const disconnect = device.device_id === cameras.connectedDeviceId
    const request = disconnect
      ? cameras.requestDeviceDisconnection(device)
      : cameras.requestDeviceConnection(device)
    if (!cameras.connectionBusy) return request

    const label = device.model || device.serial || device.ip || device.device_id
    const action = disconnect ? 'Disconnecting from' : 'Connecting to'
    connectionNotice.value = `${action} ${label}`
    await nextTick()
    const earliestCloseMs = performance.now() + MIN_CONNECTION_LOADING_MS
    let result = null
    try {
      result = await request
      return result
    } finally {
      if (connectionNotice.value) {
        const remainingMs = Math.ceil(earliestCloseMs - performance.now())
        closeTimer = setTimeout(() => {
          connectionNotice.value = ''
          if (disconnect) {
            if (result) toast.info({ title: 'Camera disconnected', message: label })
            else toast.error({ title: 'Disconnect failed', message: label })
          } else if (result) {
            toast.success({ title: 'Camera connected', message: label })
          } else {
            toast.error({ title: 'Connection failed', message: label })
          }
        }, Math.max(0, remainingMs))
      }
    }
  }

  return { handleConnection, connectionLabel, connectionNotice }
}
