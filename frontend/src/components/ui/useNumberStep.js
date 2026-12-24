// Continuous number inputs and sliders share the same arrow and +/- increments.
export function useNumberStep(value, props, displayValue = value) {
  function handleIncrement(direction, current = value.value) {
    if (props.disabled || !Number.isFinite(current)) return
    const next = Number((current + direction * props.increment).toPrecision(15))
    value.value = Math.max(props.min ?? -Infinity, Math.min(props.max ?? Infinity, next))
  }

  function handleKeydown(event) {
    if (props.step != null) return
    const { key, currentTarget: input } = event
    const range = input.type === 'range'
    const increase = key === 'ArrowUp' || (range && key === 'ArrowRight')
    const decrease = key === 'ArrowDown' || (range && key === 'ArrowLeft')
    if (!increase && !decrease) return
    event.preventDefault()
    // Keep full precision unless the operator has typed a new number.
    const edited = !range && input.valueAsNumber !== displayValue.value
    handleIncrement(increase ? 1 : -1, edited ? input.valueAsNumber : value.value)
  }

  return { handleIncrement, handleKeydown }
}
