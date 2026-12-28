<script setup>
import caretDoubleLeft from '@/assets/icons/phosphor/caret-double-left.svg'
import AppSidebar from '@/components/ui/AppSidebar.vue'
import { useStreamStore } from '@/stores/streamStore.js'
import AutoExposure from './components/AutoExposure.vue'
import CameraDevice from './components/CameraDevice.vue'
import ImageQuality from './components/ImageQuality.vue'
import CameraRoi from './components/CameraRoi.vue'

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
    <ImageQuality />
    <AutoExposure />
    <CameraRoi />
  </AppSidebar>
</template>
