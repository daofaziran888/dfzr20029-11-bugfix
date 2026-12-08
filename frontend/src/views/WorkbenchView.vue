<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div v-if="draftBanner" class="draft-banner" :data-testid="draftBanner.testid">
      <div class="draft-banner-text">
        <strong>{{ draftBanner.title }}</strong>
        <span>{{ draftBanner.desc }}</span>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="resume-draft" type="button" @click="resumeDraft">
          {{ draftBanner.primaryLabel }}
        </button>
        <button class="btn ghost" data-testid="discard-draft" type="button" @click="discardDraft">
          放弃并新开
        </button>
      </div>
    </div>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th class="id-column">编号</th>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th v-if="meta.key === 'source'">核验/签收</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="row in rows"
          :key="String(row.id)"
          :data-testid="`row-${row.id}`"
          :data-status="String(row.status)"
          :class="{ 'row-receipt-highlight': highlightId === row.id }"
        >
          <td class="id-cell" :data-testid="`entry-id-${row.id}`">{{ row.id }}</td>
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td v-if="meta.key === 'source'" class="verify-cell">
            <span class="verify-badge" :data-testid="`verify-state-${row.id}`">{{ row['核验状态'] || '未核验' }}</span>
            <span
              v-if="row.call_summary && row.call_summary.pending_signoff > 0"
              class="owing-badge"
              :data-testid="`owing-signoff-${row.id}`"
            >欠签收{{ row.call_summary.pending_signoff }}</span>
          </td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="meta.key === 'source'"
              class="link verify-link"
              type="button"
              :data-testid="`source-verify-${row.id}`"
              @click="openVerify(row)"
            >
              北门核验
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + (meta.key === 'source' ? 4 : 3)" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <section class="modal create-modal" role="dialog" aria-label="登记">
        <!-- 表单视图：断网后原样保留，令牌不变，可反复重试 -->
        <template v-if="modalView === 'form'">
          <h3>登记{{ meta.entity }}</h3>
          <p class="draft-key-line">
            本表单受理令牌：<code data-testid="draft-key">{{ shortKey(draftKey) }}</code>
            <span class="draft-key-hint">（断网重试沿用同一令牌，只认第一次受理）</span>
          </p>
          <form @submit.prevent="submitCreate">
            <label v-for="field in meta.fields" :key="field" class="create-field">
              <span>{{ field }}</span>
              <input
                v-model="createValues[field]"
                :data-testid="`create-${field}`"
                :required="meta.fields.slice(0, 3).includes(field)"
              />
            </label>

            <div
              v-if="probe"
              class="recovery-card"
              :class="probeKind"
              data-testid="recovery-card"
              :data-state="probeKind"
            >
              <template v-if="probeKind === 'loading'">
                <strong>正在核对本表单的受理状态…</strong>
                <span>查询受理令牌对应的首次写入结果。</span>
              </template>
              <template v-else-if="probeKind === 'accepted' && probeRecovery">
                <strong>已受理：首次登记已写入清单，编号 {{ probeRecovery.entry?.id }}</strong>
                <span>断网只丢了回执，没有丢这笔写入。再次点“确认登记/重新提交”只会回放首次结果，不会重复建单；也可以直接查看回执。</span>
                <div v-if="probeSameNames.length" class="collision-inline" data-testid="probe-name-collision">
                  清单中另有同名记录编号 {{ probeSameNames.map((item) => item.id).join('、') }}（不同令牌，属另一笔），本表单回执编号仍是 {{ probeRecovery.entry?.id }}。
                </div>
                <button class="btn" type="button" data-testid="view-recovered-receipt" @click="showReceiptFromProbe">
                  查看受理回执（编号 {{ probeRecovery.entry?.id }}）
                </button>
              </template>
              <template v-else-if="probeKind === 'not-accepted' && probeRecovery">
                <strong>未受理：服务器没有查到本表单的受理记录</strong>
                <span>这次断网发生在写入之前，清单里还没有本笔。点击“重新提交（同一表单）”即可完成首次受理，表单内容不会丢失。</span>
                <div v-if="probeSameNames.length" class="collision-inline" data-testid="probe-name-collision">
                  清单里已有同名记录编号 {{ probeSameNames.map((item) => item.id).join('、') }}，但它的受理令牌与本表单不同，是别人的一笔；本表单提交后会获得自己的编号。
                </div>
              </template>
              <template v-else>
                <strong>暂时无法核对受理状态</strong>
                <span>{{ probeMessage || '网络可能仍未恢复' }}。可恢复网络后点“核对受理状态”，或直接重新提交。</span>
                <button class="btn" type="button" data-testid="check-recovery" :disabled="creating" @click="runProbe()">
                  核对受理状态
                </button>
              </template>
            </div>

            <p v-if="errorMessage" class="error-text" data-testid="create-error">{{ errorMessage }}</p>

            <div class="page-actions">
              <button class="btn" type="button" data-testid="cancel-create" @click="closeCreate">取消</button>
              <button
                class="btn primary"
                data-testid="submit-create"
                type="submit"
                :disabled="creating"
              >
                {{ creating ? '提交中…' : submitLabel }}
              </button>
              <button
                v-if="probe && probeKind !== 'loading'"
                class="btn ghost"
                type="button"
                data-testid="check-recovery"
                :disabled="creating"
                @click="runProbe()"
              >
                核对受理状态
              </button>
              <button
                class="btn ghost"
                type="button"
                data-testid="open-new-form"
                :disabled="creating"
                @click="openCreate"
              >
                另开一笔
              </button>
            </div>
          </form>
        </template>

        <!-- 回执视图：编号与清单行 id 同源同值 -->
        <template v-else-if="modalView === 'receipt' && receipt && receipt.entry">
          <div class="receipt-card" :class="receiptCardClass" data-testid="receipt-card">
            <h3 data-testid="receipt-title">{{ receiptTitle }}</h3>
            <p class="receipt-number-line">
              {{ meta.entity }}编号
              <strong class="receipt-number" data-testid="receipt-number">{{ receipt.entry.id }}</strong>
              <span class="receipt-id-match" data-testid="receipt-list-match">与清单编号一致</span>
            </p>
            <p class="receipt-message" data-testid="receipt-message">{{ receipt.message }}</p>
            <ul class="receipt-fields">
              <li v-for="field in meta.fields" :key="field" v-show="receipt.entry[field] !== '' && receipt.entry[field] != null">
                <span>{{ field }}</span><b>{{ receipt.entry[field] }}</b>
              </li>
            </ul>

            <div v-if="receiptAttempts.length" class="receipt-trail" data-testid="receipt-trail">
              <h4>请求轨迹（可核实首次受理结果）</h4>
              <ol>
                <li v-for="attempt in receiptAttempts" :key="attempt.seq" :data-testid="`attempt-${attempt.seq}`">
                  <code>#{{ attempt.seq }}</code>
                  <span>{{ attempt.at }}</span>
                  <b :class="attempt.outcome === 'accepted' ? 'trail-accepted' : 'trail-replayed'">
                    {{ attempt.outcome === 'accepted' ? '首次受理' : '重试回放' }} → 编号 {{ attempt.entry_id }}
                  </b>
                  <span class="trail-note">{{ attempt.note }}</span>
                </li>
              </ol>
            </div>

            <div v-if="collisionOthers.length" class="collision-warning" data-testid="name-collision">
              清单中另有同名记录编号 {{ collisionOthers.map((item) => item.id).join('、') }}
              （受理令牌不同，经办人可能不同），属于独立的新一笔；本回执只认令牌对应的编号
              {{ receipt.entry.id }}，未按名称顶替。
            </div>

            <div v-if="meta.key === 'source'" class="receipt-source-actions">
              <button class="btn" type="button" data-testid="open-verify-from-receipt" @click="openVerify(receipt.entry as EntryRow)">
                去北门核验 / 签收
              </button>
            </div>

            <div class="page-actions">
              <button class="btn primary" type="button" data-testid="goto-list" @click="viewInList">
                查看清单并定位编号 {{ receipt.entry.id }}
              </button>
              <button class="btn" type="button" data-testid="create-another" @click="openCreate">
                继续登记另一笔
              </button>
              <button class="btn ghost" type="button" data-testid="close-receipt" @click="closeCreate">关闭</button>
            </div>
          </div>
        </template>
      </section>
    </div>

    <SourceVerifyPanel
      v-if="verifyRow"
      :row="verifyRow"
      @close="verifyRow = null"
      @changed="onVerifyChanged"
    />

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  recoverSubmission,
  runAction as applyAction,
} from '@/api/backend-service'
import SourceVerifyPanel from '@/components/SourceVerifyPanel.vue'
import type { CreateResult, EntryRow, RecoveryResult, SameNameOther } from '@/data/types'
import {
  clearDraft,
  createDraftKey,
  hasMeaningfulValues,
  loadDraft,
  saveDraft,
  shortKey,
  type RegistrationDraft,
} from '@/utils/recovery'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const draftKey = ref(createDraftKey())
const modalView = ref<'form' | 'receipt'>('form')
const receipt = ref<CreateResult | null>(null)
const receiptMode = ref<'fresh' | 'recovered' | 'replay'>('fresh')
const highlightId = ref<number | null>(null)
const verifyRow = ref<EntryRow | null>(null)
const draft = ref<RegistrationDraft | null>(loadDraft(props.moduleKey))
const draftBannerDismissed = ref(false)

