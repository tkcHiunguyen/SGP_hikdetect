import { readonly, ref } from 'vue'

const DEFAULT_DURATION_MS = 4000
const MAX_VISIBLE_TOASTS = 4
const VALID_TONES = new Set(['info', 'success', 'warning', 'error'])

const items = ref([])
const timers = new Map()
let nextId = 1

function clearTimer(id) {
  const entry = timers.get(id)
  if (entry) {
    clearTimeout(entry.handle)
    timers.delete(id)
  }
}

function scheduleDismiss(id, durationMs) {
  if (!Number.isFinite(durationMs) || durationMs <= 0) return
  clearTimer(id)
  const startedAt = Date.now()
  const handle = setTimeout(() => dismissToast(id), durationMs)
  handle.unref?.()
  timers.set(id, { handle, remainingMs: durationMs, startedAt })
}

function normalizeInput(tone, input) {
  const options = typeof input === 'string' ? { title: input } : (input ?? {})
  const title = typeof options.title === 'string' ? options.title.trim() : ''
  const message = typeof options.message === 'string' ? options.message.trim() : ''
  if (!title && !message) return null
  return {
    tone: VALID_TONES.has(options.tone ?? tone) ? (options.tone ?? tone) : 'info',
    title: title || message,
    message: title ? message : '',
    durationMs: options.durationMs ?? DEFAULT_DURATION_MS,
  }
}

// Add a transient notification and trim older entries beyond the stack cap.
export function showToast(input, tone = 'info') {
  const normalized = normalizeInput(tone, input)
  if (!normalized) return null
  const id = nextId++
  const entry = { id, ...normalized, paused: false }
  const next = [...items.value, entry]
  while (next.length > MAX_VISIBLE_TOASTS) {
    const removed = next.shift()
    clearTimer(removed.id)
  }
  items.value = next
  scheduleDismiss(id, entry.durationMs)
  return id
}

export function dismissToast(id) {
  clearTimer(id)
  items.value = items.value.filter(item => item.id !== id)
}

export function pauseToast(id) {
  const entry = timers.get(id)
  const item = items.value.find(toast => toast.id === id)
  if (!entry || !item || item.paused) return
  clearTimeout(entry.handle)
  const elapsed = Date.now() - entry.startedAt
  timers.set(id, { handle: null, remainingMs: Math.max(250, entry.remainingMs - elapsed), startedAt: 0 })
  items.value = items.value.map(toast => toast.id === id ? { ...toast, paused: true } : toast)
}

export function resumeToast(id) {
  const entry = timers.get(id)
  const item = items.value.find(toast => toast.id === id)
  if (!entry || !item || !item.paused) return
  items.value = items.value.map(toast => toast.id === id ? { ...toast, paused: false } : toast)
  scheduleDismiss(id, entry.remainingMs)
}

export function clearToasts() {
  for (const id of [...timers.keys()]) clearTimer(id)
  items.value = []
}

// Shared toast controller usable from any layout, page or feature composable.
export function useToast() {
  return {
    toasts: readonly(items),
    show: showToast,
    info: input => showToast(input, 'info'),
    success: input => showToast(input, 'success'),
    warning: input => showToast(input, 'warning'),
    error: input => showToast(input, 'error'),
    dismiss: dismissToast,
    pause: pauseToast,
    resume: resumeToast,
    clear: clearToasts,
  }
}
