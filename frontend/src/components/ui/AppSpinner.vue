<script setup>
defineProps({
  label: { type: String, default: 'Loading…' },
  large: Boolean,
  color: String,
})
</script>

<template>
  <span class="inline-flex" :style="{ color }" role="status">
    <span class="sr-only">{{ label }}</span>
    <span
      :class="large ? 'size-10 border-4' : 'size-4 border-2'"
      class="shrink-0 animate-spin rounded-full border-solid border-current border-r-transparent
             [animation-duration:var(--hk-motion-spin)]"
      aria-hidden="true"
    />
  </span>
</template>
