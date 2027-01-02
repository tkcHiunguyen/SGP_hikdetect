<script setup>
import { ref, useId, useTemplateRef, watchPostEffect } from 'vue'
import AppButton from './AppButton.vue'

const props = defineProps({
  title: { type: String, required: true },
  width: [Number, String],
  height: [Number, String],
  draggable: { type: Boolean, default: true },
  closeOnEsc: { type: Boolean, default: true },
  disableClose: Boolean,
  showOk: Boolean,
  showApply: Boolean,
  showCancel: Boolean,
})
const emit = defineEmits(['ok', 'apply', 'cancel', 'close'])
const open = defineModel('open', { type: Boolean, default: false })
const dialog = useTemplateRef('dialog')
const titleId = useId()
const offset = ref(null)
let drag

// Size comes from the caller, in pixels or CSS units.
function toCssSize(value) {
  return typeof value === 'number' ? `${value}px` : value
}

// Native modal focus, backdrop and focus return to the opener.
watchPostEffect(() => {
  const element = dialog.value
  if (!element || element.open === open.value) return
  if (open.value) element.showModal()
  else {
    drag = undefined
    offset.value = null
    element.close()
  }
})

// Cancel, Close and Escape dismiss without confirming.
function handleCancel() {
  if (props.disableClose) return
  open.value = false
  emit('cancel')
}

function handleClose(event) {
  if (event.currentTarget.open) return
  open.value = false
  emit('close')
}

// OK confirms and closes. Apply leaves the modal open.
function handleOk() {
  open.value = false
  emit('ok')
}

// Drag the title bar. Measure from its current position, including any viewport clamping.
function moveTo(left, top, rect) {
  offset.value = {
    '--move-x': `${left - (window.innerWidth - rect.width) / 2}px`,
    '--move-y': `${top - (window.innerHeight - rect.height) / 2}px`,
  }
}

function handleDragStart(event) {
  if (!props.draggable || drag || !event.isPrimary || event.button !== 0) return
  const rect = dialog.value.getBoundingClientRect()
  drag = { id: event.pointerId, x: event.clientX - rect.left, y: event.clientY - rect.top, rect }
  event.currentTarget.setPointerCapture(event.pointerId)
}

function handleDragMove(event) {
  if (event.pointerId !== drag?.id) return
  moveTo(event.clientX - drag.x, event.clientY - drag.y, drag.rect)
}

function handleDragEnd(event) {
  if (event.pointerId === drag?.id) drag = undefined
}

// Arrow keys move the window when its title has keyboard focus.
function handleMoveKey(event) {
  const step = { ArrowLeft: [-10, 0], ArrowRight: [10, 0], ArrowUp: [0, -10], ArrowDown: [0, 10] }[event.key]
  if (!props.draggable || !step || event.altKey || event.ctrlKey || event.metaKey) return
  event.preventDefault()
  const rect = dialog.value.getBoundingClientRect()
  moveTo(rect.left + step[0], rect.top + step[1], rect)
}
</script>

<template>
  <dialog
    ref="dialog"
    class="app-modal"
    :style="[{ width: toCssSize(width), height: toCssSize(height) }, offset]"
    :aria-labelledby="titleId"
    @cancel.prevent="closeOnEsc && !disableClose && handleCancel()"
    @close="handleClose"
  >
    <header
      class="modal-titlebar flex shrink-0 select-none items-center justify-between gap-3 py-1 pr-2 pl-3"
      :class="{ 'cursor-move touch-none': draggable }"
      @pointerdown="handleDragStart"
      @pointermove="handleDragMove"
      @lostpointercapture="handleDragEnd"
    >
      <h2
        :id="titleId"
        class="m-0 min-w-0 flex-1 truncate text-sm font-bold"
        :tabindex="draggable ? 0 : undefined"
        :aria-describedby="draggable ? titleId + '-move' : undefined"
        @keydown="handleMoveKey"
      >{{ title }}</h2>
      <span v-if="draggable" :id="titleId + '-move'" class="sr-only">Use arrow keys to move the window.</span>
      <AppButton
        variant="ghost" icon-only aria-label="Close" :disabled="disableClose" text-color="var(--hk-white)"
        hover-color="var(--hk-danger-border)" hover-text-color="var(--hk-white)"
        @pointerdown.stop @click="handleCancel"
      >
        <span class="text-xl leading-none" aria-hidden="true">×</span>
      </AppButton>
    </header>
    <div class="min-h-0 flex-auto overflow-auto p-3"><slot /></div>
    <footer
      v-if="$slots.actions || showOk || showApply || showCancel"
      class="modal-actions flex shrink-0 flex-wrap justify-end gap-2 px-3 py-2"
    >
      <slot name="actions" />
      <AppButton v-if="showCancel" compact variant="outline" class="min-w-20" @click="handleCancel">Cancel</AppButton>
      <AppButton v-if="showApply" compact variant="outline" class="min-w-20" @click="emit('apply')">Apply</AppButton>
      <AppButton v-if="showOk" compact autofocus class="min-w-20" @click="handleOk">OK</AppButton>
    </footer>
  </dialog>
</template>

<style scoped>
.app-modal[open] {
  position: fixed;
  inset: 0;
  margin: auto;
  width: var(--hk-content-width);
  max-width: calc(100vw - 1rem);
  max-height: calc(100dvh - 1rem);
  /* Clamp the offset from the center even if the browser window shrinks. */
  translate: clamp(50% - 50vw, var(--move-x, 0px), 50vw - 50%)
             clamp(50% - 50dvh, var(--move-y, 0px), 50dvh - 50%);
  display: flex;
  flex-direction: column;
  overflow: auto;
  padding: 0;
  border: 1px solid var(--hk-hairline);
  border-top: 2px solid var(--hk-primary);
  border-radius: var(--hk-radius);
  background: var(--hk-surface-soft);
  color: var(--hk-text);
  box-shadow: var(--hk-popover-shadow);
}

.app-modal::backdrop { background: var(--hk-dialog-backdrop); }

.modal-titlebar {
  border-block-end: 1px solid var(--hk-hairline);
  background: var(--hk-charcoal);
  color: var(--hk-white);
}

.modal-actions {
  border-block-start: 1px solid var(--hk-hairline);
  background: var(--hk-panel-bg);
}
</style>
