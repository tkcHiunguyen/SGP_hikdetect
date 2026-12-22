<script setup>
import { storeToRefs } from 'pinia'
import { computed } from 'vue'
import cameraIcon from '@/assets/icons/phosphor/camera.svg'
import clockIcon from '@/assets/icons/phosphor/clock-countdown.svg'
import linkBreak from '@/assets/icons/phosphor/link-break-bold.svg?no-inline'
import linkSimple from '@/assets/icons/phosphor/link-simple-bold.svg?no-inline'
import refreshIcon from '@/assets/icons/phosphor/arrows-clockwise.svg'
import AppButton from '@/components/ui/AppButton.vue'
import AppDialog from '@/components/ui/AppDialog.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import AppPanel from '@/components/ui/AppPanel.vue'
import AppProgress from '@/components/ui/AppProgress.vue'
import AppSelectableList from '@/components/ui/AppSelectableList.vue'
import { useCameraStore } from '@/stores/cameraStore.js'
import { useDeviceScan } from '../useDeviceScan.js'
import { useDeviceConnection } from '../useDeviceConnection.js'
import DeviceCard from './DeviceCard.vue'

const cameras = useCameraStore()
const { displayDevices, selectedDeviceIndex, scanning, hasScanned, connectionBusy, connectedDeviceId } = storeToRefs(cameras)
// Refresh device list and the retry countdown.
const { handleRefresh, retrySeconds, retryId, handleDismissRetry } = useDeviceScan(cameras)
// Link button and its Connect or Disconnect dialog.
const { handleConnection, connectionLabel, connectionNotice } = useDeviceConnection(cameras)
// Row IDs drive selection. Stable keys identify the connected camera across scans.
const listItems = computed(() => displayDevices.value.map(device => ({
  id: device.rowIndex, key: device.selectionKey, device,
})))
</script>

<template>
  <AppPanel
    class="grow"
    title="Device List"
    :empty-icon="cameraIcon"
    empty-icon-motion="shutter"
    :empty-text="hasScanned ? 'No cameras found' : 'No cameras listed'"
    empty-hint="Click Refresh to scan."
    outlined-body
    aria-live="polite"
    :aria-busy="scanning"
  >
    <template #actions>
      <AppButton
        variant="ghost"
        text-color="var(--hk-text)"
        icon-only
        aria-label="Refresh device list"
        :aria-disabled="scanning"
        @click="handleRefresh"
      >
        <AppIcon :src="refreshIcon" hover-motion="spin" />
      </AppButton>
    </template>
    <template v-if="retrySeconds" #overlay>
      <AppDialog
        :key="retryId"
        notice
        open
        lang="vi"
        :icon="clockIcon"
        icon-motion="tick"
        title="Thử lại sau:"
        @update:open="handleDismissRetry"
      >
        {{ retrySeconds }} giây
      </AppDialog>
    </template>
    <div v-if="scanning" class="grid min-h-full content-center gap-2 px-2 text-center">
      <span>Scanning...</span>
      <AppProgress class="indeterminate" label="Scanning for cameras" />
    </div>
    <AppSelectableList
      v-else-if="listItems.length"
      :model-value="selectedDeviceIndex"
      :active-key="connectedDeviceId"
      @update:model-value="cameras.selectDevice"
      label="Available cameras"
      :items="listItems"
      cards
    >
      <template #default="{ item: { device }, active }">
        <DeviceCard :device="device" :active="active" />
      </template>
      <template #actions="{ item: { device }, active }">
        <AppButton
          variant="attached"
          icon-only
          :aria-label="connectionLabel(device)"
          :disabled="!device.device_id || !device.selectionKey || connectionBusy"
          :color="active ? 'var(--hk-white)' : undefined"
          :text-color="active ? 'var(--hk-orange)' : undefined"
          :hover-color="active ? 'var(--hk-white)' : undefined"
          :hover-text-color="active ? 'var(--hk-orange)' : undefined"
          @click="handleConnection(device)"
        >
          <AppIcon :src="active ? linkSimple : linkBreak" :link-motion="active ? 'join' : 'break'" size="md" />
        </AppButton>
      </template>
    </AppSelectableList>
  </AppPanel>
  <AppDialog loading :open="!!connectionNotice" :title="connectionNotice" />
</template>
