<script setup>
import { computed } from 'vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppNumberInput from '@/components/ui/AppNumberInput.vue'
import AppToggle from '@/components/ui/AppToggle.vue'
import { DEFAULT_PAPER_CHECK_CONFIG } from '@/services/detection/detectionApi.js'

const props = defineProps({
  disabled: Boolean,
})

const config = defineModel({ type: Object, required: true })

const acceptRatioPercent = computed(() => Number((config.value.paperAcceptRatio * 100).toFixed(1)))
const resizeScalePercent = computed(() => Number((config.value.paperResizeScale * 100).toFixed(1)))

const isDefaultParams = computed(() => (
  config.value.paperBrightnessTolerance === DEFAULT_PAPER_CHECK_CONFIG.paperBrightnessTolerance
  && config.value.paperAcceptRatio === DEFAULT_PAPER_CHECK_CONFIG.paperAcceptRatio
  && config.value.paperResizeScale === DEFAULT_PAPER_CHECK_CONFIG.paperResizeScale
  && config.value.paperConfirmFrames === DEFAULT_PAPER_CHECK_CONFIG.paperConfirmFrames
  && config.value.paperReleaseFrames === DEFAULT_PAPER_CHECK_CONFIG.paperReleaseFrames
  && config.value.paperFlattenEnabled === DEFAULT_PAPER_CHECK_CONFIG.paperFlattenEnabled
))

function updateField(key, value) {
  config.value = { ...config.value, [key]: value }
}

function handleBrightnessTolerance(value) {
  updateField('paperBrightnessTolerance', value)
}

function handleAcceptRatioPercent(value) {
  const ratio = Math.max(0.01, Math.min(1, Number((value / 100).toFixed(3))))
  updateField('paperAcceptRatio', ratio)
}

function handleResizeScalePercent(value) {
  const scale = Math.max(0.01, Math.min(1, Number((value / 100).toFixed(3))))
  updateField('paperResizeScale', scale)
}

function handleConfirmFrames(value) {
  updateField('paperConfirmFrames', Math.max(1, Math.round(value)))
}

function handleReleaseFrames(value) {
  updateField('paperReleaseFrames', Math.max(1, Math.round(value)))
}

function handleFlattenToggle(value) {
  updateField('paperFlattenEnabled', Boolean(value))
}

function handleResetDefaults() {
  config.value = {
    ...DEFAULT_PAPER_CHECK_CONFIG,
    paperCheckEnabled: config.value.paperCheckEnabled,
  }
}
</script>

