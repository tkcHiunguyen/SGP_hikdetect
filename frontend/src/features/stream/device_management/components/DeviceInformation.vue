<script setup>
import { computed } from 'vue'
import AppKeyValueList from '@/components/ui/AppKeyValueList.vue'
import AppPanel from '@/components/ui/AppPanel.vue'
import { useCameraStore } from '@/stores/cameraStore.js'

const cameras = useCameraStore()
// Device Information follows the selected row, which can differ from the connected camera.
const DEVICE_FIELDS = {
  device_user: 'Device user',
  mac_address: 'MAC Address',
  ip: 'IP Address',
  transport: 'Transport',
  subnet_mask: 'Subnet Mask',
  gateway: 'Gateway',
  manufacturer: 'Manufacturer',
  model: 'Model',
  serial: 'Serial Number',
  version: 'Version',
  occupy_user: 'Occupy User',
}

const deviceInformation = computed(() => Object.entries(DEVICE_FIELDS).map(([field, label]) => {
  const value = cameras.selectedDevice?.[field]
  return { label, value: typeof value === 'string' && value.trim() ? value : '--' }
}))
</script>

<template>
  <AppPanel title="Device Information">
    <AppKeyValueList :items="deviceInformation" inline selectable />
  </AppPanel>
</template>
