<script setup>
import { computed } from 'vue'

const props = defineProps({ frameInfo: Object })

// Live View header readings. Keep zero values visible when other metrics are missing.
function displayMetric(value) {
  return Number.isFinite(value) ? Number(value.toFixed(2)) : '--'
}

const displayMetrics = computed(() => {
  const frame = props.frameInfo
  return [
    { label: 'FPS', value: displayMetric(frame?.fps) },
    { label: 'FRAME', value: frame?.frame_index ?? '--' },
    { label: 'EXPOSURE', value: displayMetric(frame?.exposure_us), unit: 'us' },
    { label: 'GAIN', value: displayMetric(frame?.gain_db), unit: 'dB' },
    { label: 'BANDWIDTH', value: frame?.bandwidth_mbps?.toFixed(1) ?? '--', unit: 'Mbps' },
    { label: 'SIZE', value: frame ? frame.width + ' x ' + frame.height : '-- x --' },
  ]
})
</script>

<template>
  <div class="stream-display-metrics flex min-w-0 flex-1 flex-wrap justify-end gap-2" aria-label="Stream metrics">
    <div v-for="metric in displayMetrics" :key="metric.label" class="stream-display-metric">
      <span>{{ metric.label }}</span>
      <strong>{{ metric.value }}<small v-if="metric.unit">&nbsp;{{ metric.unit }}</small></strong>
    </div>
  </div>
</template>

<style scoped>
.stream-display-metric {
  display: inline-flex;
  min-height: var(--hk-compact-control-height);
  align-items: center;
  gap: .5rem;
  border: 1px solid var(--hk-hairline);
  border-radius: var(--hk-radius);
  padding: 0 .625rem;
  color: var(--hk-text);
  font-size: .6875rem;
  font-weight: 700;
  line-height: 1;
  white-space: nowrap;
  cursor: default;
  user-select: none;
  background: linear-gradient(90deg, var(--hk-primary), var(--hk-green-light)) left center / 0% 100% no-repeat;
  transition: background-size var(--hk-motion-slide) var(--hk-motion-ease-out),
              border-color var(--hk-motion-fast), color var(--hk-motion-fast);
}

@media (hover: hover) {
  .stream-display-metric:hover {
    background-size: 100% 100%;
    border-color: var(--hk-green-light);
    color: var(--hk-black);
  }
}

.stream-display-metric strong { font-weight: inherit; }
.stream-display-metric small { font-size: .9em; }
</style>
