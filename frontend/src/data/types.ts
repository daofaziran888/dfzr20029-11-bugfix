/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  acceptance_key?: string
  核验状态?: string
  station_code?: string
  call_summary?: CallSummary
  [field: string]: string | number | boolean | CallSummary | undefined
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type AttemptRecord = {
  seq: number
  at: string
  outcome: 'accepted' | 'replayed' | string
  result?: string
  entry_id?: number
  note?: string
}

export type Receipt = {
  module: string
  entity: string
  entry_id: number
  编号: number
  message: string
  fields: Record<string, string>
  status?: string
}

export type SameNameOther = {
  id: number
  name: string
  status: string
  owner?: string
  acceptance_key?: string
}

export type CallRecord = {
  id: number
  module: string
  source_id: number
  acceptance_no: string
  station_code: string
  callee: string
  phone: string
  purpose: string
  call_key: string
  called_at: string
  call_state: string
  signoff_state: '待签收' | '已签收' | string
  signoff_receipt: string
  signed_at: string
  note: string
  created_at: string
}

export type CallSummary = {
  total: number
  pending_signoff: number
  signed: number
}

export type RecoveryResult = {
  module: string
  key: string
  state: '未受理' | '已受理' | '受理记录缺失' | string
  classification?: string
  accepted: boolean
  entry: EntryRow | null
  receipt: Receipt | null
  attempts: AttemptRecord[]
  trail?: AttemptRecord[]
  same_name_others: SameNameOther[]
  verification?: {
    核验状态: string
    main_status?: string
    station_code?: string
    call_summary?: CallSummary
    pending_calls?: Array<{
      id: number
      callee: string
      phone: string
      called_at: string
      signoff_state: string
      signoff_receipt: string
    }>
  } | null
  calls?: CallRecord[]
  call_summary?: CallSummary
  ok?: boolean
  reconcile?: {
    acceptance_id: number | null
    station_code: string
    pending_signoff: number
    next_action: string
  }
}

export type CreateResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
  state?: string | null
  replayed?: boolean
  key?: string | null
  receipt?: Receipt | null
  attempts?: AttemptRecord[] | null
  recovery?: RecoveryResult | null
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

export type CallListResult = {
  ok: boolean
  source_id: number
  source_name: string
  calls: CallRecord[]
  items: CallRecord[]
  total: number
  pending_signoff: number
}

export type CallMutationResult = {
  ok: boolean
  message: string
  call: CallRecord | null
  replayed?: boolean
  deduplicated?: boolean
}
