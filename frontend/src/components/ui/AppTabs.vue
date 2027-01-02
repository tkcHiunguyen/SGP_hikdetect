<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, useId, useTemplateRef, watch } from 'vue'
import AppIcon from './AppIcon.vue'

const props = defineProps({
  tabs: { type: Array, required: true },
  label: { type: String, default: 'Tabs' },
})
const activeId = defineModel({ type: String, default: '' })

const baseId = useId()
const tablist = useTemplateRef('tablist')
const buttonMap = new Map()
const direction = ref('none')
const justSelectedId = ref(null)
const pillStyle = ref({ opacity: '0', width: '0px', transform: 'translate3d(0, 0, 0)' })
const pillAnimated = ref(false)
let resizeObserver = null
let kickTimer = null

const selectedId = computed(() => {
  if (props.tabs.some(tab => tab.id === activeId.value)) return activeId.value
  return props.tabs.find(tab => !tab.disabled)?.id ?? props.tabs[0]?.id ?? ''
})

function tabElementId(id) {
  return `${baseId}-tab-${id}`
}

function setTabRef(id, element) {
  if (element) buttonMap.set(id, element)
  else buttonMap.delete(id)
}

function syncPill(animate = false) {
  const activeButton = buttonMap.get(selectedId.value)
  if (!activeButton || activeButton.offsetWidth <= 0) return
  pillAnimated.value = animate
  pillStyle.value = {
    opacity: '1',
    width: `${activeButton.offsetWidth}px`,
    transform: `translate3d(${activeButton.offsetLeft}px, 0, 0)`,
  }
}

function selectTab(nextId, { focus = false } = {}) {
  const target = props.tabs.find(tab => tab.id === nextId)
  if (!target || target.disabled || target.id === selectedId.value) return
  const prevIndex = props.tabs.findIndex(tab => tab.id === selectedId.value)
  const nextIndex = props.tabs.findIndex(tab => tab.id === nextId)
  direction.value = nextIndex >= prevIndex ? 'right' : 'left'
  pillAnimated.value = true
  activeId.value = nextId

  clearTimeout(kickTimer)
  justSelectedId.value = nextId
  kickTimer = setTimeout(() => { justSelectedId.value = null }, 420)

  nextTick(() => {
    syncPill(true)
    const button = buttonMap.get(nextId)
    button?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
    if (focus) button?.focus()
  })
}

function handleSelect(id) {
  selectTab(id)
}

function handleKeydown(event, currentId) {
  const enabledTabs = props.tabs.filter(tab => !tab.disabled)
  const currentIndex = enabledTabs.findIndex(tab => tab.id === currentId)
  if (currentIndex === -1) return
  let nextIndex = null
  if (event.key === 'ArrowRight') nextIndex = (currentIndex + 1) % enabledTabs.length
  else if (event.key === 'ArrowLeft') nextIndex = (currentIndex - 1 + enabledTabs.length) % enabledTabs.length
  else if (event.key === 'Home') nextIndex = 0
  else if (event.key === 'End') nextIndex = enabledTabs.length - 1
  if (nextIndex === null) return
  event.preventDefault()
  selectTab(enabledTabs[nextIndex].id, { focus: true })
}

watch(selectedId, () => {
  nextTick(() => syncPill(pillAnimated.value))
})

watch(() => props.tabs.map(tab => tab.id).join('|'), () => {
  nextTick(() => syncPill(false))
})

onMounted(() => {
  nextTick(() => syncPill(false))
  if (typeof ResizeObserver !== 'undefined' && tablist.value) {
    resizeObserver = new ResizeObserver(() => syncPill(false))
    resizeObserver.observe(tablist.value)
  }
})

onUnmounted(() => {
  clearTimeout(kickTimer)
  resizeObserver?.disconnect()
  buttonMap.clear()
})
</script>

