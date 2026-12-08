import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  CallListResult,
  CallMutationResult,
  CallRecord,
  CreateResult,
  EntryRow,
  OverviewResult,
  PageResult,
  RecoveryResult,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

/**
 * 登记一笔。idemKey 是“同一张表单”的受理令牌：
 * 首次提交与断网后的重试必须使用同一个 key，服务端只认第一次受理。
 * 同时放在请求体与标准 Idempotency-Key 头里，兼容不同的恢复契约。
 */
export async function createEntry(
  key: string,
  values: Record<string, string>,
  idemKey?: string,
): Promise<CreateResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    headers: idemKey ? { 'Idempotency-Key': idemKey } : undefined,
    body: JSON.stringify({ values, idempotency_key: idemKey ?? null }),
  })
  return (await response.json()) as CreateResult
}

/** 按受理令牌核对本次登记的真实受理状态（未受理 / 已受理）与请求轨迹。 */
export async function recoverSubmission(
  key: string,
  token: string,
  name?: string,
): Promise<RecoveryResult> {
  const query = new URLSearchParams()
  if (name) query.set('name', name)
  const suffix = query.toString() ? `?${query.toString()}` : ''
  const response = await request(`/api/${key}/recovery/${encodeURIComponent(token)}${suffix}`)
  if (!response.ok) throw new Error(`受理状态核对失败（${response.status}）`)
  return (await response.json()) as RecoveryResult
}

/** 恢复后总核对：受理笔、核验状态、北门通话归属与欠签收数。 */
export async function reconcileSource(tokenOrId: string | number, byKey = true): Promise<RecoveryResult> {
  const path = byKey
    ? `/api/source/reconcile/${encodeURIComponent(String(tokenOrId))}`
    : `/api/source/${tokenOrId}/reconcile`
  const response = await request(path)
  if (!response.ok) throw new Error('恢复核对失败')
  return (await response.json()) as RecoveryResult
}

export async function listSourceCalls(entryId: number): Promise<CallListResult> {
  const response = await request(`/api/source/${entryId}/calls`)
  if (!response.ok) throw new Error('北门通话记录读取失败')
  return (await response.json()) as CallListResult
}

export async function logSourceCall(
  entryId: number,
  payload: { phone: string; callee: string; purpose: string; note?: string },
  callKey?: string,
): Promise<CallMutationResult> {
  const response = await request(`/api/source/${entryId}/calls`, {
    method: 'POST',
    headers: callKey ? { 'Idempotency-Key': callKey } : undefined,
    body: JSON.stringify(payload),
  })
  return (await response.json()) as CallMutationResult
}

export async function signoffCall(callId: number, receipt?: string): Promise<CallMutationResult> {
  const response = await request(`/api/calls/${callId}/signoff`, {
    method: 'POST',
    body: JSON.stringify({ receipt: receipt ?? null }),
  })
  return (await response.json()) as CallMutationResult
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return (await response.json()) as ActionResult
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return (await response.json()) as OverviewResult
}

export type { CallRecord }
