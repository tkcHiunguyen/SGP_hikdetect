<script setup>
import { computed, onMounted, onUnmounted, ref, shallowRef, useId, watch } from 'vue'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'

const props = defineProps({
  title: { type: String, required: true },
  toggleIcon: { type: String, required: true },
  side: { type: String, default: 'left' },
  defaultWidth: Number,
  minWidth: Number,
  resizable: Boolean,
})
const width = defineModel('width', { type: [Number, String] })
// Collapse and Expand preserve the width chosen for each sidebar.
const collapsed = defineModel('collapsed', { type: Boolean, default: false })
const sidebar = ref(null)
const sidebarId = useId()
const contentId = useId()
const resizeDirection = computed(() => props.side === 'right' ? -1 : 1)
const viewportWidth = ref(Infinity)
const maxWidth = computed(() => Math.min(480, Math.floor(viewportWidth.value * .375)))
const configuredMinWidth = computed(() =>
  Number.isFinite(props.minWidth) && props.minWidth > 0 ? Math.round(props.minWidth) : undefined,
)
const effectiveMinWidth = computed(() => Math.min(configuredMinWidth.value ?? 160, maxWidth.value))
const clampWidth = size => Math.max(effectiveMinWidth.value, Math.min(maxWidth.value, Math.round(size)))
const initialWidth = computed(() =>
  Number.isFinite(props.defaultWidth) && props.defaultWidth > 0 ? props.defaultWidth : undefined,
)
const expandedWidth = computed(() => clampWidth(Number.isFinite(width.value) ? width.value : initialWidth.value ?? 270))
const sidebarStyle = computed(() => {
  const size = props.resizable ? expandedWidth.value : width.value ?? initialWidth.value
  const minimum = props.resizable ? undefined : configuredMinWidth.value
  return {
    '--app-sidebar-width': typeof size === 'number' ? `${size}px` : size,
    '--app-sidebar-min-width': minimum === undefined ? undefined : `${minimum}px`,
  }
})
const canResize = computed(() => props.resizable && !collapsed.value && effectiveMinWidth.value < maxWidth.value)
const drag = shallowRef(null)
watch(canResize, enabled => { if (!enabled) drag.value = null })

onMounted(() => {
  if (!props.resizable) return
  handleViewportResize()
  window.addEventListener('resize', handleViewportResize)
})
onUnmounted(() => window.removeEventListener('resize', handleViewportResize))

// Window resize updates the maximum sidebar width.
function handleViewportResize() {
  viewportWidth.value = document.documentElement.clientWidth
}

// Drag the sidebar edge. Left and right panels resize in opposite directions.
function handleResizeStart(event) {
  if (!canResize.value || drag.value || event.button !== 0) return
  event.preventDefault()
  event.currentTarget.setPointerCapture(event.pointerId)
  drag.value = { id: event.pointerId, x: event.clientX, width: sidebar.value.offsetWidth }
}

function handleResize(event) {
  const start = drag.value
  if (event.pointerId !== start?.id) return
  width.value = clampWidth(start.width + (event.clientX - start.x) * resizeDirection.value)
}

function handleResizeEnd(event) {
  if (event.pointerId === drag.value?.id) drag.value = null
}

// Keyboard resize with arrows, Home and End.
function handleResizeKeydown(event) {
  if (!canResize.value) return
  const step = 8 * resizeDirection.value
  switch (event.key) {
    case 'ArrowLeft': width.value = clampWidth(expandedWidth.value - step); break
    case 'ArrowRight': width.value = clampWidth(expandedWidth.value + step); break
    case 'Home': width.value = effectiveMinWidth.value; break
    case 'End': width.value = maxWidth.value; break
    default: return
  }
  event.preventDefault()
}
</script>