type ProbeState =
  | { kind: 'loading' }
  | { kind: 'accepted'; recovery: RecoveryResult }
  | { kind: 'not-accepted'; recovery: RecoveryResult }
  | { kind: 'error'; message: string }

const probe = ref<ProbeState | null>(null)
let probeSeq = 0
let highlightTimer: ReturnType<typeof setTimeout> | undefined

const probeKind = computed(() => probe.value?.kind ?? null)
const probeRecovery = computed<RecoveryResult | null>(() => {
  const current = probe.value
  return current && (current.kind === 'accepted' || current.kind === 'not-accepted') ? current.recovery : null
})
const probeMessage = computed(() => (probe.value?.kind === 'error' ? probe.value.message : ''))
const probeSameNames = computed<SameNameOther[]>(() => probeRecovery.value?.same_name_others ?? [])

const collisionOthers = computed<SameNameOther[]>(() => receipt.value?.recovery?.same_name_others ?? [])
const receiptAttempts = computed(() => receipt.value?.attempts ?? receipt.value?.recovery?.attempts ?? [])

const submitLabel = computed(() => {
  if (creating.value) return '提交中…'
  if (probeKind.value === 'not-accepted') return '重新提交（同一表单）'
  if (probeKind.value === 'accepted') return '重试提交（同一表单）'
  if (probeKind.value === 'error') return '重新提交（同一表单）'
  return '确认登记'
})

