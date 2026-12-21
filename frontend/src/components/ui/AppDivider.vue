<script setup>
defineProps({ vertical: Boolean })
</script>

<template>
  <hr
    class="m-0 shrink-0 border-0 bg-[var(--hk-hairline)]"
    :class="vertical ? 'min-h-5 w-px self-stretch' : 'h-px w-full'"
    :aria-orientation="vertical ? 'vertical' : 'horizontal'"
  />
</template>
