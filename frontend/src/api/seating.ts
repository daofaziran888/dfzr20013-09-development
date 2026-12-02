/** 家庭候补落桌流程接口封装：宾客答复、候补转正、拆桌授权、通知、回执、后厨餐数。 */
import { request } from './client'

export type SeatState = 'allocated' | 'proposed' | 'returned' | 'free'

export type Seat = {
  seat_no: number
  state: SeatState | string
  family_id?: string
  guest_id?: string
  guest_name?: string
  returned_by?: string
  return_reason?: string
}

export type TableInfo = {
  table_no: number
  capacity: number
  area: string
  counts: Record<string, number>
  seats: Seat[]
}

export type GuestMember = {
  guest_id: string
  name: string
  role: string
  reply: 'attending' | 'declined' | 'pending' | string
  replied_at?: string | null
  status: '待回复' | '候补中' | '已落桌' | '已谢绝' | string
  seat: { table_no: number; seat_no: number } | null
}

export type PlanItem = {
  table_no: number
  seat_nos: number[]
  seat_labels: string[]
  member_ids: string[]
  member_names: string[]
  meal_count: number
}

export type SeatingPlan = {
  plan_no: string
  family_id: string
  created_at: string
  split: boolean
  reason: string
  total_seats: number
  items: PlanItem[]
}

export type Receipt = {
  receipt_no: string
  family_id: string
  family_name: string
  contact_name: string
  locked: boolean
  split: boolean
  meal_count: number
  kitchen_status: string
  kitchen_confirmed_at?: string | null
  tables: PlanItem[]
  confirmed_by?: { id: string; name: string; role: string }
}

export type NoticeRecord = {
  notice_no: string
  receipt_no: string
  family_id: string
  family_name: string
  content: string
  tables: number[]
  meal_count: number
  status: string
  sent_at?: string | null
  sent_by?: string | null
  send_count: number
}

export type LogEntry = {
  id: string
  at: string
  family_id: string | null
  action: string
  actor: string
  summary: string
}

export type StaffMember = {
  id: string
  name: string
  role: string
  kind: string
  active: boolean
  delegated_family_ids: string[]
  note?: string
}

export type FamilyView = {
  id: string
  code: string
  name: string
  contact_guest_id: string
  contact_name: string
  expected_count: number
  status: string
  application_no: string
  members: GuestMember[]
  pending_plan: SeatingPlan | null
  receipt_no: string | null
  notice_no: string | null
  note?: string
  replied_count: number
  pending_reply_count: number
  seated_count: number
  progress_text: string
  receipt: Receipt | null
  notice: NoticeRecord | null
  last_result: LogEntry | NoticeRecord | null
}

export type HandoverItem = {
  family_id: string
  family_name: string
  contact_name: string
  contact_guest_id: string
  status: string
  progress_text: string
  pending_members: string[]
  unseated_members: string[]
  pending_plan: SeatingPlan | null
  receipt_no: string | null
  last_result: LogEntry | null
  suggested_next_action: string
}

export type KitchenSummary = {
  total_meal_count: number
  by_table: Record<string, number>
  by_receipt: Array<{
    receipt_no: string
    family_id: string
    family_name: string
    locked: boolean
    meal_count: number
    split: boolean
    kitchen_status: string
    tables: PlanItem[]
  }>
}

export type Consistency = {
  consistent: boolean
  errors: string[]
  checked_receipts?: number
  checked_tables?: number
  checked_families?: number
}

export type SeatingState = {
  scenario: {
    key: string
    title: string
    event_time: string
    desk_activity: string
    main_family_id: string
    third_guest_id: string
    collision: {
      returned_table_no: number
      returned_seat_nos: number[]
      returned_count: number
      empty_table_no: number
      empty_seat_nos: number[]
      empty_count: number
    }
    expected: {
      notice_tables: number[]
      wang_locked_meal_count: number
    }
    acceptance_checks: string[]
  }
  desk_activity: string
  staff: StaffMember[]
  tables: TableInfo[]
  families: FamilyView[]
  receipts: Receipt[]
  notices: NoticeRecord[]
  logs: LogEntry[]
  handover: {
    generated_at: string
    desk_activity: string
    on_duty_reception: StaffMember[]
    pending_count: number
    pending: HandoverItem[]
  }
  kitchen: KitchenSummary
  consistency: Consistency
}

export type FlowResult = {
  ok: boolean
  code?: string
  message: string
  duplicate?: boolean
  resent?: boolean
  reused_plan?: boolean
  already_settled?: boolean
  converted?: boolean
  seat_allocations_added?: number
  family?: FamilyView
  plan?: SeatingPlan
  receipt?: Receipt
  notice?: NoticeRecord
  kitchen?: KitchenSummary
  consistency?: Consistency
  confirmed_receipts?: string[]
  state?: SeatingState
}

export type ActorPayload = {
  actor_id?: string
  operator?: string
  role?: string
  note?: string
}

async function postFlow<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  if (!response.ok) throw new Error(`接口返回 ${response.status}`)
  return (await response.json()) as T
}

async function getFlow<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error(`接口返回 ${response.status}`)
  return (await response.json()) as T
}

export function loadSeatingState(): Promise<SeatingState> {
  return getFlow<SeatingState>('/api/seating/state')
}

export function submitGuestReply(
  familyId: string,
  payload: { guest_id: string; attending: boolean } & ActorPayload,
): Promise<FlowResult> {
  return postFlow<FlowResult>(`/api/seating/families/${familyId}/replies`, payload)
}

export function submitRepeatReply(
  familyId: string,
  payload: { guest_id: string } & ActorPayload,
): Promise<FlowResult> {
  return postFlow<FlowResult>(`/api/seating/families/${familyId}/replies`, {
    attending: true,
    ...payload,
  })
}

export function convertWaitlist(familyId: string, actor: ActorPayload, autoAccept = false): Promise<FlowResult> {
  return postFlow<FlowResult>(`/api/seating/families/${familyId}/waitlist/convert`, {
    ...actor,
    accept_split: autoAccept,
    auto_accept: autoAccept,
  })
}

export function acceptArrangement(familyId: string, actor: ActorPayload): Promise<FlowResult> {
  return postFlow<FlowResult>(`/api/seating/families/${familyId}/arrangement/accept`, actor)
}

export function sendSeatingNotice(familyId: string, actor: ActorPayload, resend = false): Promise<FlowResult> {
  return postFlow<FlowResult>(`/api/seating/families/${familyId}/notice/send`, { ...actor, resend })
}

export function confirmKitchen(payload: { family_id?: string; receipt_no?: string } & ActorPayload): Promise<FlowResult> {
  return postFlow<FlowResult>('/api/seating/kitchen/confirm', payload)
}

export function resetSeatingScenario(): Promise<FlowResult & { state: SeatingState }> {
  return postFlow<FlowResult & { state: SeatingState }>('/api/seating/reset', {})
}
