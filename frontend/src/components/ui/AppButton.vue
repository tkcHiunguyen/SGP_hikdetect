<script setup>
import AppSpinner from './AppSpinner.vue'

defineProps({
  variant: { type: String, default: 'primary' },
  color: String,
  textColor: String,
  hoverColor: String,
  hoverTextColor: String,
  focusColor: String,
  selected: Boolean,
  disabled: Boolean,
  compact: Boolean,
  iconOnly: Boolean,
  loading: Boolean,
  loadingLabel: { type: String, default: 'Loading…' },
})
const emit = defineEmits(['click'])
</script>

<template>
  <button
    type="button"
    class="app-button inline-flex min-h-[var(--hk-control-height)] items-center justify-center gap-2
           rounded-[var(--hk-radius)] px-4 py-2 text-base leading-tight font-bold select-none"
    :data-variant="variant"
    :data-size="iconOnly ? 'icon' : compact ? 'compact' : undefined"
    :style="{
      '--app-button-color': color,
      '--app-button-text': textColor,
      '--app-button-hover': hoverColor,
      '--app-button-hover-text': hoverTextColor,
      '--app-button-focus': focusColor,
    }"
    :disabled="disabled || loading"
    :aria-current="variant === 'navigation' && selected ? 'page' : undefined"
    :aria-busy="loading"
    @click="emit('click', $event)"
  >
    <template v-if="loading">
      <AppSpinner aria-hidden="true" />
      {{ loadingLabel }}
    </template>
    <slot v-else />
  </button>
</template>

<style scoped>
.app-button {
  border: 1px solid var(--app-button-color, var(--hk-primary));
  background: var(--app-button-color, var(--hk-primary));
  color: var(--app-button-text, var(--hk-on-primary));
  font-family: inherit;
  cursor: pointer;
  transition: background-color var(--hk-motion-color), border-color var(--hk-motion-color),
    color var(--hk-motion-color), outline-color var(--hk-motion-color), scale var(--hk-motion-fast) ease-out;
}

.app-button[data-variant='outline'] {
  border-width: 2px;
  background: transparent;
  color: var(--app-button-text, var(--hk-ink));
}

.app-button[data-variant='ghost'] {
  border-color: transparent;
  background: transparent;
  color: var(--app-button-text, var(--app-button-color, var(--hk-accent-ink)));
}

.app-button[data-variant='danger'] {
  border-color: var(--app-button-color, var(--hk-danger-border));
  background: transparent;
  color: var(--app-button-text, var(--hk-danger-text));
}

.app-button[data-variant='navigation'] {
  min-height: var(--hk-header-button-height);
  padding: 0 14px;
  border-color: var(--app-button-color, var(--hk-hairline));
  background: transparent;
  color: var(--app-button-text, var(--hk-header-text));
  font-size: 8.5pt;
  white-space: nowrap;
}

.app-button[data-variant='navigation'][aria-current='page']:enabled {
  background: var(--hk-primary);
  border-color: var(--hk-primary);
  color: var(--hk-black);
}

.app-button:disabled { cursor: not-allowed; opacity: .55; }
.app-button[aria-busy='true'] { cursor: wait; }
.app-button:focus-visible { outline: 2px solid var(--app-button-focus, var(--hk-accent-ink)); outline-offset: 3px; }
.app-button:enabled:active { scale: var(--hk-press-scale); }

@media (hover: hover) {
  .app-button:enabled:hover {
    background: var(--app-button-hover, var(--hk-button-hover-bg));
    color: var(--app-button-hover-text, var(--hk-primary));
  }
  .app-button[data-variant='danger']:enabled:hover { background: var(--hk-danger-hover); color: var(--hk-white); }
  .app-button[data-variant='navigation']:not([aria-current='page']):enabled:hover {
    background: var(--hk-white);
    border-color: var(--hk-primary);
    color: var(--hk-black);
  }
}

@media (max-width: 640px) {
  .app-button[data-variant='navigation'] { padding-inline: 6px; }
}

.app-button[data-size] { min-height: var(--hk-compact-control-height); padding: 0 8px; font-size: 0.875rem; }
.app-button[data-size='icon'] { width: var(--hk-compact-control-height); flex: 0 0 var(--hk-compact-control-height); padding: 0; }

.app-button[data-variant='parameter'] {
  min-height: var(--hk-parameter-height);
  padding: 0 6px;
  border-color: var(--hk-hairline);
  background: var(--hk-panel-bg);
  color: var(--hk-text);
  font-size: .6875rem;
  font-variant-numeric: tabular-nums;
  outline-offset: 1px;
}
.app-button[data-variant='parameter'][data-size='icon'] {
  width: var(--hk-parameter-height);
  flex-basis: var(--hk-parameter-height);
  padding: 0;
  font-size: .875rem;
}
.app-button[data-variant='parameter']:enabled:is(:hover, :focus-visible) {
  border-color: var(--hk-primary);
  background: var(--hk-selected);
  color: var(--hk-ink);
}
.app-button[data-variant='parameter']:enabled:active { background: var(--hk-green-light); color: var(--hk-black); }

.app-button[data-variant='attached'] {
  flex-basis: var(--hk-list-card-size);
  align-self: stretch;
  border: 0;
  border-radius: 0 calc(var(--hk-card-radius) - 1px) calc(var(--hk-card-radius) - 1px) 0;
  outline-offset: -4px;
  outline-color: var(--hk-black);
  color: var(--app-button-text, var(--hk-black));
}

@media (hover: hover) {
  :hover > .app-button[data-variant='attached']:enabled {
    background: var(--app-button-color, var(--hk-primary));
    color: var(--app-button-hover-text, var(--hk-white));
  }
}
</style>
