/**
 * 借还台扫码提示音：WebAudio 合成短促 beep，不依赖外部音频文件/网络资源。
 *
 * 说明：
 * - AudioContext 需要用户手势后才能启动；这里懒创建，每次调用尝试 resume。
 * - 全部逻辑包在 try/catch 里，音频不可用（浏览器限制、无音频设备、匹配不到构造器）
 *   时静默降级，绝不阻断借还主流程。
 * - 偏好减弱动效（prefers-reduced-motion: reduce）时保持静默，避免突兀的声音刺激。
 */

let audioContext: AudioContext | null = null

function resolveContext(): AudioContext | null {
  if (typeof window === 'undefined') return null
  const Ctor =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
  if (!Ctor) return null
  if (!audioContext) audioContext = new Ctor()
  if (audioContext.state === 'suspended') {
    void audioContext.resume().catch(() => undefined)
  }
  return audioContext
}

export type BeepKind = 'success' | 'error'

/** 播放一次短促提示音；任何异常都吞掉，不向调用方抛出。 */
export function playBeep(kind: BeepKind = 'success'): void {
  try {
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const ctx = resolveContext()
    if (!ctx) return

    const oscillator = ctx.createOscillator()
    const gain = ctx.createGain()
    oscillator.type = kind === 'success' ? 'sine' : 'square'
    oscillator.frequency.value = kind === 'success' ? 880 : 320

    const now = ctx.currentTime
    gain.gain.setValueAtTime(0.0001, now)
    gain.gain.exponentialRampToValueAtTime(0.08, now + 0.01)
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.12)

    oscillator.connect(gain)
    gain.connect(ctx.destination)
    oscillator.start(now)
    oscillator.stop(now + 0.14)
  } catch {
    // 音频不可用时静默降级，不影响业务流程
  }
}
