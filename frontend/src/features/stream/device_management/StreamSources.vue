<script setup>
import caretDoubleLeft from '@/assets/icons/phosphor/caret-double-left.svg'
import AppSidebar from '@/components/ui/AppSidebar.vue'
import { useStreamStore } from '@/stores/streamStore.js'
import DeviceInformation from './components/DeviceInformation.vue'
import DeviceList from './components/DeviceList.vue'

const stream = useStreamStore()
</script>

<template>
  <AppSidebar
    v-model:width="stream.sourcesWidth"
    v-model:collapsed="stream.sourcesCollapsed"
    title="Sources"
    :toggle-icon="caretDoubleLeft"
    resizable
    :min-width="200"
  >
    <DeviceList />
    <DeviceInformation />
  </AppSidebar>
</template>
