<template>
  <div class="modal-backdrop" data-testid="source-verify-modal" @click.self="emit('close')">
    <section class="modal verify-modal" role="dialog" aria-label="北门核验与签收">
      <header class="verify-head">
        <div>
          <h3>北门核验与签收 · 信息源编号 {{ row.id }}</h3>
          <p class="verify-sub">
            {{ row['源名称'] ?? '—' }}<template v-if="stationCode">（站务编号 {{ stationCode }}）</template>
            · 当前状态：{{ row.status }} / 核验：{{ row['核验状态'] || '未核验' }}
          </p>
        </div>
        <button class="btn ghost" type="button" data-testid="close-verify" @click="emit('close')">关闭</button>
      </header>

      <div class="verify-actions">
        <button
          class="btn primary"
          type="button"
          data-testid="handoff-verify"
          :disabled="busy"
          @click="handoff"
        >
          移交为待核验
        </button>
        <span class="verify-hint">把原登记（编号 {{ row.id }}，同一笔）交给核验岗联系北门</span>
      </div>

      <p class="reconcile-line" data-testid="reconcile-summary">
        北门通话共 {{ summary.total }} 通；已签收 {{ summary.signed }} 通；
        <strong :class="{ 'owing': summary.pending_signoff > 0 }">欠一次签收 {{ summary.pending_signoff }} 通</strong>
      </p>

      <div class="calls-block">
        <h4>北门实际接到的电话（按受理编号 {{ row.id }} 归集）</h4>
        <div v-if="loadingCalls" class="verify-muted">通话记录读取中…</div>
        <ul v-else-if="calls.length" class="call-list" data-testid="calls-list">
          <li v-for="call in calls" :key="call.id" class="call-item" :data-testid="`call-item-${call.id}`">
            <div class="call-main">
              <span class="call-id">通话 C{{ call.id }}</span>
              <span class="call-target">{{ call.callee }}<template v-if="call.phone"> · {{ call.phone }}</template></span>
              <span class="call-meta">{{ call.called_at || '时间未登记' }} · {{ call.purpose }}</span>
            </div>
            <div class="call-sign">
              <span
                class="sign-badge"
                :class="call.signoff_state === '已签收' ? 'signed' : 'pending'"
                :data-testid="`call-sign-state-${call.id}`"
              >{{ call.signoff_state }}</span>
              <span v-if="call.signoff_state === '已签收'" class="sign-receipt">
                回执 {{ call.signoff_receipt }}<template v-if="call.signed_at"> · {{ call.signed_at }}</template>
              </span>
              <button
                v-if="call.signoff_state !== '已签收'"
                class="btn"
                type="button"
                :data-testid="`signoff-call-${call.id}`"
                :disabled="busy"
                @click="doSignoff(call.id)"
              >
                补签收
              </button>
            </div>
          </li>
        </ul>
        <p v-else class="verify-muted" data-testid="calls-empty">
          还没有登记北门通话。核验岗凭本受理号联系北门后，在此登记那通电话。
        </p>
      </div>

      <form class="call-form" data-testid="call-form" @submit.prevent="submitCall">
        <h4>登记北门联络电话</h4>
        <label class="create-field">
          <span>北门联络处电话</span>
          <input v-model="form.phone" data-testid="call-phone" placeholder="例如 010-66668888" />
        </label>
        <label class="create-field">
          <span>联络对象</span>
          <input v-model="form.callee" data-testid="call-callee" />
        </label>
        <label class="create-field">
          <span>事由</span>
          <input v-model="form.purpose" data-testid="call-purpose" :placeholder="`核验信息源「${row['源名称'] ?? ''}」`" />
        </label>
        <div class="page-actions">
          <button class="btn primary" type="submit" data-testid="submit-call" :disabled="busy">
            {{ submittingCall ? '登记中…' : '登记这通电话' }}
          </button>
          <span v-if="callMessage" class="inline-message" :class="callOk ? 'ok' : 'error-text'" data-testid="call-message">
            {{ callMessage }}
          </span>
        </div>
      </form>

      <p v-if="errorMessage" class="error-text" data-testid="verify-error">{{ errorMessage }}</p>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { logSourceCall, runAction, signoffCall, listSourceCalls } from '@/api/backend-service'
import type { CallRecord, CallSummary, EntryRow } from '@/data/types'

const props = defineProps<{ row: EntryRow }>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'changed'): void
}>()

const calls = ref<CallRecord[]>([])
const loadingCalls = ref(false)
const busy = ref(false)
const submittingCall = ref(false)
const errorMessage = ref('')
const callMessage = ref('')
const callOk = ref(false)
const form = ref({
  phone: '',
  callee: '北门联络处',
  purpose: `核验信息源「${String(props.row['源名称'] ?? '')}」（编号 ${props.row.id}）`,
})

const summary = computed<CallSummary>(() => ({
  total: calls.value.length,
  pending_signoff: calls.value.filter((call) => call.signoff_state !== '已签收').length,
  signed: calls.value.filter((call) => call.signoff_state === '已签收').length,
}))

const stationCode = computed(() => String(props.row.station_code ?? ''))

async function reloadCalls() {
  loadingCalls.value = true
  try {
    const result = await listSourceCalls(props.row.id)
    calls.value = result.calls ?? result.items ?? []
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '通话记录读取失败'
  } finally {
    loadingCalls.value = false
  }
}

async function handoff() {
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await runAction('source', props.row.id, '移交待核验')
    if (!result.ok) throw new Error(result.message)
    emit('changed')
    await reloadCalls()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '移交失败'
  } finally {
    busy.value = false
  }
}

async function submitCall() {
  submittingCall.value = true
  callMessage.value = ''
  errorMessage.value = ''
  try {
    const result = await logSourceCall(props.row.id, { ...form.value })
    if (!result.call) throw new Error(result.message || '通话登记失败')
    callOk.value = result.ok
    callMessage.value = result.message
    await reloadCalls()
    emit('changed')
    form.value.phone = ''
  } catch (error) {
    callOk.value = false
    callMessage.value = error instanceof Error ? error.message : '通话登记失败'
  } finally {
    submittingCall.value = false
  }
}

async function doSignoff(callId: number) {
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await signoffCall(callId)
    if (!result.ok) throw new Error(result.message)
    callOk.value = true
    callMessage.value = result.message
    await reloadCalls()
    emit('changed')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '签收失败'
  } finally {
    busy.value = false
  }
}

onMounted(reloadCalls)
</script>
