<script setup>
import { computed } from 'vue'

const props = defineProps({
  src: { type: String, required: true },
  size: { type: String, default: 'sm' },
  color: String,
  flipX: Boolean,
  hoverMotion: { type: String, default: 'pop' },
  // Animated SVGs need ?no-inline and the #upper, #lower and #center fragments.
  linkMotion: String,
})
const ICON_SIZES = { xs: 'size-3.5', sm: 'size-4', md: 'size-5', lg: 'size-6', xl: 'size-8' }
const iconClass = computed(() => [ICON_SIZES[props.size] ?? ICON_SIZES.sm, { '-scale-x-100': props.flipX }])
</script>

<template>
  <svg
    v-if="linkMotion"
    class="app-icon inline-block shrink-0 fill-current"
    :class="iconClass"
    :style="{ color }"
    :data-motion="linkMotion"
    viewBox="0 0 256 256"
    aria-hidden="true"
  >
    <use :href="src + '#upper'" />
    <use :href="src + '#lower'" class="lower" />
    <use :href="src + '#center'" class="center" />
  </svg>
  <span
    v-else
    class="app-icon relative inline-block shrink-0"
    :class="iconClass"
    :data-motion="hoverMotion"
    :style="{ color, '--icon': `url(${JSON.stringify(src)})` }"
    aria-hidden="true"
  />
</template>

<style scoped>
/* Animate the artwork inside the wrapper so flip-x also mirrors the direction of travel. */
span.app-icon::before, span.app-icon::after {
  position: absolute;
  inset: 0;
  background: currentColor;
  mask: var(--icon) center / contain no-repeat;
  animation-duration: var(--hk-motion-icon);
  animation-timing-function: ease-in-out;
}

span.app-icon::before { content: ''; }

/* Cut along the transparent gap between the centre and the frame of these assets. */
[data-motion="adjust"], [data-motion="tick"] { --cut: 60%; }
button:enabled:not([aria-disabled="true"]):is(:hover, :focus-visible) > span.app-icon:is(
  [data-motion="play"], [data-motion="stop"], [data-motion="shutter"], [data-motion="adjust"]
),
:not(button) > span.app-icon:is([data-motion="shutter"], [data-motion="tick"]) {
  &::before, &::after {
    mask-image: var(--icon), radial-gradient(circle closest-side, var(--hk-black) var(--cut, 47%), transparent var(--cut, 47%));
    mask-composite: subtract;
  }
  &::after { content: ''; mask-composite: intersect; }
}

/* Status icons also animate on entry, without requiring a pointer. */
:not(button) > [data-motion="shutter"]::after { animation-name: shutter; }
[data-motion="tick"]::after { animation-name: spin; }

