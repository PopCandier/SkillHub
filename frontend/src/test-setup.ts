/** 测试环境补丁：Vue Flow 依赖尺寸测量与 ResizeObserver，happy-dom 默认不提供 */
import { vi } from 'vitest'

class ResizeObserverStub {
  callback: ResizeObserverCallback
  constructor(cb: ResizeObserverCallback) {
    this.callback = cb
  }
  observe(el: Element) {
    this.callback(
      [{ target: el, contentRect: { width: 900, height: 600 } } as unknown as ResizeObserverEntry],
      this as unknown as ResizeObserver,
    )
  }
  unobserve() {}
  disconnect() {}
}

globalThis.ResizeObserver = ResizeObserverStub as unknown as typeof ResizeObserver

const rect = {
  x: 0,
  y: 0,
  top: 0,
  left: 0,
  right: 900,
  bottom: 600,
  width: 900,
  height: 600,
  toJSON: () => ({}),
}

Object.defineProperty(HTMLElement.prototype, 'offsetWidth', { configurable: true, get: () => 900 })
Object.defineProperty(HTMLElement.prototype, 'offsetHeight', { configurable: true, get: () => 600 })
Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, get: () => 900 })
Object.defineProperty(HTMLElement.prototype, 'clientHeight', { configurable: true, get: () => 600 })
HTMLElement.prototype.getBoundingClientRect = () => rect as DOMRect

Object.defineProperty(globalThis, 'DOMMatrixReadOnly', {
  configurable: true,
  value: class {
    m22 = 1
    constructor(_t?: string) {}
  },
})

vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) => setTimeout(() => cb(0), 0) as unknown as number)
