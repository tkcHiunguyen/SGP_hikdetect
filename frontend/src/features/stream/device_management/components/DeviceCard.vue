<script setup>
import AppStatusBadge from '@/components/ui/AppStatusBadge.vue'

defineProps({
  device: { type: Object, required: true },
  active: Boolean,
})
</script>

<template>
  <AppStatusBadge :label="active ? 'Connected' : 'Detected'" :tone="active ? 'white' : 'primary'" dot-only />
  <span class="grid min-w-0 gap-px wrap-anywhere">
    <strong>{{ device.model || device.serial }}</strong>
    <small class="opacity-80">{{ [device.transport, device.ip || device.serial].filter(Boolean).join(' · ') }}</small>
  </span>
</template>
