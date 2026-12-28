<script setup>
const checked = defineModel({ type: Boolean, required: true })

defineProps({
  label: { type: String, required: true },
  disabled: Boolean,
  compact: Boolean,
  color: { type: String, default: 'var(--hk-primary)' },
  offColor: { type: String, default: 'var(--hk-toggle-off)' },
  thumbColor: { type: String, default: 'var(--hk-toggle-thumb-on)' },
})
</script>

<template>
  <label
    class="app-toggle relative inline-block shrink-0"
    :class="{ compact }"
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
  --toggle-height: var(--hk-control-height);
  --toggle-width: var(--hk-toggle-width);
  --toggle-track-height: var(--hk-toggle-track-height);
  --toggle-thumb-size: var(--hk-toggle-thumb-size);
  --toggle-thumb-inset: var(--hk-toggle-thumb-inset);
  width: var(--toggle-width);
  height: var(--toggle-height);
  border-radius: var(--hk-radius);
  transition: scale var(--hk-motion-fast) ease-out, outline-color var(--hk-motion-color);
}

.app-toggle.compact {
  --toggle-height: var(--hk-compact-control-height);
  --toggle-width: var(--hk-toggle-compact-width);
  --toggle-track-height: var(--hk-toggle-compact-track-height);
  --toggle-thumb-size: var(--hk-toggle-compact-thumb-size);
  --toggle-thumb-inset: var(--hk-toggle-compact-thumb-inset);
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
  inset: calc((var(--toggle-height) - var(--toggle-track-height)) / 2) 0;
  display: flex;
  align-items: center;
  border-radius: var(--hk-toggle-track-radius);
  background: var(--toggle-off);
  pointer-events: none;
  transition: background-color var(--hk-motion-color), box-shadow var(--hk-motion-color);
}

.track::after {
  content: '';
  margin-left: var(--toggle-thumb-inset);
  width: var(--toggle-thumb-size);
  height: var(--toggle-thumb-size);
  border-radius: var(--hk-radius);
  background: var(--hk-toggle-thumb-off);
  transition: transform var(--hk-motion-slide) ease-in-out, background-color var(--hk-motion-color);
}

input:checked + .track::after {
  transform: translateX(calc(var(--toggle-width) - var(--toggle-thumb-size) - 2 * var(--toggle-thumb-inset)));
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