<template>
  <section
    class="paper-params-card flex flex-col gap-3 rounded-[var(--hk-radius)] p-3"
    :data-disabled="props.disabled || undefined"
  >
    <header class="flex items-center justify-between gap-2">
      <div class="flex items-center gap-2">
        <h4 class="m-0 text-xs font-bold tracking-wide text-[color:var(--hk-text)] uppercase select-none">
          Paper Check
        </h4>
        <span
          class="section-state inline-flex items-center rounded-[3px] px-1.5 py-0.5
                 text-[0.6875rem] leading-none font-bold tracking-wider uppercase select-none"
          :data-enabled="config.paperCheckEnabled || undefined"
        >
          {{ config.paperCheckEnabled ? 'ON' : 'OFF' }}
        </span>
      </div>
      <AppButton
        variant="outline"
        compact
        :disabled="props.disabled || isDefaultParams"
        color="var(--hk-hairline)"
        text-color="var(--hk-text)"
        hover-color="var(--hk-white)"
        hover-text-color="var(--hk-black)"
        @click="handleResetDefaults"
      >
        Reset
      </AppButton>
    </header>

    <div class="grid grid-cols-2 gap-x-5 gap-y-2.5 text-xs">
      <div class="param-row grid grid-cols-[minmax(0,1fr)_9.5rem] items-center gap-2 pb-2">
        <span class="font-semibold text-[color:var(--hk-text)] select-none">Brightness Tolerance</span>
        <AppNumberInput
          label="Brightness Tolerance"
          compact
          live
          unit="gray"
          :model-value="config.paperBrightnessTolerance"
          :min="0"
          :max="255"
          :step="null"
          :increment="1"
          :precision="1"
          :disabled="props.disabled"
          @update:model-value="handleBrightnessTolerance"
        />
      </div>

      <div class="param-row grid grid-cols-[minmax(0,1fr)_9.5rem] items-center gap-2 pb-2">
        <span class="font-semibold text-[color:var(--hk-text)] select-none">Accept Ratio</span>
        <AppNumberInput
          label="Accept Ratio"
          compact
          live
          unit="%"
          :model-value="acceptRatioPercent"
          :min="1"
          :max="100"
          :step="null"
          :increment="1"
          :precision="1"
          :disabled="props.disabled"
          @update:model-value="handleAcceptRatioPercent"
        />
      </div>

      <div class="param-row grid grid-cols-[minmax(0,1fr)_9.5rem] items-center gap-2 pb-2">
        <span class="font-semibold text-[color:var(--hk-text)] select-none">Resize Scale</span>
        <AppNumberInput
          label="Resize Scale"
          compact
          live
          unit="%"
          :model-value="resizeScalePercent"
          :min="1"
          :max="100"
          :step="null"
          :increment="5"
          :precision="1"
          :disabled="props.disabled"
          @update:model-value="handleResizeScalePercent"
        />
      </div>

      <div class="param-row grid grid-cols-[minmax(0,1fr)_9.5rem] items-center gap-2 pb-2">
        <span class="font-semibold text-[color:var(--hk-text)] select-none">Confirm Frames</span>
        <AppNumberInput
          label="Confirm Frames"
          compact
          live
          unit="fr"
          :model-value="config.paperConfirmFrames"
          :min="1"
          :max="1000"
          :step="1"
          :disabled="props.disabled"
          @update:model-value="handleConfirmFrames"
        />
      </div>

      <div class="param-row grid grid-cols-[minmax(0,1fr)_9.5rem] items-center gap-2 pb-2">
        <span class="font-semibold text-[color:var(--hk-text)] select-none">Release Frames</span>
        <AppNumberInput
          label="Release Frames"
          compact
          live
          unit="fr"
          :model-value="config.paperReleaseFrames"
          :min="1"
          :max="1000"
          :step="1"
          :disabled="props.disabled"
          @update:model-value="handleReleaseFrames"
        />
      </div>

      <div class="param-row flex items-center justify-between gap-2 pb-2">
        <div class="flex items-center gap-2">
          <span class="font-semibold text-[color:var(--hk-text)] select-none">Flatten Illumination</span>
          <span
            class="flatten-state inline-flex items-center rounded-[3px] px-1.5 py-0.5
                   text-[0.6875rem] leading-none font-bold tracking-wider uppercase select-none"
            :data-enabled="config.paperFlattenEnabled || undefined"
          >
            {{ config.paperFlattenEnabled ? 'ON' : 'OFF' }}
          </span>
        </div>
        <AppToggle
          label="Flatten Illumination"
          compact
          :model-value="config.paperFlattenEnabled"
          :disabled="props.disabled"
          thumb-color="var(--hk-white)"
          @update:model-value="handleFlattenToggle"
        />
      </div>
    </div>
  </section>
</template>

<style scoped>
.paper-params-card {
  border: 1px solid var(--hk-hairline);
  background: var(--hk-panel-bg);
  transition: opacity var(--hk-motion-color);
}

.paper-params-card[data-disabled] {
  opacity: .55;
}

.param-row {
  border-block-end: 1px solid var(--hk-hairline);
}

.section-state {
  border: 1px solid var(--hk-danger-solid);
  background: var(--hk-danger-solid);
  color: var(--hk-white);
}

.section-state[data-enabled] {
  border-color: var(--hk-primary);
  background: var(--hk-primary);
  color: var(--hk-white);
}

.flatten-state {
  border: 1px solid var(--hk-hairline);
  background: var(--hk-viewport-bg);
  color: var(--hk-text-muted);
}

.flatten-state[data-enabled] {
  border-color: var(--hk-primary);
  background: var(--hk-primary);
  color: var(--hk-white);
}
</style>
