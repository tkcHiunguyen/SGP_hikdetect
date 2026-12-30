// One full-screen triangle. The SDK sends rows from the top down.
const VERTEX_SOURCE = `#version 300 es
out vec2 uv;
void main() {
  vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
  gl_Position = vec4(2.0 * p - 1.0, 0.0, 1.0);
  uv = vec2(p.x, 1.0 - p.y);
}`

const FRAGMENT_SOURCE = `#version 300 es
precision highp float;
uniform sampler2D sourceFrame;
uniform int layoutId;
in vec2 uv;
out vec4 color;
void main() {
  vec3 p = texture(sourceFrame, uv).rgb;
  color = vec4(layoutId == 0 ? p.rrr : layoutId == 2 ? p.bgr : p, 1.0);
}`

// Paint the current texture at camera resolution for preview or capture.
function drawTexture(gl) {
  gl.drawArrays(gl.TRIANGLES, 0, 3)
}

// WebGL2 preview. Reuse the texture while the frame size and pixel format are stable.
function createTextureRenderer(gl) {
  const program = gl.createProgram()
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX_SOURCE], [gl.FRAGMENT_SHADER, FRAGMENT_SOURCE]]) {
    const shader = gl.createShader(type)
    gl.shaderSource(shader, source)
    gl.compileShader(shader)
    gl.attachShader(program, shader)
    gl.deleteShader(shader)
  }
  gl.linkProgram(program)
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program))
  gl.useProgram(program)
  const layout = gl.getUniformLocation(program, 'layoutId')
  const maxSize = gl.getParameter(gl.MAX_TEXTURE_SIZE)
  const texture = gl.createTexture()
  gl.bindTexture(gl.TEXTURE_2D, texture)
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)
  let previousFormat
  function draw({ width, height, pixel_format: format }, pixels, resized) {
    if (width > maxSize || height > maxSize) throw new Error('Frame exceeds WebGL texture size')
    const mono = format === 'mono8'
    const source = mono ? gl.RED : gl.RGB
    if (resized || format !== previousFormat) {
      gl.viewport(0, 0, width, height)
      gl.uniform1i(layout, mono ? 0 : format === 'bgr8' ? 2 : 1)
      gl.texImage2D(gl.TEXTURE_2D, 0, mono ? gl.R8 : gl.RGB8, width, height, 0, source, gl.UNSIGNED_BYTE, pixels)
      previousFormat = format
    } else {
      gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, width, height, source, gl.UNSIGNED_BYTE, pixels)
    }
    drawTexture(gl)
  }

  function dispose() {
    if (!gl.isContextLost?.()) {
      gl.deleteTexture?.(texture)
      gl.deleteProgram?.(program)
      gl.getExtension?.('WEBGL_lose_context')?.loseContext?.()
    }
  }

  return { draw, dispose }
}

// Canvas 2D fallback. Expand camera pixels into a reusable RGBA buffer.
function createCanvasRenderer(context) {
  let image
  function draw({ width, height, pixel_format: format }, pixels, resized) {
    if (!image || resized) image = context.createImageData(width, height)
    const channels = format === 'mono8' ? 1 : 3
    const r = format === 'bgr8' ? 2 : 0
    const b = format === 'rgb8' ? 2 : 0
    for (let i = 0, j = 0; i < pixels.length; i += channels, j += 4) {
      image.data[j] = pixels[i + r]
      image.data[j + 1] = pixels[channels === 1 ? i : i + 1]
      image.data[j + 2] = pixels[i + b]
      image.data[j + 3] = 255
    }
    context.putImageData(image, 0, 0)
  }

  function dispose() {
    image = null
  }

  return { draw, dispose }
}

// Allocate the canvas at camera resolution. Viewport zoom only changes its display size.
export function useFrameRenderer(canvas) {
  const gl = canvas.getContext('webgl2', { alpha: false, antialias: false })
  const backend = gl ? createTextureRenderer(gl) : createCanvasRenderer(canvas.getContext('2d', { alpha: false }))
  function draw(info, pixels) {
    const resized = canvas.width !== info.width || canvas.height !== info.height
    if (resized) {
      canvas.width = info.width
      canvas.height = info.height
    }
    backend.draw(info, pixels, resized)
  }

  // Save frame. WebGL can discard the drawing buffer after display, but keeps the texture.
  function captureFrame() {
    if (gl?.isContextLost()) throw new Error('WebGL context lost')
    if (gl) drawTexture(gl)
    return new Promise(resolve => canvas.toBlob(resolve, 'image/png'))
  }

  return { draw, captureFrame, dispose: backend.dispose }
}
