/**
 * 在途请求登记表（FE-06）。
 *
 * 路由切换时只取消「可安全取消」的 GET（列表 / 详情拉取）；提交类请求
 * （POST/PUT/DELETE/PATCH）保留到响应落定，避免表单提交被中途掐断。
 * 独立成类便于在不跑 axios 适配器的情况下单测取消口径。
 */
interface PendingEntry {
  controller: AbortController
  cancelable: boolean
}

export class PendingRequests {
  private pending = new Map<number, PendingEntry>()
  private seq = 0

  /** 登记一个在途请求，返回内部序号。 */
  register(controller: AbortController, cancelable: boolean): number {
    const id = ++this.seq
    this.pending.set(id, { controller, cancelable })
    return id
  }

  /** 请求落定后移除登记。 */
  eject(id?: number): void {
    if (id != null) this.pending.delete(id)
  }

  /** 中止所有可取消的在途请求；提交类请求的登记保留到响应落定，不被清空。 */
  abortCancelable(): void {
    for (const [id, entry] of this.pending) {
      if (entry.cancelable) {
        entry.controller.abort()
        this.pending.delete(id)
      }
    }
  }

  get size(): number {
    return this.pending.size
  }
}

export const pendingRequests = new PendingRequests()
