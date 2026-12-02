<template>
  <section class="seating-desk" data-testid="seating-desk" :data-mode="mode">
    <header class="sd-header">
      <div>
        <h3 class="sd-title">
          同行家庭答复 · 候补转正接待台
          <span class="sd-badge">王家 8/9 桌验收场景</span>
        </h3>
        <p class="sd-desc">
          宾客名册在同行家庭到场答复补齐后办理候补转正；餐饮桌次以家庭落桌回执关联实际桌号并锁定出餐数。
          家庭状态沿「答复中 → 等席 → 拆桌待确认 → 已落桌 → 已通知」流转，交班可从待办恢复。
        </p>
      </div>
      <div class="sd-actions">
        <button class="btn" type="button" data-testid="seating-reload" :disabled="loading" @click="reload">
          {{ loading ? '刷新中…' : '刷新数据' }}
        </button>
        <button class="btn primary" type="button" data-testid="btn-reset" :disabled="busy !== ''" @click="onReset">
          重置王家演练场景
        </button>
      </div>
    </header>

    <p v-if="banner" class="sd-banner" :class="banner.ok ? 'ok' : 'error'" role="status" data-testid="flow-banner">
      {{ banner.message }}
    </p>
    <p v-if="loadError" class="sd-banner error" role="alert">{{ loadError }}</p>

    <template v-if="state">
      <div class="sd-kpis">
        <div class="sd-kpi" :class="state.consistency.consistent ? 'good' : 'bad'" data-testid="consistency-kpi">
          <span>名册/席位/餐数一致性</span>
          <strong>{{ state.consistency.consistent ? '全部一致' : '存在异常' }}</strong>
        </div>
        <div class="sd-kpi">
          <span>交班未办完申请</span>
          <strong data-testid="handover-count">{{ state.handover.pending_count }} 户</strong>
        </div>
        <div class="sd-kpi">
          <span>王家锁定餐数</span>
          <strong data-testid="wang-meal-kpi">{{ wang?.receipt?.meal_count ?? '未锁定' }}</strong>
        </div>
        <div class="sd-kpi">
          <span>王家通知实际桌号</span>
          <strong data-testid="wang-tables-kpi">
            {{ wang?.notice?.tables.join('、') || planTables.join('、') || '未发通知' }}
          </strong>
        </div>
        <div class="sd-kpi">
          <span>全场回执后厨餐数</span>
          <strong>{{ state.kitchen.total_meal_count }} 份</strong>
        </div>
      </div>

      <div class="sd-checklist" data-testid="acceptance-checklist">
        <span v-for="item in checklist" :key="item.key" class="sd-check" :class="{ done: item.done }">
          <span class="sd-check-icon">{{ item.done ? '✓' : '○' }}</span>{{ item.label }}
        </span>
      </div>

      <div class="sd-grid">
        <div class="sd-col-main">
          <!-- 交班待办 -->
          <article class="sd-card" data-testid="handover-panel">
            <h4>接待交班 · 未办完申请</h4>
            <p class="sd-card-hint">{{ state.handover.desk_activity }}</p>
            <div v-if="!state.handover.pending.length" class="sd-empty">所有家庭申请均已办完，交班无遗留。</div>
            <ul v-else class="sd-handover-list">
              <li v-for="item in state.handover.pending" :key="item.family_id" class="sd-handover-item">
                <div class="sd-handover-main">
                  <div class="sd-handover-title">
                    <strong>{{ item.family_name }}</strong>
                    <StatusChip :status="item.status" />
                    <span class="sd-muted">{{ item.progress_text }}</span>
                  </div>
                  <p class="sd-handover-next">下一步：{{ item.suggested_next_action }}</p>
                  <p v-if="item.last_result" class="sd-last-result">
                    上次办理：{{ item.last_result.action }} · {{ item.last_result.actor }} — {{ item.last_result.summary }}
                  </p>
                </div>
                <button v-if="item.family_id === MAIN_FAMILY" class="btn" type="button"
                        data-testid="goto-wang" @click="scrollToWang">前往办理</button>
              </li>
            </ul>
          </article>

          <!-- 王家主线办理卡 -->
          <article v-if="wang" :id="`seating-family-${wang.id}`" class="sd-card sd-family-card"
                   data-testid="family-F-WANG" :data-status="wang.status">
            <header class="sd-family-head">
              <div>
                <h4>{{ wang.name }}（{{ wang.application_no }}）</h4>
                <p class="sd-muted">
                  家庭联系人：{{ wang.contact_name }}（{{ wang.contact_guest_id }}）｜
                  应到 {{ wang.expected_count }} 人｜{{ wang.progress_text }}
                </p>
              </div>
              <StatusChip :status="wang.status" large />
            </header>

            <table class="data-table sd-member-table">
              <thead>
                <tr><th>宾客</th><th>身份</th><th>答复</th><th>宾客状态</th><th>落桌位置</th><th>操作</th></tr>
              </thead>
              <tbody>
                <tr v-for="m in wang.members" :key="m.guest_id" :data-testid="`wang-member-${m.guest_id}`">
                  <td>{{ m.name }}</td>
                  <td>{{ m.role }}</td>
                  <td>{{ replyLabel(m.reply) }}<span v-if="m.replied_at" class="sd-muted">（{{ m.replied_at.slice(5) }}）</span></td>
                  <td><StatusChip :status="m.status" /></td>
                  <td>{{ m.seat ? `${m.seat.table_no}桌 ${m.seat.seat_no}号` : '—' }}</td>
                  <td class="row-actions">
                    <button v-if="m.guest_id === THIRD_GUEST && m.reply === 'pending'"
                            class="link" type="button" data-testid="btn-third-reply"
                            :disabled="busy !== ''" @click="onThirdReply">
                      登记迟到补报（出席）
                    </button>
                    <button v-else-if="m.guest_id === 'G-WANG-1'"
                            class="link" type="button" data-testid="btn-repeat-reply"
                            :disabled="busy !== ''" @click="onRepeatWang1">
                      重复提交答复（幂等）
                    </button>
                    <span v-else class="sd-muted">—</span>
                  </td>
                </tr>
              </tbody>
            </table>

            <!-- 办理人选择 -->
            <div class="sd-actor-bar">
              <label>
                当前办理人
                <select v-model="actorChoice" data-testid="actor-select">
                  <option v-for="opt in actorOptions" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
                </select>
              </label>
              <button v-if="wang.status === '等席'" class="btn primary" type="button"
                      data-testid="btn-convert" :disabled="busy !== ''" @click="onConvert">
                {{ busy === 'convert' ? '办理中…' : '候补转正 · 生成落桌方案' }}
              </button>
              <span v-if="wang.status === '答复中'" class="sd-hint">
                王家尚有成员未答复，答复补齐后才能处理候补（第三人王小满迟到补报）。
              </span>
            </div>

            <!-- 待接受的拆桌/落桌方案 -->
            <div v-if="wang.pending_plan" class="sd-plan" data-testid="wang-plan">
              <h5>
                落桌方案 {{ wang.pending_plan.plan_no }}
                <span class="sd-tag" :class="wang.pending_plan.split ? 'warn' : 'info'">
                  {{ wang.pending_plan.split ? '跨桌拆桌' : '单桌' }}
                </span>
              </h5>
              <p class="sd-card-hint">{{ wang.pending_plan.reason }}</p>
              <div class="sd-plan-lines">
                <div v-for="line in wang.pending_plan.items" :key="line.table_no" class="sd-plan-line"
                     :data-testid="`plan-table-${line.table_no}`">
                  <strong>{{ line.table_no }} 桌 · {{ line.meal_count }} 席</strong>
                  <span>{{ line.member_names.join('、') }}（{{ line.seat_labels.join('、') }}）</span>
                </div>
              </div>
              <p class="sd-auth-rule">
                拆桌安排只有<strong>家庭联系人</strong>或<strong>接待</strong>可以接受；
                临时占位接待仅能办理被授权代班的家庭，不能代表另一户确认。
              </p>
              <div class="sd-probe-row">
                <button class="btn" type="button" data-testid="btn-accept-temp"
                        :disabled="busy !== ''" @click="onAcceptTemp">
                  临时接待周敏尝试确认（应被拒绝）
                </button>
                <button class="btn" type="button" data-testid="btn-accept-contact"
                        :disabled="busy !== ''" @click="onAcceptContact">
                  王建国（联系人）接受拆桌
                </button>
                <button class="btn primary" type="button" data-testid="btn-accept-lin"
                        :disabled="busy !== ''" @click="onAcceptLin">
                  林岚（正式接待）接受拆桌
                </button>
                <button class="btn primary" type="button" data-testid="btn-accept-current"
                        :disabled="busy !== ''" @click="onAcceptCurrent">
                  用下拉所选办理人接受
                </button>
              </div>
            </div>

            <!-- 已锁定回执 -->
            <div v-if="wang.receipt" class="sd-receipt" data-testid="wang-receipt">
              <h5>家庭落桌回执 {{ wang.receipt.receipt_no }}
                <span class="sd-tag ok">已锁定 {{ wang.receipt.meal_count }} 餐</span>
                <span class="sd-muted">确认人：{{ wang.receipt.confirmed_by?.name }}（{{ wang.receipt.confirmed_by?.role }}）</span>
              </h5>
              <div class="sd-plan-lines">
                <div v-for="line in wang.receipt.tables" :key="line.table_no" class="sd-plan-line receipt-line"
                     :data-testid="`receipt-table-${line.table_no}`">
                  <strong>实际出餐桌号：{{ line.table_no }} 桌 · {{ line.meal_count }} 份</strong>
                  <span>{{ line.member_names.join('、') }}（{{ line.seat_labels.join('、') }}）</span>
                </div>
              </div>
              <div class="sd-receipt-actions">
                <button v-if="!wang.notice" class="btn primary" type="button" data-testid="btn-notice"
                        :disabled="busy !== ''" @click="onSendNotice">
                  {{ busy === 'notice' ? '发送中…' : '接待发送落桌通知' }}
                </button>
                <button v-else class="btn" type="button" data-testid="btn-resend-notice"
                        :disabled="busy !== ''" @click="onResendNotice">
                  重发落桌通知（找回上次结果）
                </button>
                <button v-if="wang.receipt.kitchen_status !== '已确认'" class="btn" type="button"
                        data-testid="btn-kitchen-wang" :disabled="busy !== ''" @click="onKitchenWang">
                  后厨确认王家餐数
                </button>
                <span v-else class="sd-tag ok" data-testid="wang-kitchen-confirmed">
                  后厨已确认 {{ wang.receipt.meal_count }} 份（{{ wang.receipt.kitchen_confirmed_at }}）
                </span>
              </div>
            </div>

            <!-- 落桌通知内容 -->
            <div v-if="wang.notice" class="sd-notice" data-testid="wang-notice">
              <h5>落桌通知 {{ wang.notice.notice_no }}
                <span class="sd-tag" :class="wang.notice.status === '已发送' ? 'ok' : 'warn'">
                  {{ wang.notice.status }} · 第 {{ wang.notice.send_count }} 次发送
                </span>
              </h5>
              <p class="sd-notice-content" data-testid="notice-content">{{ wang.notice.content }}</p>
              <p class="sd-muted">发送人：{{ wang.notice.sent_by || '—' }}｜发送时间：{{ wang.notice.sent_at || '—' }}</p>
            </div>
          </article>

          <!-- 其他家庭名册摘要 -->
          <article class="sd-card">
            <h4>名册中其他同行家庭（已办完或在途）</h4>
            <div class="table-scroll sd-other-scroll">
              <table class="data-table">
                <thead>
                  <tr><th>家庭</th><th>联系人</th><th>状态</th><th>答复进度</th><th>回执餐数/桌号</th><th>通知</th></tr>
                </thead>
                <tbody>
                  <tr v-for="f in otherFamilies" :key="f.id" :data-testid="`family-row-${f.id}`">
                    <td>{{ f.name }}</td>
                    <td>{{ f.contact_name }}</td>
                    <td><StatusChip :status="f.status" /></td>
                    <td>{{ f.progress_text }}</td>
                    <td>
                      <template v-if="f.receipt">
                        {{ f.receipt.meal_count }} 份 / {{ f.receipt.tables.map((t) => `${t.table_no}桌`).join('、') }}
                      </template>
                      <span v-else>—</span>
                    </td>
                    <td>{{ f.notice ? f.notice.status : '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </article>
        </div>

        <div class="sd-col-side">
          <!-- 桌次台账 -->
          <article class="sd-card" data-testid="table-ledger">
            <h4>餐饮桌次 · 席位台账</h4>
            <p class="sd-card-hint">
              8 桌两席退回（7、8 号，李家退回）；9 桌一席空着（10 号）。
              席位状态随方案/回执流转，未确认成员只停留在 proposed，不进入后厨餐数。
            </p>
            <div class="sd-legend">
              <span><i class="sd-cell-dot allocated"></i>已分配</span>
              <span><i class="sd-cell-dot proposed"></i>方案预占</span>
              <span><i class="sd-cell-dot returned"></i>退回可落</span>
              <span><i class="sd-cell-dot free"></i>空席</span>
            </div>
            <div class="sd-table-grid">
              <div v-for="t in state.tables" :key="t.table_no" class="sd-table-card"
                   :class="{ hot: t.table_no === 8 || t.table_no === 9 }"
                   :data-testid="`table-card-${t.table_no}`">
                <header>
                  <strong>{{ t.table_no }} 桌</strong>
                  <span class="sd-muted">
                    占{{ t.counts.allocated ?? 0 }}
                    <template v-if="t.counts.proposed"> / 预占{{ t.counts.proposed }}</template>
                    <template v-if="t.counts.returned"> / 退{{ t.counts.returned }}</template>
                    <template v-if="t.counts.free"> / 空{{ t.counts.free }}</template>
                  </span>
                </header>
                <div class="sd-seat-grid">
                  <span v-for="seat in t.seats" :key="seat.seat_no"
                        class="sd-seat" :class="seat.state"
                        :title="seatTitle(t.table_no, seat)"
                        :data-testid="`seat-${t.table_no}-${seat.seat_no}`">
                    {{ seat.seat_no }}
                  </span>
                </div>
              </div>
            </div>
          </article>

          <!-- 后厨餐数 -->
          <article class="sd-card" data-testid="kitchen-panel">
            <h4>后厨 · 按落桌回执确认餐数</h4>
            <div class="sd-kitchen-summary">
              <div><span>全场锁定</span><strong>{{ state.kitchen.total_meal_count }} 份</strong></div>
              <div><span>8 桌</span><strong>{{ state.kitchen.by_table['8'] ?? 0 }} 份</strong></div>
              <div><span>9 桌</span><strong>{{ state.kitchen.by_table['9'] ?? 0 }} 份</strong></div>
            </div>
            <ul class="sd-kitchen-list">
              <li v-for="r in wangKitchenReceipts" :key="r.receipt_no"
                  :data-testid="`kitchen-receipt-${r.receipt_no}`">
                <div>
                  <strong>{{ r.family_name }} · {{ r.receipt_no }}</strong>
                  <span class="sd-muted">
                    {{ r.meal_count }} 份（{{ r.tables.map((t) => `${t.table_no}桌${t.meal_count}`).join(' / ') }}）
                  </span>
                </div>
                <StatusChip :status="r.kitchen_status === '已确认' ? '已落桌' : '等席'" />
              </li>
            </ul>
            <button class="btn primary" type="button" data-testid="btn-kitchen-all"
                    :disabled="busy !== ''" @click="onKitchenAll">
              后厨确认全部待确认回执
            </button>
          </article>

          <!-- 办理流水 -->
          <article class="sd-card">
            <h4>办理流水 · 上次结果可查</h4>
            <ol class="sd-log-list" data-testid="flow-logs">
              <li v-for="log in [...state.logs].reverse().slice(0, 24)" :key="log.id"
                  :class="{ wang: log.family_id === MAIN_FAMILY }">
                <div class="sd-log-head">
                  <strong>{{ log.action }}</strong>
                  <span class="sd-muted">{{ log.at }} · {{ log.actor }}</span>
                </div>
                <p>{{ log.summary }}</p>
              </li>
            </ol>
          </article>
        </div>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  acceptArrangement,
  confirmKitchen,
  convertWaitlist,
  loadSeatingState,
  resetSeatingScenario,
  sendSeatingNotice,
  submitGuestReply,
  submitRepeatReply,
  type ActorPayload,
  type FamilyView,
  type FlowResult,
  type SeatingState,
} from '@/api/seating'
import StatusChip from './StatusChip.vue'

const props = defineProps<{ mode?: string }>()

const MAIN_FAMILY = 'F-WANG'
const THIRD_GUEST = 'G-WANG-3'

const ACTOR_TEMP: ActorPayload = { actor_id: 'STF-ZHOU', operator: '周敏', role: '接待' }
const ACTOR_CONTACT: ActorPayload = { actor_id: 'G-WANG-1', operator: '王建国', role: '家庭联系人' }
const ACTOR_LIN: ActorPayload = { actor_id: 'STF-LIN', operator: '林岚', role: '接待' }
const ACTOR_KITCHEN: ActorPayload = { actor_id: 'STF-KITCHEN', operator: '老陈', role: '后厨' }

const state = ref<SeatingState | null>(null)
const loading = ref(false)
const busy = ref('')
const banner = ref<{ ok: boolean; message: string } | null>(null)
const loadError = ref('')
const actorChoice = ref('STF-LIN')

const wang = computed<FamilyView | null>(
  () => state.value?.families.find((f) => f.id === MAIN_FAMILY) ?? null,
)
const otherFamilies = computed<FamilyView[]>(
  () => (state.value?.families ?? []).filter((f) => f.id !== MAIN_FAMILY),
)
const planTables = computed<number[]>(() => wang.value?.pending_plan?.items.map((i) => i.table_no) ?? [])
const wangKitchenReceipts = computed(
  () => state.value?.kitchen.by_receipt.filter((r) => r.family_id === MAIN_FAMILY) ?? [],
)

const actorOptions = computed<Array<{ value: string; label: string; payload: ActorPayload }>>(() => {
  const options: Array<{ value: string; label: string; payload: ActorPayload }> = []
  for (const staff of state.value?.staff ?? []) {
    options.push({
      value: staff.id,
      label: `${staff.name}（${staff.role}·${staff.kind}）`,
      payload: { actor_id: staff.id, operator: staff.name, role: staff.role },
    })
  }
  const contact = wang.value
  if (contact && !options.some((o) => o.value === contact.contact_guest_id)) {
    options.push({
      value: contact.contact_guest_id,
      label: `${contact.contact_name}（王家家庭联系人）`,
      payload: {
        actor_id: contact.contact_guest_id,
        operator: contact.contact_name,
        role: '家庭联系人',
      },
    })
  }
  return options
})

const checklist = computed(() => {
  const w = wang.value
  const logs = state.value?.logs ?? []
  const tempDenied = logs.some(
    (l) => l.family_id === MAIN_FAMILY && l.action === '拆桌确认被拒' && l.summary.includes('周敏'),
  )
  const tables = w?.receipt?.tables.map((t) => t.table_no)
    ?? w?.pending_plan?.items.map((i) => i.table_no) ?? []
  return [
    {
      key: 'reply',
      label: '第三人迟到补报已登记，答复补齐 3/3',
      done: !!w && w.members.find((m) => m.guest_id === THIRD_GUEST)?.reply !== 'pending',
    },
    {
      key: 'plan',
      label: '候补转正撞上 8桌两席退回 + 9桌一空席，生成 8+9 拆桌方案',
      done: tables.includes(8) && tables.includes(9),
    },
    { key: 'deny', label: '临时占位接待周敏代表王家确认被权限拦截', done: tempDenied },
    {
      key: 'accept',
      label: '联系人/正式接待接受拆桌，回执锁定 3 餐',
      done: !!w?.receipt?.locked && w.receipt.meal_count === 3,
    },
    {
      key: 'notice',
      label: '接待发出落桌通知，实际桌号 8、9',
      done: !!w?.notice && w.notice.tables.join(',') === '8,9',
    },
    {
      key: 'resend',
      label: '重发找回上次结果且不重复占座',
      done: (w?.notice?.send_count ?? 0) >= 2
        || logs.some((l) => l.family_id === MAIN_FAMILY && l.action === '重发落桌通知'),
    },
    {
      key: 'kitchen',
      label: '后厨确认王家餐数 3（8桌2 / 9桌1）',
      done: wangKitchenReceipts.value.some((r) => r.meal_count === 3 && r.kitchen_status === '已确认'),
    },
    { key: 'consistency', label: '家庭人数/宾客状态/席位/餐数完全一致', done: !!state.value?.consistency.consistent },
  ]
})

function replyLabel(reply: string): string {
  if (reply === 'attending') return '已答复出席'
  if (reply === 'declined') return '已答复缺席'
  return '待答复'
}

function seatTitle(tableNo: number, seat: { seat_no: number; state: string; guest_name?: string; returned_by?: string; return_reason?: string }): string {
  const base = `${tableNo}桌 ${seat.seat_no}号 · ${seat.state}`
  if (seat.guest_name) return `${base} · ${seat.guest_name}`
  if (seat.returned_by) return `${base} · ${seat.returned_by} 退回：${seat.return_reason ?? ''}`
  return base
}

function actorPayloadForChoice(): ActorPayload {
  return actorOptions.value.find((o) => o.value === actorChoice.value)?.payload ?? { actor_id: actorChoice.value }
}

async function reload() {
  loading.value = true
  loadError.value = ''
  try {
    state.value = await loadSeatingState()
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : '接待台数据读取失败'
  } finally {
    loading.value = false
  }
}

async function runAction(key: string, task: () => Promise<FlowResult>): Promise<FlowResult | null> {
  busy.value = key
  banner.value = null
  try {
    const result = await task()
    banner.value = {
      ok: result.ok,
      message: result.message || (result.ok ? '办理完成' : '办理未通过校验'),
    }
    await reload()
    return result
  } catch (error) {
    banner.value = { ok: false, message: error instanceof Error ? error.message : '操作失败' }
    return null
  } finally {
    busy.value = ''
  }
}

function onThirdReply() {
  void runAction('reply-third', () => submitGuestReply(MAIN_FAMILY, {
    guest_id: THIRD_GUEST, attending: true, ...actorPayloadForChoice(),
  }))
}

function onRepeatWang1() {
  void runAction('repeat-reply', () => submitRepeatReply(MAIN_FAMILY, {
    guest_id: 'G-WANG-1', ...ACTOR_CONTACT,
  }))
}

function onConvert() {
  void runAction('convert', () => convertWaitlist(MAIN_FAMILY, actorPayloadForChoice()))
}

function onAcceptTemp() {
  void runAction('accept-temp', () => acceptArrangement(MAIN_FAMILY, ACTOR_TEMP))
}

function onAcceptContact() {
  void runAction('accept-contact', () => acceptArrangement(MAIN_FAMILY, ACTOR_CONTACT))
}

function onAcceptLin() {
  void runAction('accept-lin', () => acceptArrangement(MAIN_FAMILY, ACTOR_LIN))
}

function onAcceptCurrent() {
  void runAction('accept-current', () => acceptArrangement(MAIN_FAMILY, actorPayloadForChoice()))
}

function onSendNotice() {
  void runAction('notice', () => sendSeatingNotice(MAIN_FAMILY, ACTOR_LIN))
}

function onResendNotice() {
  void runAction('resend', () => sendSeatingNotice(MAIN_FAMILY, ACTOR_LIN, true))
}

function onKitchenWang() {
  void runAction('kitchen-wang', () => confirmKitchen({ family_id: MAIN_FAMILY, ...ACTOR_KITCHEN }))
}

function onKitchenAll() {
  void runAction('kitchen-all', () => confirmKitchen({ ...ACTOR_KITCHEN }))
}

async function onReset() {
  busy.value = 'reset'
  banner.value = null
  try {
    const result = await resetSeatingScenario()
    state.value = result.state
    banner.value = { ok: true, message: result.message || '场景已重置' }
  } catch (error) {
    banner.value = { ok: false, message: error instanceof Error ? error.message : '重置失败' }
  } finally {
    busy.value = ''
  }
}

function scrollToWang() {
  document.getElementById(`seating-family-${MAIN_FAMILY}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

onMounted(reload)

// 供模板使用 props（mode 决定在哪个模块页展示，逻辑相同）。
void props
</script>

<style scoped>
.seating-desk {
  margin: 18px 0 26px;
  padding: 16px;
  background: #fff;
  border: 1px solid var(--border, #cfdbd5);
  border-radius: 14px;
  box-shadow: 0 10px 30px rgb(25 46 39 / 6%);
}
.sd-header { display: flex; justify-content: space-between; gap: 14px; align-items: flex-start; flex-wrap: wrap; }
.sd-title { margin: 0; font-size: 19px; color: #163e32; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.sd-badge { font-size: 12px; font-weight: 600; color: #7a4a12; background: #fdf0dc; border: 1px solid #e8c98f; border-radius: 999px; padding: 2px 10px; }
.sd-desc { margin: 6px 0 0; font-size: 12.5px; color: var(--muted, #50665e); line-height: 1.7; max-width: 920px; }
.sd-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.sd-banner { margin: 12px 0 0; padding: 10px 14px; border-radius: 8px; font-size: 13px; line-height: 1.6; }
.sd-banner.ok { background: #e9f5ec; border: 1px solid #b7dcc0; color: #1d5c33; }
.sd-banner.error { background: #fdecea; border: 1px solid #f3b8b2; color: #b42318; }
.sd-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin: 14px 0; }
.sd-kpi { background: #f4f8f5; border: 1px solid #dce7df; border-radius: 10px; padding: 10px 12px; display: flex; flex-direction: column; gap: 4px; }
.sd-kpi span { font-size: 12px; color: var(--muted, #50665e); }
.sd-kpi strong { font-size: 18px; color: #163e32; font-family: 'IBM Plex Mono', monospace; }
.sd-kpi.good { border-color: #9cc9aa; background: #eef8f1; }
.sd-kpi.bad { border-color: #e3a39c; background: #fdf0ef; }
.sd-checklist { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }
.sd-check { display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; color: #6b7c74; background: #f6f8f6; border: 1px solid #e2e9e4; border-radius: 999px; padding: 5px 12px; }
.sd-check.done { color: #1d5c33; background: #e9f5ec; border-color: #b7dcc0; }
.sd-check-icon { font-weight: 700; }
.sd-grid { display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(320px, 1fr); gap: 14px; align-items: start; }
.sd-col-main, .sd-col-side { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.sd-card { background: #fff; border: 1px solid #e2e9e4; border-radius: 12px; padding: 14px; }
.sd-card h4 { margin: 0 0 8px; font-size: 15.5px; color: #163e32; }
.sd-card h5 { margin: 0 0 8px; font-size: 14px; color: #163e32; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.sd-card-hint { margin: 0 0 10px; font-size: 12.5px; color: var(--muted, #50665e); line-height: 1.7; }
.sd-muted { color: var(--muted, #50665e); font-size: 12px; }
.sd-empty { font-size: 13px; color: var(--muted, #50665e); padding: 10px 0; }
.sd-handover-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.sd-handover-item { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; background: #fbf7ee; border: 1px solid #ecd9b4; border-radius: 10px; padding: 10px 12px; }
.sd-handover-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.sd-handover-next { margin: 6px 0 0; font-size: 12.5px; color: #7a4a12; }
.sd-last-result { margin: 6px 0 0; font-size: 12px; color: var(--muted, #50665e); line-height: 1.6; }
.sd-family-card { border-color: #bcd3c4; box-shadow: 0 6px 20px rgb(22 62 50 / 8%); }
.sd-family-head { display: flex; justify-content: space-between; gap: 10px; align-items: flex-start; flex-wrap: wrap; margin-bottom: 10px; }
.sd-family-head h4 { margin: 0 0 4px; }
.sd-member-table { margin-bottom: 10px; }
.sd-actor-bar { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; margin: 10px 0; }
.sd-actor-bar label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted, #50665e); }
.sd-actor-bar select { min-height: 38px; border: 1px solid #9eafa4; border-radius: 6px; padding: 6px 8px; font: inherit; background: #fff; min-width: 220px; }
.sd-hint { font-size: 12.5px; color: #7a4a12; background: #fdf0dc; border-radius: 6px; padding: 8px 10px; }
.sd-plan, .sd-receipt, .sd-notice { border-radius: 10px; padding: 12px; margin-top: 10px; }
.sd-plan { background: #fdf8ef; border: 1px dashed #d8b26a; }
.sd-receipt { background: #f1f8f3; border: 1px solid #a9d2b6; }
.sd-notice { background: #f3f6fb; border: 1px solid #b9cbe6; }
.sd-tag { display: inline-flex; align-items: center; font-size: 11.5px; font-weight: 600; border-radius: 999px; padding: 2px 9px; background: #e7ede9; color: #41564c; }
.sd-tag.ok { background: #dff0e4; color: #1d5c33; }
.sd-tag.warn { background: #fbe6c8; color: #8a5410; }
.sd-tag.info { background: #e2ecfb; color: #1d4e89; }
.sd-plan-lines { display: flex; flex-direction: column; gap: 6px; margin: 8px 0; }
.sd-plan-line { display: flex; flex-direction: column; gap: 2px; background: #fff; border: 1px solid #e6e0d2; border-radius: 8px; padding: 8px 10px; font-size: 13px; }
.receipt-line { border-color: #c4ddcd; }
.sd-auth-rule { font-size: 12.5px; color: #6b4a1f; background: #fff7e8; border-left: 3px solid #d8b26a; padding: 8px 10px; border-radius: 0 6px 6px 0; line-height: 1.7; margin: 8px 0; }
.sd-probe-row { display: flex; gap: 8px; flex-wrap: wrap; }
.sd-receipt-actions { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-top: 8px; }
.sd-notice-content { margin: 8px 0; font-size: 13.5px; line-height: 1.9; color: #23382f; background: #fff; border-radius: 8px; padding: 10px 12px; border: 1px solid #d3deea; }
.sd-other-scroll { max-height: 280px; }
.sd-legend { display: flex; gap: 12px; flex-wrap: wrap; font-size: 12px; color: var(--muted, #50665e); margin-bottom: 10px; }
.sd-legend span { display: inline-flex; align-items: center; gap: 5px; }
.sd-cell-dot { width: 12px; height: 12px; border-radius: 3px; display: inline-block; }
.sd-cell-dot.allocated, .sd-seat.allocated { background: #2f7d52; }
.sd-cell-dot.proposed, .sd-seat.proposed { background: #e0a93e; }
.sd-cell-dot.returned, .sd-seat.returned { background: #3d7bd1; }
.sd-cell-dot.free, .sd-seat.free { background: #eef1ef; border: 1px dashed #b6c2ba; }
.sd-table-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
.sd-table-card { border: 1px solid #e2e9e4; border-radius: 10px; padding: 9px; background: #fbfdfb; }
.sd-table-card.hot { border-color: #d8b26a; box-shadow: 0 0 0 2px rgb(216 178 106 / 25%); background: #fffdf6; }
.sd-table-card header { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 8px; }
.sd-seat-grid { display: grid; grid-template-columns: repeat(5, 1fr); gap: 4px; }
.sd-seat { aspect-ratio: 1; display: grid; place-items: center; font-size: 11px; border-radius: 5px; color: #33443c; cursor: default; }
.sd-seat.allocated { color: #fff; }
.sd-seat.proposed { color: #5c3d08; font-weight: 700; box-shadow: inset 0 0 0 1px #c98f24; }
.sd-seat.returned { color: #fff; }
.sd-kitchen-summary { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-bottom: 10px; }
.sd-kitchen-summary div { background: #f4f8f5; border-radius: 8px; padding: 8px; display: flex; flex-direction: column; gap: 2px; }
.sd-kitchen-summary span { font-size: 11.5px; color: var(--muted, #50665e); }
.sd-kitchen-summary strong { font-family: 'IBM Plex Mono', monospace; font-size: 17px; color: #163e32; }
.sd-kitchen-list { list-style: none; margin: 0 0 10px; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.sd-kitchen-list li { display: flex; justify-content: space-between; gap: 8px; align-items: center; border: 1px solid #e2e9e4; border-radius: 8px; padding: 8px 10px; }
.sd-kitchen-list li div { display: flex; flex-direction: column; gap: 2px; font-size: 13px; }
.sd-log-list { list-style: none; margin: 0; padding: 0; max-height: 320px; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; }
.sd-log-list li { border-left: 3px solid #cfdbd5; background: #f8faf8; border-radius: 0 8px 8px 0; padding: 8px 10px; }
.sd-log-list li.wang { border-left-color: #175849; background: #f1f7f3; }
.sd-log-head { display: flex; justify-content: space-between; gap: 8px; font-size: 12.5px; flex-wrap: wrap; }
.sd-log-list p { margin: 4px 0 0; font-size: 12.5px; line-height: 1.65; color: #33443c; }
@media (max-width: 1100px) {
  .sd-grid { grid-template-columns: 1fr; }
}
</style>
