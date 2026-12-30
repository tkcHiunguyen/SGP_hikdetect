<script setup>
import { ref, watch } from 'vue'
import rebootIcon from '@/assets/icons/phosphor/power.svg'
import AppButton from '@/components/ui/AppButton.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import AppModal from '@/components/ui/AppModal.vue'
import AppPanel from '@/components/ui/AppPanel.vue'
import { useToast } from '@/components/ui/useToast.js'
import { useCameraStore } from '@/stores/cameraStore.js'
import { useDetectStore } from '@/stores/detectStore.js'

const cameras = useCameraStore()
const detect = useDetectStore()
const toast = useToast()
const target = ref(null)
const warning = ref('')

// Reboot Camera confirmation belongs to one connection, even if the same camera reconnects.
watch(() => cameras.connectionId, connectionId => {
  target.value = null
  if (connectionId) warning.value = ''
}, { flush: 'sync' })

function handleReboot() {
  target.value = { deviceId: cameras.connectedDeviceId, connectionId: cameras.connectionId }
}

// Cancel, OK, Close and Escape dismiss the current dialog without sending a command.
function handleDismiss() {
  target.value = null
  warning.value = ''
}

// A disconnect can arrive before or after the reboot response.
async function handleConfirmReboot() {
  if (!target.value) return
  const { deviceId, connectionId } = target.value
  target.value = null
  const result = await cameras.requestDeviceReboot(deviceId, connectionId)
  if (cameras.connectionId && cameras.connectionId !== connectionId) return
  if (result === null) warning.value = 'Reboot not confirmed. Check the camera connection.'
  else if (result?.cleanupFailed) warning.value = 'Reboot accepted. Camera cleanup failed. Use Link to reconnect without rebooting again.'
  else if (result) toast.info({ title: 'Reboot command sent', message: 'Reconnect manually after the camera restarts.' })
}
</script>

<template>
  <AppPanel title="Device">
    <AppButton
      compact
      class="w-full"
      variant="outline"
      hover-color="var(--hk-green-light)"
      hover-text-color="var(--hk-black)"
      aria-haspopup="dialog"
      :disabled="!cameras.connectionId || cameras.connectionBusy || cameras.isRecording || detect.isRunning"
      :loading="Boolean(cameras.rebootingDeviceId)"
      loading-label="Rebooting camera…"
      @click="handleReboot"
    >
      <AppIcon :src="rebootIcon" hover-motion="power" />
      Reboot Camera
    </AppButton>
  </AppPanel>
  <AppModal
    :open="!!target || !!warning"
    :title="warning ? 'Reboot Camera' : 'Reboot camera?'"
    :width="400"
    :show-ok="!!warning"
    @update:open="handleDismiss"
  >
    <p v-if="warning" role="alert">{{ warning }}</p>
    <p v-else class="wrap-anywhere">
      Reboot <strong>{{ cameras.connectedDeviceSnapshot?.model }} {{ cameras.connectedDeviceSnapshot?.serial || target?.deviceId }}</strong>?
      This will stop any active stream and disconnect the camera. Reconnect manually after it restarts.
    </p>
    <template v-if="target" #actions>
      <AppButton compact variant="outline" autofocus @click="handleDismiss">Cancel</AppButton>
      <AppButton compact variant="danger" :disabled="cameras.connectionBusy" @click="handleConfirmReboot">Reboot</AppButton>
    </template>
  </AppModal>
</template>