const receiptTitle = computed(() => {
  if (receiptMode.value === 'replay') return '已受理 · 首次回执补发（同一笔，未重复登记）'
  if (receiptMode.value === 'recovered') return '已受理 · 断网前的首次受理已找回'
  return '登记已受理 · 这是本表单的新一笔'
})

const receiptCardClass = computed(() => ({
  'receipt-fresh': receiptMode.value === 'fresh',
  'receipt-replay': receiptMode.value !== 'fresh',
}))

const draftBanner = computed(() => {
  const current = draft.value
  if (!current || draftBannerDismissed.value || showCreate.value) return null
  if (current.stage === 'accepted' && current.receiptId) {
    return {
      testid: 'draft-receipt-banner',
      title: `上一笔${meta.entity}已受理：编号 ${current.receiptId}`,
      desc: '登记回执与信息源清单针对同一笔写入，两处编号一致，可重新取回完整回执。',
      primaryLabel: '查看回执',
    }
  }
  if (hasMeaningfulValues(current.values)) {
    return {
      testid: 'draft-resume-banner',
      title: '有一笔登记尚未确认受理',
      desc: `表单内容已保留（受理令牌 ${shortKey(current.key)}）。网络恢复后接着办，同一令牌只认第一次受理，不会重复记录。`,
      primaryLabel: '继续恢复登记',
    }
  }
  return null
})

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function blankValues(): Record<string, string> {
  return Object.fromEntries(meta.fields.map((field) => [field, '']))
}

function persistDraft(stage: 'draft' | 'accepted' = 'draft', receiptId?: number) {
  const now = new Date().toISOString()
  const existing = draft.value && draft.value.moduleKey === props.moduleKey ? draft.value : null
  const next: RegistrationDraft = {
    key: draftKey.value,
    moduleKey: props.moduleKey,
    values: { ...createValues.value },
    stage,
    receiptId: receiptId ?? existing?.receiptId,
    createdAt: existing?.createdAt ?? now,
    updatedAt: now,
  }
  draft.value = next
  saveDraft(next)
}

watch(
  createValues,
  () => {
    if (showCreate.value && modalView.value === 'form') persistDraft('draft')
  },
  { deep: true },
)

