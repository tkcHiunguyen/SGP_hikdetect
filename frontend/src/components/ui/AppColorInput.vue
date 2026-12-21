<script setup>
defineProps({ label: { type: String, required: true }, disabled: Boolean })
const color = defineModel({ type: String, required: true })
</script>

<template>
  <label class="flex items-center justify-between gap-3 text-sm">
    {{ label }}
    <input
      v-model="color"
      type="color"
      :disabled="disabled"
      class="h-7 w-10 cursor-pointer rounded-[var(--hk-radius)] border border-solid border-[var(--hk-hairline)] bg-transparent p-0"
    />
  </label>
</template>
