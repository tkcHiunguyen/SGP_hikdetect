// OpenCV uses 15-bit integer weights and rounds to the nearest Gray8 value.
function toGray(pixels, format) {
  if (format === 'mono8') return pixels
  const red = format === 'rgb8' ? 0 : 2
  const blue = 2 - red
  const gray = new Uint8Array(pixels.length / 3)
  for (let i = 0, j = 0; i < pixels.length; i += 3, j++) {
    gray[j] = (9798 * pixels[i + red] + 19235 * pixels[i + 1] + 3735 * pixels[i + blue] + 16384) >> 15
  }
  return gray
}

// Show histogram counts each Gray8 level directly, as in Qt's histogram window.
function calculateHistogram(gray) {
  const bins = new Array(256).fill(0)
  for (let i = 0; i < gray.length; i++) bins[gray[i]]++
  return bins
}

// Show sharpness matches Qt's cv2.Laplacian(gray, cv2.CV_64F).var() on the full frame.
function calculateSharpness({ width, height }, gray) {
  let sum = 0
  let sumSquares = 0
  // OpenCV reflects the adjacent pixel at each border, including one-pixel dimensions.
  const dx = width > 1 ? 1 : 0
  const dy = height > 1 ? width : 0
  for (let y = 0; y < height; y++) {
    const row = y * width
    const above = y === 0 ? dy : row - width
    const below = y === height - 1 ? row - dy : row + width
    for (let x = 0; x < width; x++) {
      const i = row + x
      const left = x === 0 ? i + dx : i - 1
      const right = x === width - 1 ? i - dx : i + 1
      const laplacian = gray[above + x] + gray[below + x] + gray[left] + gray[right] - 4 * gray[i]
      sum += laplacian
      sumSquares += laplacian * laplacian
    }
  }
  return sumSquares / gray.length - (sum / gray.length) ** 2
}

// Both tools share a single conversion of the validated preview frame.
self.onmessage = ({ data: { info, pixels, sharpness, histogram } }) => {
  const gray = toGray(pixels, info.pixel_format)
  self.postMessage({
    score: sharpness ? calculateSharpness(info, gray) : null,
    bins: histogram ? calculateHistogram(gray) : null,
  })
}
