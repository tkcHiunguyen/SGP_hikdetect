<script setup>
import { ref } from 'vue'
import AppPanel from '@/components/ui/AppPanel.vue'
import StreamDisplayHeader from './components/StreamDisplayHeader.vue'
import StreamDisplayToolbar from './components/StreamDisplayToolbar.vue'
import StreamDisplayViewport from './components/StreamDisplayViewport.vue'

const hidden = ref(false)
const frameInfo = ref(null)
</script>

<template>
  <AppPanel aria-labelledby="stream-display-title">
    <div class="grid h-full min-h-0 min-w-0 grid-rows-[auto_auto_minmax(0,1fr)] gap-2">
      <StreamDisplayHeader :frame-info="frameInfo" />
      <StreamDisplayToolbar v-model:hidden="hidden" />
      <StreamDisplayViewport :hidden="hidden" @frame="frameInfo = $event" />
    </div>
  </AppPanel>
</template>
