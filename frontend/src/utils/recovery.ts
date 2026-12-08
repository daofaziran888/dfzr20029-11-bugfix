/**
 * 登记表单的受理令牌与跨页面草稿。
 *
 * 一张表单（一次打开的登记弹窗）对应一个稳定令牌：首次提交、断网重试、
 * 关闭后从清单页恢复都复用它；“另开一笔”才会换新令牌。
 * 草稿写入 localStorage，刷新页面或在模块间切换后仍能接着办。
 */

export type DraftStage = 'draft' | 'accepted'

export type RegistrationDraft = {
  key: string
  moduleKey: string
  values: Record<string, string>
  stage: DraftStage
  receiptId?: number
  createdAt: string
  updatedAt: string
}

const STORAGE_PREFIX = 'wb:registration-draft:'

export function createDraftKey(): string {
  const cryptoObj = globalThis.crypto as Crypto | undefined
  if (cryptoObj && typeof cryptoObj.randomUUID === 'function') {
    return `draft-${cryptoObj.randomUUID()}`
  }
  return `draft-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
}

export function draftStorageKey(moduleKey: string): string {
  return `${STORAGE_PREFIX}${moduleKey}`
}

export function loadDraft(moduleKey: string): RegistrationDraft | null {
  try {
    const raw = window.localStorage.getItem(draftStorageKey(moduleKey))
    if (!raw) return null
    const parsed = JSON.parse(raw) as RegistrationDraft
    if (!parsed || typeof parsed.key !== 'string' || parsed.moduleKey !== moduleKey) return null
    return parsed
  } catch {
    return null
  }
}

export function saveDraft(draft: RegistrationDraft): void {
  try {
    window.localStorage.setItem(draftStorageKey(draft.moduleKey), JSON.stringify(draft))
  } catch {
    // 隐私模式或存储不可用时，内存中的令牌仍能支撑本次表单内的恢复。
  }
}

export function clearDraft(moduleKey: string): void {
  try {
    window.localStorage.removeItem(draftStorageKey(moduleKey))
  } catch {
    // ignore
  }
}

export function hasMeaningfulValues(values: Record<string, string>): boolean {
  return Object.values(values).some((value) => String(value ?? '').trim() !== '')
}

export function shortKey(key: string): string {
  if (!key) return ''
  return key.length <= 18 ? key : `${key.slice(0, 10)}…${key.slice(-6)}`
}