@media (hover: hover) {
  [data-motion="join"] { --pull: 7%; }
  [data-motion="break"] { --pull: -13%; }
  use { --x: var(--pull); transform-origin: center; }
  .lower { --x: calc(-1 * var(--pull)); }

  button:enabled:not([aria-disabled="true"]):is(:hover, :focus-visible) > .app-icon {
    & use { animation: snap var(--hk-motion-link) ease-in-out; }
    &[data-motion="join"] .center { animation-name: lock; }
    &[data-motion="break"] .center { animation-name: sparks; }

    &[data-motion="slide"]::before { animation-name: slide; }
    &[data-motion="blink"]::before { animation-name: blink; }
    &[data-motion="pulse"]::before { animation-name: pulse; }
    /* Press the power symbol's stem while keeping its ring still. */
    &[data-motion="power"]::before {
      clip-path: polygon(0 0, 38% 0, 38% 62%, 62% 62%, 62% 0, 100% 0, 100% 100%, 0 100%);
    }
    &[data-motion="power"]::after {
      content: '';
      clip-path: inset(0 38% 38%);
      animation-name: power-press;
    }
    &:is([data-motion="spin"], [data-motion="play"], [data-motion="reset"])::before { animation-name: spin; }
    &[data-motion="reset"]::before { animation-direction: reverse; }
    &[data-motion="play"]::after { animation-name: pop; }
    &:is([data-motion="stop"], [data-motion="shutter"])::after { animation-name: shutter; }
    &[data-motion="adjust"]::after { animation-name: turn; --angle: 180deg; }
    &[data-motion="rotate-left"]::before { animation-name: turn; --angle: -90deg; }
    &[data-motion="rotate-right"]::before { animation-name: turn; --angle: 90deg; }
    /* Keep the MVS axes fixed and animate only the waveform around its baseline. */
    &[data-motion="trace"]::before { clip-path: polygon(0 0, 16% 0, 16% 75%, 100% 75%, 100% 100%, 0 100%); }
    &[data-motion="trace"]::after {
      content: '';
      clip-path: inset(0 0 25% 16%);
      transform-origin: 50% 46%;
      animation-name: waveform;
    }
    &[data-motion="grid"]::after { content: ''; animation-name: guide; }
    &[data-motion="grid"]::before { animation-name: reveal; --crop: inset(0 0 58% 0); }
    /* Sweep signal flow across diagram nodes and connectors. */
    &[data-motion="flow"]::before { animation-name: flow-sweep; }
    &[data-motion="flow"]::after { content: ''; opacity: 0; animation-name: flow-ghost; }
    /* Keep the paper outline fixed while drawing the inner checkmark. */
    &[data-motion="check"]::before {
      clip-path: polygon(evenodd, 0 0, 100% 0, 100% 100%, 0 100%, 0 0, 31% 44%, 70% 44%, 70% 78%, 31% 78%, 31% 44%);
    }
    &[data-motion="check"]::after {
      content: '';
      clip-path: inset(44% 30% 22% 31%);
      transform-origin: 50% 60%;
      animation-name: check-draw;
    }
    /* Slide top and bottom parameter tracks in opposite directions. */
    &[data-motion="sliders"]::before {
      clip-path: inset(0 0 50% 0);
      animation-name: slider-top;
    }
    &[data-motion="sliders"]::after {
      content: '';
      clip-path: inset(50% 0 0 0);
      animation-name: slider-bottom;
    }
    /* Keep the camera body still and snap only its central lens iris. */
    &[data-motion="lens"]::before {
      mask-image: var(--icon), radial-gradient(circle closest-side at 50% 51.6%, var(--hk-black) 40%, transparent 41%);
      mask-composite: subtract;
    }
    &[data-motion="lens"]::after {
      content: '';
      mask-image: var(--icon), radial-gradient(circle closest-side at 50% 51.6%, var(--hk-black) 40%, transparent 41%);
      mask-composite: intersect;
      transform-origin: 50% 51.6%;
      animation-name: shutter;
    }
    &[data-motion="sharpen"]::before { animation-name: pop; --peak: 1 .58; transform-origin: 50% 90%; }
    &[data-motion="fit"]::before { animation-name: pop; --peak: .7 1.12; }
    &[data-motion="focus"]::before { animation-name: pop; --peak: .76; }
    &[data-motion="zoom-out"]::before { animation-name: pop; --peak: .68; }
    &:is([data-motion="pop"], [data-motion="zoom-in"])::before { animation-name: pop; }
  }

  :not(button) > span.app-icon:hover { animation: pulse var(--hk-motion-icon) ease-in-out; }
}

@keyframes snap {
  32% { translate: var(--x) calc(-1 * var(--x)); }
  55% { translate: calc(-.45 * var(--x)) calc(.45 * var(--x)); }
  76% { translate: calc(.15 * var(--x)) calc(-.15 * var(--x)); }
}

@keyframes lock {
  32% { scale: .45; }
  55% { scale: 1.18; }
}

@keyframes sparks {
  18%, 38% { scale: .5; opacity: 0; }
  58% { scale: 1.2; opacity: 1; }
}

@keyframes pop {
  38% { scale: var(--peak, 1.2); }
  68% { scale: 1.04; }
}

@keyframes pulse {
  28%, 72% { scale: 1.14; }
  50% { scale: .94; opacity: .7; }
}

@keyframes power-press { 36% { translate: 0 16%; } }
@keyframes spin { to { rotate: 1turn; } }
@keyframes turn { 45% { rotate: var(--angle); } }

@keyframes waveform {
  24% { scale: 1 .36; translate: 5% 0; }
  48% { scale: 1 1.12; translate: -3% 0; }
  72% { scale: 1 .58; translate: 4% 0; }
}

@keyframes guide { 0%, 100% { opacity: 0; } 25%, 70% { opacity: .35; } }

@keyframes reveal {
  0%, 100% { clip-path: inset(0); }
  30% { clip-path: var(--crop); }
}

@keyframes slide {
  36% { translate: -24% 0; }
  66% { translate: 7% 0; }
}

@keyframes blink {
  36%, 46% { scale: 1 .16; }
  68% { scale: 1 1.12; }
}

@keyframes shutter {
  34% { scale: .28; }
  60% { scale: 1.16; }
}

@keyframes flow-ghost {
  0%, 72% { opacity: .32; }
  100% { opacity: 0; }
}

@keyframes flow-sweep {
  0% { clip-path: inset(0 100% 0 0); }
  62% { clip-path: inset(0 0 0 0); scale: 1.06; }
  100% { clip-path: inset(0 0 0 0); scale: 1; }
}

@keyframes check-draw {
  0% { clip-path: inset(44% 69% 22% 31%); }
  60% { clip-path: inset(44% 30% 22% 31%); scale: 1.08; }
  100% { clip-path: inset(44% 30% 22% 31%); scale: 1; }
}

@keyframes slider-top {
  35% { translate: 12% 0; }
  70% { translate: -8% 0; }
}

@keyframes slider-bottom {
  35% { translate: -12% 0; }
  70% { translate: 8% 0; }
}
</style>
