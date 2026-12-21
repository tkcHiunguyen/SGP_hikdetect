import { getCurrentScope, onScopeDispose, ref } from 'vue'

export function useDeviceScan(cameras) {
  const scope = getCurrentScope()
  const retrySeconds = ref(0)
  const retryId = ref(0)
  let retryTimer

  function handleDismissRetry() {
    clearTimeout(retryTimer)
    retrySeconds.value = 0
  }
  onScopeDispose(handleDismissRetry)

  function showRetryNotice(retryAtMs) {
    retryId.value++
    function updateRetry() {
      const ms = Math.max(0, Math.ceil(retryAtMs - performance.now()))
      retrySeconds.value = Math.ceil(ms / 1000)
      if (ms > 1000) retryTimer = setTimeout(updateRetry, ms % 1000 || 1000)
    }
    updateRetry()
  }

  async function handleRefresh() {
    handleDismissRetry()
    const result = await cameras.requestDeviceScan()
    if (scope.active && result?.retryAtMs) showRetryNotice(result.retryAtMs)
  }

  return { handleRefresh, retrySeconds, retryId, handleDismissRetry }
}
