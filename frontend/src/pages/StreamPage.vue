<script setup>
import StreamSources from '@/features/stream/device_management/StreamSources.vue'
import StreamDisplay from '@/features/stream/live_stream/StreamDisplay.vue'
import StreamControl from '@/features/stream/camera_settings/StreamControl.vue'
</script>

<template>
  <section
    class="grid min-h-0 min-w-0 grid-cols-[auto_minmax(0,1fr)_fit-content(40%)] grid-rows-[minmax(0,1fr)] gap-2 p-2"
    aria-label="Stream"
  >
    <StreamSources />
    <StreamDisplay />
    <StreamControl />
  </section>
</template>