<template>
  <aside
    :id="sidebarId"
    ref="sidebar"
    class="app-sidebar relative flex min-h-0 flex-col"
    :data-collapsed="collapsed"
    :data-resizable="resizable"
    :data-resizing="Boolean(drag)"
    :data-side="side"
    :style="sidebarStyle"
    :aria-label="title"
  >
    <div class="app-sidebar-header flex items-center justify-end">
      <h2
        class="app-sidebar-content m-0 min-w-0 flex-1 truncate text-[length:var(--hk-font-size-sidebar-title)] leading-tight font-bold tracking-wide uppercase"
        :aria-hidden="collapsed || undefined"
      >
        {{ title }}
      </h2>
      <AppButton
        icon-only
        text-color="var(--hk-black)"
        hover-color="var(--hk-white)"
        hover-text-color="var(--hk-black)"
        :focus-color="collapsed ? undefined : 'var(--hk-black)'"
        :aria-expanded="!collapsed"
        :aria-controls="contentId"
        :aria-label="collapsed ? `Expand ${title}` : `Collapse ${title}`"
        @click="collapsed = !collapsed"
      >
        <AppIcon :src="toggleIcon" :flip-x="side === 'right' ? !collapsed : collapsed" hover-motion="slide" />
      </AppButton>
    </div>
    <div
      :id="contentId"
      :inert="collapsed"
      class="app-sidebar-content app-sidebar-body flex min-h-0 flex-1 flex-col gap-2 overflow-auto p-2 *:shrink-0"
    >
      <slot />
    </div>
    <div
      v-if="resizable && !collapsed"
      class="app-sidebar-resize absolute inset-y-0 right-0 z-1 grid touch-none cursor-col-resize place-items-center"
      role="separator"
      :tabindex="canResize ? 0 : -1"
      :aria-disabled="!canResize || undefined"
      :aria-label="`Resize ${title}`"
      :aria-controls="sidebarId"
      aria-orientation="vertical"
      :aria-valuemin="effectiveMinWidth"
      :aria-valuemax="maxWidth"
      :aria-valuenow="expandedWidth"
      :aria-valuetext="`${expandedWidth} pixels`"
      @pointerdown="handleResizeStart"
      @pointermove="handleResize"
      @lostpointercapture="handleResizeEnd"
      @keydown="handleResizeKeydown"
    />
  </aside>
</template>

<style scoped>
.app-sidebar {
  --app-sidebar-grip-width: .5rem;
  --app-sidebar-motion: var(--hk-motion-sidebar) ease-in-out;
  --app-sidebar-hide-delay: 0s;
  inline-size: var(--app-sidebar-width, 100%);
  max-inline-size: 100%;
  min-inline-size: var(--app-sidebar-min-width, 0px);
  overflow: hidden;
  outline: 1px solid var(--hk-hairline);
  border-radius: var(--hk-radius);
  background-color: var(--hk-panel-bg);
  transition: inline-size var(--app-sidebar-size-motion, var(--app-sidebar-motion)),
    background-color var(--app-sidebar-motion),
    outline-color var(--app-sidebar-motion),
    max-block-size 0s var(--app-sidebar-hide-delay) allow-discrete,
    overflow 0s var(--app-sidebar-hide-delay) allow-discrete;
}

.app-sidebar[data-resizing='true'] { --app-sidebar-size-motion: 0s; }

.app-sidebar-resize {
  inline-size: var(--app-sidebar-grip-width);
}

.app-sidebar[data-side='right'] .app-sidebar-resize { left: 0; right: auto; }

.app-sidebar-resize::before {
  content: '';
  inline-size: 3px;
  block-size: 3px;
  border-radius: 50%;
  color: var(--hk-text-muted);
  background-color: currentColor;
  box-shadow: 0 -5px currentColor, 0 5px currentColor;
  opacity: 0;
  pointer-events: none;
  transition: opacity var(--hk-motion-fast) ease-out;
}

.app-sidebar-resize:is(:hover, :focus-visible)::before,
.app-sidebar[data-resizing='true'] .app-sidebar-resize::before {
  opacity: 1;
}

.app-sidebar-resize:focus-visible::before,
.app-sidebar[data-resizing='true'] .app-sidebar-resize::before {
  color: var(--hk-ink);
}

.app-sidebar-header {
  --app-sidebar-accent-offset: 3px;
  padding: .375rem .75rem;
  border-radius: var(--hk-radius);
  background-color: var(--hk-primary);
  box-shadow: inset var(--app-sidebar-accent-offset) 0 var(--hk-white);
  color: var(--hk-black);
  transition: background-color var(--app-sidebar-motion),
    padding var(--app-sidebar-motion),
    box-shadow var(--app-sidebar-motion);
}

.app-sidebar[data-side='right'] .app-sidebar-header { --app-sidebar-accent-offset: -3px; }

.app-sidebar-content {
  transition: opacity var(--app-sidebar-motion), visibility 0s var(--app-sidebar-hide-delay);
}

.app-sidebar[data-resizable='true'] .app-sidebar-body {
  margin-inline: var(--app-sidebar-grip-width);
  padding-inline: 0;
}

.app-sidebar[data-collapsed='true'] {
  --app-sidebar-hide-delay: var(--hk-motion-sidebar);
  inline-size: var(--hk-compact-control-height);
  min-inline-size: 0;
  max-block-size: var(--hk-compact-control-height);
  overflow: visible;
  outline-color: transparent;
  background-color: transparent;
}

.app-sidebar[data-collapsed='true'] .app-sidebar-header {
  padding: 0;
  background-color: transparent;
  box-shadow: none;
}

.app-sidebar[data-collapsed='true'] .app-sidebar-content {
  opacity: 0;
  visibility: hidden;
}

.app-sidebar[data-collapsed='false']:has(:focus-visible) { outline-color: var(--hk-accent-ink); }

@media (hover: hover) {
  .app-sidebar[data-collapsed='false']:hover { outline-color: var(--hk-accent-ink); }
}
</style>
