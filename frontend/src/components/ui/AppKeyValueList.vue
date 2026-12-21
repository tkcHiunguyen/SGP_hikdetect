<script setup>
import { useId } from 'vue'

defineProps({
  items: { type: Array, required: true },
  cards: Boolean,
  inline: Boolean,
  selectable: Boolean,
})

const selected = defineModel('selected', { type: [String, Number] })
const groupName = useId()
</script>

<template>
  <dl class="m-0 grid gap-2" :class="{ 'value-cards': cards, 'inline-values': inline, 'selectable-values': selectable }">
    <div v-for="(item, index) in items" :key="item.id ?? item.label" class="value-row min-w-0">
      <dt class="text-xs text-[color:var(--hk-text-muted)]">
        <label v-if="selectable">
          <input
            v-model="selected"
            type="radio"
            class="sr-only"
            :name="groupName"
            :value="item.id ?? item.label"
            :aria-describedby="`${groupName}-value-${index}`"
          />
          {{ item.label }}
        </label>
        <template v-else>{{ item.label }}</template>
      </dt>
      <dd
        :id="selectable ? `${groupName}-value-${index}` : undefined"
        class="m-0 break-all font-semibold tabular-nums"
        :class="inline ? 'text-xs' : 'text-sm'"
      >
        {{ item.value ?? '—' }}
      </dd>
    </div>
  </dl>
</template>

<style scoped>
.inline-values { row-gap: .5625rem; }

.inline-values .value-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: .5rem;
}

.inline-values dd { min-inline-size: 0; text-align: end; }

.selectable-values { user-select: none; }

.selectable-values .value-row {
  position: relative;
  transition: background-color var(--hk-motion-fast) ease-out;
}

.selectable-values label::after {
  content: '';
  position: absolute;
  inset: 0;
  cursor: pointer;
}

@media (hover: hover) {
  .selectable-values .value-row:hover {
    background-color: color-mix(in srgb, var(--hk-panel-bg), var(--hk-text) 12%);
  }
}

.selectable-values .value-row:has(input:checked) {
  background-color: var(--hk-selected);
  box-shadow: inset 0 -1px var(--hk-accent-ink);
}

.selectable-values .value-row:has(input:focus-visible) {
  outline: 1px solid var(--hk-accent-ink);
  outline-offset: -1px;
}

.value-cards { grid-template-columns: repeat(auto-fit, minmax(5rem, 1fr)); }
.value-cards .value-row {
  padding: .375rem .5rem;
  border: 1px solid var(--hk-hairline);
  border-radius: var(--hk-radius);
}
</style>
