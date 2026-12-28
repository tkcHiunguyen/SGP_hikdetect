<script setup>
import { onScopeDispose } from 'vue'
import { RouterView } from 'vue-router'
import DesktopLayout from './layouts/DesktopLayout.vue'
import { useCameraStore } from './stores/cameraStore.js'
import { listenForCameraEvents } from './services/camera/cameraSocket.js'
import { socket } from './services/socket.js'

const cameras = useCameraStore()
// Keep camera status synchronized across page changes with one Socket.IO subscription.
const stopListening = listenForCameraEvents(
  socket,
  cameras.applyDevices,
  cameras.applyConnectionStatus,
  cameras.clearConnectionStatus,
  cameras.applyAutoExposureStatus,
)
socket.connect()
onScopeDispose(() => {
  stopListening()
  socket.disconnect()
})
</script>

<template>
  <DesktopLayout>
    <RouterView />
  </DesktopLayout>
</template>
