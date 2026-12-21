<script setup>
const checked = defineModel({ type: Boolean, required: true })

defineProps({
  label: { type: String, required: true },
  disabled: Boolean,
  color: { type: String, default: 'var(--hk-primary)' },
  offColor: { type: String, default: 'var(--hk-toggle-off)' },
  thumbColor: { type: String, default: 'var(--hk-toggle-thumb-on)' },
})
</script>

<template>
  <label
    class="app-toggle relative inline-block h-[var(--hk-control-height)] w-[var(--hk-toggle-width)] shrink-0"
    :style="{ '--toggle-on': color, '--toggle-off': offColor, '--toggle-thumb': thumbColor }"
  >
    <input
      v-model="checked"
      type="checkbox"
      role="switch"
      :aria-label="label"
      :disabled="disabled"
      @keydown.enter.prevent="$event.currentTarget.click()"
    />
    <span class="track" aria-hidden="true" />
  </label>
</template>

<style scoped>
.app-toggle {
  border-radius: var(--hk-radius);
  transition: scale var(--hk-motion-fast) ease-out, outline-color var(--hk-motion-color);
}

input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  margin: 0;
  opacity: 0;
  cursor: pointer;
}

.track {
  position: absolute;
  inset: calc((var(--hk-control-height) - var(--hk-toggle-track-height)) / 2) 0;
  display: flex;
  align-items: center;
  border-radius: var(--hk-toggle-track-radius);
  background: var(--toggle-off);
  pointer-events: none;
  transition: background-color var(--hk-motion-color), box-shadow var(--hk-motion-color);
}

.track::after {
  content: '';
  margin-left: var(--hk-toggle-thumb-inset);
  width: var(--hk-toggle-thumb-size);
  height: var(--hk-toggle-thumb-size);
  border-radius: var(--hk-radius);
  background: var(--hk-toggle-thumb-off);
  transition: transform var(--hk-motion-slide) ease-in-out, background-color var(--hk-motion-color);
}

input:checked + .track::after {
  transform: translateX(calc(var(--hk-toggle-width) - var(--hk-toggle-thumb-size) - 2 * var(--hk-toggle-thumb-inset)));
}
input:enabled:checked + .track { background: var(--toggle-on); }
input:enabled:checked + .track::after { background: var(--toggle-thumb); }
input:disabled { cursor: not-allowed; }
input:disabled + .track,
input:disabled + .track::after { transition: background-color var(--hk-motion-color); }
.app-toggle:has(input:focus-visible) { outline: 2px solid var(--hk-accent-ink); outline-offset: 2px; }
.app-toggle:has(input:enabled:active) { scale: var(--hk-press-scale); }

@media (hover: hover) {
  input:enabled:hover + .track { box-shadow: 0 0 0 1px var(--hk-accent-ink); }
  input:enabled:hover + .track::after { background: var(--hk-white); }
}
</style>