<template>
  <div class="app-tabs flex min-h-0 flex-1 flex-col gap-3">
    <div class="tabs-rail-wrap shrink-0 overflow-x-auto">
      <div
        ref="tablist"
        class="tabs-rail relative inline-flex min-w-full items-center gap-1 rounded-[var(--hk-radius)] p-1"
        role="tablist"
        :aria-label="label"
      >
        <span
          class="tabs-pill pointer-events-none absolute top-1 bottom-1 left-0 rounded-[3px]"
          :data-animated="pillAnimated || undefined"
          :style="pillStyle"
          aria-hidden="true"
        />
        <button
          v-for="tab in tabs"
          :id="tabElementId(tab.id)"
          :key="tab.id"
          :ref="el => setTabRef(tab.id, el)"
          type="button"
          role="tab"
          class="tabs-button relative z-[2] inline-flex flex-1 items-center justify-center gap-1.5
                 overflow-hidden rounded-[3px] px-3 py-2 text-[0.8125rem] leading-tight font-bold
                 whitespace-nowrap select-none"
          :aria-selected="String(tab.id === selectedId)"
          :tabindex="tab.id === selectedId ? 0 : -1"
          :disabled="tab.disabled"
          :data-kicking="justSelectedId === tab.id || undefined"
          @click="handleSelect(tab.id)"
          @keydown="handleKeydown($event, tab.id)"
        >
          <AppIcon
            v-if="tab.icon"
            class="tabs-icon shrink-0"
            :src="tab.icon"
            :hover-motion="tab.hoverMotion ?? 'pop'"
            size="sm"
          />
          <span>{{ tab.label }}</span>
        </button>
      </div>
    </div>

    <div
      v-if="$slots.default"
      role="tabpanel"
      class="tabs-panel min-h-0 flex-1"
      :aria-labelledby="selectedId ? tabElementId(selectedId) : undefined"
    >
      <div
        :key="selectedId"
        class="tabs-panel-inner h-full"
        :data-direction="direction"
      >
        <slot :active="selectedId" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.tabs-rail {
  overflow: hidden;
  border: 1px solid var(--hk-hairline);
  background: var(--hk-viewport-bg);
}

.tabs-pill {
  z-index: 1;
  background: var(--hk-primary);
  will-change: transform, width;
}

.tabs-pill[data-animated] {
  transition:
    transform 340ms cubic-bezier(.34, 1.45, .64, 1),
    width 340ms cubic-bezier(.34, 1.45, .64, 1);
}

.tabs-button {
  border: 0;
  background: transparent;
  color: var(--hk-text-muted);
  font-family: inherit;
  cursor: pointer;
  transition: color var(--hk-motion-fast) ease, scale 120ms ease-out;
}

.tabs-button::before {
  content: '';
  position: absolute;
  inset: 0;
  z-index: -1;
  background: var(--hk-white);
  transform: translateY(105%);
  transition: transform 210ms var(--hk-motion-ease-out);
}

.tabs-button[aria-selected='true'] {
  color: var(--hk-white);
}

.tabs-button:disabled {
  cursor: not-allowed;
  opacity: .45;
}

.tabs-button:focus-visible {
  outline: 2px solid var(--hk-accent-ink);
  outline-offset: -2px;
}

.tabs-button:enabled:active {
  scale: var(--hk-press-scale);
}

.tabs-button[data-kicking] .tabs-icon {
  animation: tabs-icon-kick 360ms cubic-bezier(.34, 1.56, .64, 1) both;
}

.tabs-panel {
  overflow: hidden;
}

.tabs-panel-inner[data-direction='right'] {
  animation: tabs-slide-right 260ms var(--hk-motion-ease-out) both;
}

.tabs-panel-inner[data-direction='left'] {
  animation: tabs-slide-left 260ms var(--hk-motion-ease-out) both;
}

@media (hover: hover) {
  .tabs-button:enabled:not([aria-selected='true']):hover {
    color: var(--hk-black);
  }

  .tabs-button:enabled:not([aria-selected='true']):hover::before {
    transform: translateY(0%);
  }
}

@media (forced-colors: active) {
  .tabs-pill {
    display: none;
  }

  .tabs-button[aria-selected='true'] {
    border-block-end: 3px solid CanvasText;
  }
}

@media (prefers-reduced-motion: reduce) {
  .tabs-pill,
  .tabs-button,
  .tabs-button::before,
  .tabs-button[data-kicking] .tabs-icon,
  .tabs-panel-inner {
    animation-duration: 0.01ms;
    transition-duration: 0.01ms;
  }
}

@keyframes tabs-icon-kick {
  0% { transform: scale(1) rotate(0deg); }
  40% { transform: scale(1.24) rotate(-10deg); }
  72% { transform: scale(.94) rotate(5deg); }
  100% { transform: scale(1) rotate(0deg); }
}

@keyframes tabs-slide-right {
  from { opacity: 0; transform: translate3d(18px, 0, 0); }
  to { opacity: 1; transform: translate3d(0, 0, 0); }
}

@keyframes tabs-slide-left {
  from { opacity: 0; transform: translate3d(-18px, 0, 0); }
  to { opacity: 1; transform: translate3d(0, 0, 0); }
}
</style>
