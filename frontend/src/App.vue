<script setup>
import { onScopeDispose, watch } from 'vue'
import { RouterView } from 'vue-router'
import { useToast } from '@/components/ui/useToast.js'
import DesktopLayout from './layouts/DesktopLayout.vue'
import { useCameraStore } from './stores/cameraStore.js'
import { useDetectStore } from './stores/detectStore.js'
import { useStreamStore } from './stores/streamStore.js'
import { listenForCameraEvents } from './services/camera/cameraSocket.js'
import { listenForDetectionEvents } from './services/detection/detectionSocket.js'
import { socket } from './services/socket.js'

const cameras = useCameraStore()
const detect = useDetectStore()
const stream = useStreamStore()
const toast = useToast()
let hasConnectedSocket = false
let socketDropped = false
let lastCameraLabel = ''

function handleSocketConnect() {
  hasConnectedSocket = true
}

function handleSocketDisconnect() {
  socketDropped = true
  cameras.clearConnectionStatus()
  detect.clearRuntimeOnDisconnect()
  socketDropped = false
  if (hasConnectedSocket) {
    toast.error({ title: 'Backend disconnected', message: 'Connection to the server was lost.' })
  }
}

watch(
  () => [cameras.connectedDeviceId, cameras.connectionId],
  ([deviceId, connectionId]) => {
    detect.syncCameraSession(deviceId, connectionId)
  },
  { immediate: true, flush: 'sync' },
)

// Surface unexpected camera link drops without duplicating explicit Disconnect or Reboot actions.
watch(() => cameras.connectedDeviceSnapshot, snapshot => {
  if (snapshot) lastCameraLabel = snapshot.model || snapshot.serial || snapshot.device_id || ''
}, { immediate: true })

watch(() => cameras.connectedDeviceId, (next, previous) => {
  if (!next && previous && !socketDropped && !cameras.disconnectingDeviceId && !cameras.rebootingDeviceId) {
    toast.warning({ title: 'Camera connection lost', message: lastCameraLabel || previous })
  }
  if (!next) lastCameraLabel = ''
}, { flush: 'sync' })

// Keep camera status synchronized across page changes with one Socket.IO subscription.
const stopListening = listenForCameraEvents(
  socket,
  cameras.applyDevices,
  cameras.applyConnectionStatus,
  handleSocketDisconnect,
  cameras.applyAutoExposureStatus,
  cameras.applyRecordingStatus,
  stream.applyRoiProfile,
)
const stopListeningDetection = listenForDetectionEvents(socket, {
  onState: detect.applyStatus,
  onConfig: detect.applyConfig,
  onPaperReference: detect.applyPaperReference,
  onError: message => {
    detect.applyError(message)
    toast.error({ title: 'Detection error', message })
  },
  onDisconnect: detect.clearRuntimeOnDisconnect,
})
socket.on('connect', handleSocketConnect)
socket.connect()
onScopeDispose(() => {
  socket.off('connect', handleSocketConnect)
  stopListening()
  stopListeningDetection()
  socket.disconnect()
})
</script>

<template>
  <DesktopLayout>
    <RouterView v-slot="{ Component }">
      <KeepAlive>
        <component :is="Component" />
      </KeepAlive>
    </RouterView>
  </DesktopLayout>
</template>
