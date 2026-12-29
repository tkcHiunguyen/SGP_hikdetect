import { getCurrentScope, onScopeDispose, ref } from 'vue'
import { useToast } from '../../../components/ui/useToast.js'

const MS_PER_SECOND = 1000

export function useDeviceScan(cameras) {
  const toast = useToast()
  const scope = getCurrentScope()
  const retrySeconds = ref(0)
  const retryId = ref(0)
  let retryTimer

  // Clear the Refresh countdown when the notice closes or the list unmounts.
  function handleDismissRetry() {
    clearTimeout(retryTimer)
    retrySeconds.value = 0
  }
  onScopeDispose(handleDismissRetry)

  // Count down to the store's retry deadline, even if a timer fires late.
  function showRetryNotice(retryAtMs) {
    retryId.value++
    function updateRetry() {
      const remainingMs = Math.max(0, Math.ceil(retryAtMs - performance.now()))
      retrySeconds.value = Math.ceil(remainingMs / MS_PER_SECOND)
      if (remainingMs > MS_PER_SECOND) {
        retryTimer = setTimeout(updateRetry, remainingMs % MS_PER_SECOND || MS_PER_SECOND)
      }
    }
    updateRetry()
  }

  // Refresh device list. The camera store decides when another scan is allowed.
  async function handleRefresh() {
    handleDismissRetry()
    const result = await cameras.requestDeviceScan()
    if (!scope.active) return
    if (result?.retryAtMs) showRetryNotice(result.retryAtMs)
    else if (result?.error) toast.error({ title: 'Camera scan failed', message: result.error })
  }

  return { handleRefresh, retrySeconds, retryId, handleDismissRetry }
}
