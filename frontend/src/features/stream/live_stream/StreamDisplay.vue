<script setup>
import { ref } from 'vue'
import AppPanel from '@/components/ui/AppPanel.vue'
import StreamDisplayMetrics from './components/StreamDisplayMetrics.vue'
import StreamDisplayToolbar from './components/StreamDisplayToolbar.vue'
import StreamDisplayViewport from './components/StreamDisplayViewport.vue'

const hidden = ref(false)
const frameInfo = ref(null)
</script>

<template>
  <AppPanel title="Live View" title-tag="h2" title-id="stream-display-title" wrap-header>
    <template #actions>
      <StreamDisplayMetrics :frame-info="frameInfo" />
    </template>
    <div class="grid h-full min-h-0 min-w-0 grid-rows-[auto_minmax(0,1fr)] gap-2">
      <StreamDisplayToolbar v-model:hidden="hidden" />
      <StreamDisplayViewport :hidden="hidden" @frame="frameInfo = $event" />
    </div>
  </AppPanel>
</template>
