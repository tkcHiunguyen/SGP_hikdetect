<script setup>
import { computed } from 'vue'
import { useNumberStep } from './useNumberStep.js'

const value = defineModel({ type: Number, required: true })
const emit = defineEmits(['commit'])

const props = defineProps({
  label: { type: String, required: true },
  min: { type: Number, default: 0 },
  max: { type: Number, default: 100 },
  step: { type: Number, default: 1 },
  increment: { type: Number, default: 1 },
  disabled: Boolean,
  grayscale: Boolean,
})

const { handleKeydown } = useNumberStep(value, props)
let arrowCommit = false

// Track continuous arrow edits so blur commits if focus leaves before keyup.
function handleCommit() {
  arrowCommit = false
  emit('commit')
}

function handleArrowKeydown(event) {
  const before = value.value
  handleKeydown(event)
  if (event.defaultPrevented && value.value !== before) arrowCommit = true
}

function handleArrowCommit() {
  if (arrowCommit) handleCommit()
}

// Chromium serializes range values to 15 significant digits. Match its limits at both ends.
const rangeMin = computed(() => Number(props.min.toPrecision(15)))
const rangeMax = computed(() => Number(props.max.toPrecision(15)))

// Keep the filled track aligned with the thumb when the value changes by keyboard or preset.
const fill = computed(() => {
  const span = props.max - props.min
  return span > 0 ? Math.max(0, Math.min(1, (value.value - props.min) / span)) * 100 + '%' : '0%'
})

// Snap pointer edits on continuous ranges without moving the reported value or either endpoint.
function handleInput(event) {
  const slider = event.currentTarget
  const next = slider.valueAsNumber
  if (props.step == null && next > rangeMin.value && next < rangeMax.value) {
    slider.valueAsNumber = Number((Math.round(next / props.increment) * props.increment).toPrecision(15))
  }
  value.value = slider.valueAsNumber === rangeMin.value ? props.min
    : slider.valueAsNumber === rangeMax.value ? props.max : slider.valueAsNumber
}
</script>

<template>
  <input
    class="app-slider m-0 block w-full min-w-0 cursor-pointer disabled:cursor-not-allowed"
    :style="{ '--app-slider-fill': fill }"
    :data-grayscale="grayscale || undefined"
    type="range"
    :aria-label="label"
    :min="rangeMin"
    :max="rangeMax"
    :step="step ?? 'any'"
    :value="value"
    :disabled="disabled"
    @input="handleInput"
    @change="handleCommit"
    @keydown="handleArrowKeydown"
    @keyup.left.right.up.down="handleArrowCommit"
    @blur="handleArrowCommit"
  />
</template>

<style scoped>
.app-slider {
  appearance: none;
  height: var(--hk-parameter-height);
  color: var(--hk-accent-ink);
  background: linear-gradient(to right, currentColor var(--app-slider-fill), var(--hk-hairline) var(--app-slider-fill))
              center / calc(100% - 8px) 2px no-repeat;
}

.app-slider:focus-visible { outline: 2px solid currentColor; outline-offset: 1px; }
.app-slider:enabled:hover { color: var(--hk-primary); }
.app-slider:enabled:active { --thumb-scale: 1.16; --thumb-shadow: 0 0 0 3px var(--hk-selected); }
.app-slider:disabled { color: var(--hk-text-muted); opacity: .55; }

.app-slider[data-grayscale] {
  background: linear-gradient(to right, var(--hk-black), var(--hk-white))
              center / calc(100% - 8px) 6px no-repeat;
}

.app-slider::-webkit-slider-thumb {
  appearance: none;
  width: 8px;
  height: 14px;
  background: currentColor;
  scale: var(--thumb-scale, 1);
  box-shadow: var(--thumb-shadow, none);
  transition: box-shadow var(--hk-motion-fast), scale var(--hk-motion-fast) var(--hk-motion-ease-out);
}

.app-slider::-moz-range-thumb {
  width: 8px;
  height: 14px;
  border: 0;
  border-radius: 0;
  background: currentColor;
  scale: var(--thumb-scale, 1);
  box-shadow: var(--thumb-shadow, none);
  transition: box-shadow var(--hk-motion-fast), scale var(--hk-motion-fast) var(--hk-motion-ease-out);
}
</style>
