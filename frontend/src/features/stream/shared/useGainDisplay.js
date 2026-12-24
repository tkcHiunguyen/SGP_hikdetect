import { computed } from 'vue'

// Control and Live View show a near-24 dB ceiling as 24 without changing the camera value.
export function useGainDisplay(readGain) {
  return computed(() => {
    const gain = readGain()
    const max = gain?.max
    return gain?.step == null && max >= 23.95 && max < 24 ? 24 : max
  })
}
