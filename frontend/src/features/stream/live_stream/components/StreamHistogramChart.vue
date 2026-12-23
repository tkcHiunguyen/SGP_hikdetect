<script setup>
import { computed, ref, useId, watch } from 'vue'

const props = defineProps({ bins: { type: Array, required: true } })
const fillId = useId()
const LEVELS = [0, 32, 64, 96, 128, 160, 192, 224, 255]
const SCALE_DOWN_DELAY_MS = 1000
const Y_INTERVALS = 4
const TARGET_PEAK_RATIO = .9
const SCALE_SHRINK_RATIO = .5

// Leave 10% headroom and round each Y interval up to two significant digits.
function calculateStep(peak) {
  const interval = Math.max(1, Math.floor(peak / TARGET_PEAK_RATIO) / Y_INTERVALS)
  const unit = Math.max(1, 10 ** (Math.floor(Math.log10(interval)) - 1))
  return Math.ceil(interval / unit) * unit
}

// Show histogram expands immediately and resets when the preview is cleared.
const peak = computed(() => Math.max(0, ...props.bins))
const step = ref(1)
const yMax = computed(() => step.value * Y_INTERVALS)
watch(peak, value => {
  if (!value || value > yMax.value) step.value = calculateStep(value)
}, { immediate: true })

// Only a sustained drop below half scale should shrink the axis.
watch(() => peak.value > 0 && peak.value < yMax.value * SCALE_SHRINK_RATIO, (low, _, onCleanup) => {
  if (!low) return
  const timer = setTimeout(() => { step.value = calculateStep(peak.value) }, SCALE_DOWN_DELAY_MS)
  onCleanup(() => clearTimeout(timer))
})
</script>

<template>
  <figure class="histogram m-0 flex h-full min-h-36 flex-col gap-4 text-xs tabular-nums">
    <figcaption class="flex items-center gap-2">
      <i class="size-2.5 rounded-xs bg-[var(--hk-primary)]" aria-hidden="true" />
      <b class="text-[color:var(--hk-text)]">Gray8</b>
      <span class="pixel-count pl-2">Pixel count</span>
    </figcaption>
    <div class="relative mr-3 mb-8 ml-16 flex-1" role="img" :aria-label="`Gray8 histogram from 0 to 255, ${bins.length} bins`">
      <div
        v-for="(_, tick) in Y_INTERVALS + 1" :key="tick"
        class="grid-line absolute inset-x-0" :style="{ bottom: tick / Y_INTERVALS * 100 + '%' }"
      >
        <span class="absolute right-full -translate-y-1/2 pr-2">{{ (tick * step).toLocaleString('en-US') }}</span>
      </div>
      <svg
        v-if="bins.length"
        class="absolute inset-0 size-full" preserveAspectRatio="none"
        :viewBox="`0 0 ${bins.length} ${yMax}`" aria-hidden="true"
      >
        <defs>
          <linearGradient :id="fillId" x2="0" y2="100%" gradientUnits="userSpaceOnUse">
            <stop stop-color="var(--hk-green-light)" />
            <stop offset="1" stop-color="var(--hk-primary)" stop-opacity=".48" />
          </linearGradient>
        </defs>
        <g :fill="`url(#${fillId})`" shape-rendering="crispEdges">
          <rect
            v-for="(count, index) in bins" :key="index"
            :x="index" :y="yMax - count" width="1" :height="count"
          />
        </g>
      </svg>
      <div class="gray-scale absolute inset-x-0 top-full mt-1 h-1.5 rounded-xs" />
      <span
        v-for="level in LEVELS" :key="level"
        class="absolute top-full mt-3.5 -translate-x-1/2" :style="{ left: level / 255 * 100 + '%' }"
      >{{ level }}</span>
    </div>
  </figure>
</template>

<style scoped>
.histogram { color: var(--hk-text-muted); }
.pixel-count { border-inline-start: 1px solid var(--hk-hairline); }
.grid-line { border-top: 1px dashed var(--hk-hairline); }
.grid-line:first-child { border-color: var(--hk-text-muted); border-top-style: solid; }
.gray-scale { background: linear-gradient(to right, var(--hk-black), var(--hk-white)); }
</style>
