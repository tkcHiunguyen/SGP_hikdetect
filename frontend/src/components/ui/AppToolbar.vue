<script setup>
defineProps({ label: { type: String, required: true } })
</script>

<template>
  <div
    class="flex flex-wrap items-center gap-2 rounded-[var(--hk-radius)] border border-solid border-[var(--hk-hairline)] p-2"
    role="group"
    :aria-label="label"
  >
    <slot />
  </div>
</template>
