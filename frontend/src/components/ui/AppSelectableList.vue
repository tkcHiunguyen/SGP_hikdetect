<script setup>
import { useId } from 'vue'

defineProps({
  label: { type: String, required: true },
  items: { type: Array, required: true },
  cards: Boolean,
  activeKey: { type: [String, Number], default: null },
})

const selected = defineModel({ type: [String, Number], required: true })
const groupName = useId()
</script>

<template>
  <fieldset class="m-0 min-w-0 border-0 p-0">
    <legend class="sr-only">{{ label }}</legend>
    <ul class="m-0 grid list-none p-0" :class="cards ? 'list-cards gap-2' : 'gap-1'" role="list">
      <li
        v-for="item in items"
        :key="item.key ?? item.id"
        class="list-row flex min-w-0 border border-solid border-[var(--hk-hairline)]"
        :class="cards ? 'select-none' : 'items-center gap-1 rounded-[var(--hk-radius)] pr-1'"
        :data-selected="selected === item.id"
        :data-active="activeKey !== null && activeKey === item.key"
      >
        <label class="flex min-w-0 flex-1 cursor-pointer items-center gap-2" :class="cards ? 'py-1.5 pr-2 pl-3' : 'p-2'">
          <input v-model="selected" class="sr-only" type="radio" :name="groupName" :value="item.id" />
          <slot :item="item" :active="activeKey !== null && activeKey === item.key">{{ item.label }}</slot>
        </label>
        <slot name="actions" :item="item" :active="activeKey !== null && activeKey === item.key" />
      </li>
    </ul>
  </fieldset>
</template>

<style scoped>
.list-row[data-selected='true'] { background: var(--hk-selected); }
.list-row:has(label > input:focus-visible) { outline: 2px solid var(--hk-accent-ink); outline-offset: -2px; }

.list-cards .list-row {
  min-height: var(--hk-list-card-size);
  border-radius: var(--hk-card-radius);
  background-color: var(--hk-page-bg);
  color: var(--hk-ink);
  font-size: var(--hk-font-size-panel-title);
  line-height: 1.3;
  transition: background-color var(--hk-motion-fast), color var(--hk-motion-fast), border-color var(--hk-motion-fast);
}

.list-cards .list-row[data-selected='true'] { border-color: var(--hk-primary); }
.list-cards .list-row[data-active='true'] {
  border-color: var(--hk-white);
  background-color: var(--hk-primary);
  color: var(--hk-black);
  outline-color: var(--hk-black);
}

@media (hover: hover) {
  .list-cards .list-row:hover {
    background-color: var(--hk-white);
    color: var(--hk-black);
  }
  .list-cards .list-row[data-active='true']:hover {
    background-color: var(--hk-green-light);
  }
}
</style>