function openCreate() {
  createValues.value = blankValues()
  draftKey.value = createDraftKey()
  receipt.value = null
  probe.value = null
  errorMessage.value = ''
  receiptMode.value = 'fresh'
  modalView.value = 'form'
  showCreate.value = true
  persistDraft('draft')
}

function closeCreate() {
  showCreate.value = false
}

function discardDraft() {
  clearDraft(props.moduleKey)
  draft.value = null
  draftBannerDismissed.value = true
}

async function resumeDraft() {
  const saved = draft.value
  if (!saved) {
    openCreate()
    return
  }
  const merged = blankValues()
  for (const field of meta.fields) {
    if (saved.values[field] !== undefined) merged[field] = saved.values[field]
  }
  createValues.value = merged
  draftKey.value = saved.key
  receipt.value = null
  probe.value = null
  errorMessage.value = ''
  receiptMode.value = saved.stage === 'accepted' ? 'recovered' : 'fresh'
  modalView.value = 'form'
  showCreate.value = true
  persistDraft(saved.stage, saved.receiptId)
  await runProbe({ showReceiptIfAccepted: saved.stage === 'accepted' })
}

async function runProbe(options: { showReceiptIfAccepted?: boolean } = {}) {
  const seq = ++probeSeq
  probe.value = { kind: 'loading' }
  try {
    const name = String(createValues.value[meta.fields[0]] ?? '').trim()
    const recovery = await recoverSubmission(meta.key, draftKey.value, name || undefined)
    if (seq !== probeSeq) return
    if (recovery.accepted && recovery.entry) {
      probe.value = { kind: 'accepted', recovery }
      if (options.showReceiptIfAccepted) showReceiptFromRecovery(recovery, 'recovered')
    } else {
      probe.value = { kind: 'not-accepted', recovery }
    }
  } catch (error) {
    if (seq !== probeSeq) return
    probe.value = {
      kind: 'error',
      message: error instanceof Error ? error.message : '受理状态核对失败',
    }
  }
}

function showReceiptFromProbe() {
  const current = probe.value
  if (current && current.kind === 'accepted') {
    showReceiptFromRecovery(current.recovery, 'recovered')
  }
}

function showReceiptFromRecovery(recovery: RecoveryResult, mode: 'recovered' | 'replay' = 'recovered') {
  if (!recovery.entry || !recovery.receipt) return
  receiptMode.value = mode
  receipt.value = {
    ok: true,
    message: recovery.receipt.message,
    entry: recovery.entry,
    state: recovery.state,
    replayed: mode === 'replay',
    key: recovery.key,
    receipt: recovery.receipt,
    attempts: recovery.attempts,
    recovery,
  }
  modalView.value = 'receipt'
  probe.value = null
  highlightId.value = recovery.entry.id
  persistDraft('accepted', recovery.entry.id)
  void reload()
  scheduleHighlightClear()
}

async function submitCreate() {
  if (creating.value) return
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value, draftKey.value)
    if (!result.ok) {
      // 业务校验失败：表单与令牌保持不变，可修改后再次提交。
      errorMessage.value = result.message || '登记未通过校验'
      return
    }
    receipt.value = result
    receiptMode.value = result.replayed ? 'replay' : 'fresh'
    modalView.value = 'receipt'
    probe.value = null
    if (result.entry?.id) {
      highlightId.value = result.entry.id
      persistDraft('accepted', result.entry.id)
    }
    await reload()
    scheduleHighlightClear()
  } catch {
    // 网络断开或回执在途中丢失：记录可能已首次受理，自动按令牌核对，表单原样保留。
    await runProbe()
  } finally {
    creating.value = false
  }
}

function scheduleHighlightClear() {
  if (highlightTimer) clearTimeout(highlightTimer)
  highlightTimer = setTimeout(() => {
    highlightId.value = null
  }, 12000)
}

async function viewInList() {
  const id = receipt.value?.entry?.id
  showCreate.value = false
  await reload()
  if (id) {
    highlightId.value = id
    scheduleHighlightClear()
    await nextTick()
    document.querySelector(`[data-testid="row-${id}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
}

function openVerify(row: EntryRow) {
  verifyRow.value = row
}

async function onVerifyChanged() {
  await reload()
  if (verifyRow.value) {
    const fresh = rows.value.find((row) => row.id === verifyRow.value?.id)
    if (fresh) verifyRow.value = fresh
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
    if (verifyRow.value) {
      const fresh = payload.items.find((row) => row.id === verifyRow.value?.id)
      if (fresh) verifyRow.value = fresh
    }
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
