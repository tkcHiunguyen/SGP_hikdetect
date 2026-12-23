<script setup>
import caretDoubleLeft from '@/assets/icons/phosphor/caret-double-left.svg'
import AppPanel from '@/components/ui/AppPanel.vue'
import AppSidebar from '@/components/ui/AppSidebar.vue'
import { useStreamStore } from '@/stores/streamStore.js'
import CameraDevice from './components/CameraDevice.vue'

const stream = useStreamStore()
</script>

<template>
  <AppSidebar
    v-model:width="stream.controlWidth"
    v-model:collapsed="stream.controlCollapsed"
    title="Control"
    :toggle-icon="caretDoubleLeft"
    side="right"
    resizable
    :min-width="200"
  >
    <CameraDevice />
    <AppPanel title="Image Quality" />
    <AppPanel title="Auto Exposure" />
    <AppPanel title="ROI" />
  </AppSidebar>
</template>
