<template>
  <span class="status-chip" :class="tone" :data-status="status" :data-size="large ? 'large' : 'small'">
    {{ status }}
  </span>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ status: string; large?: boolean }>()

const tone = computed(() => {
  const status = props.status
  if (['已确认', '已落桌', '已通知', '已办完', '一致'].includes(status)) return 'ok'
  if (['拆桌待确认', '待落桌确认', '等席', '候补中', '发送中'].includes(status)) return 'warn'
  if (['答复中', '待确认', '待回复'].includes(status)) return 'info'
  if (['已撤回', '已谢绝', '异常', '失败'].includes(status)) return 'bad'
  return 'neutral'
})
</script>

<style scoped>
.status-chip {
  display: inline-flex;
  align-items: center;
  border-radius: 999px;
  padding: 1px 9px;
  font-size: 11.5px;
  font-weight: 600;
  white-space: nowrap;
  border: 1px solid transparent;
}
.status-chip[data-size='large'] {
  padding: 4px 12px;
  font-size: 13px;
}
.status-chip.ok { background: #dff0e4; color: #1d5c33; border-color: #b7dcc0; }
.status-chip.warn { background: #fbe6c8; color: #8a5410; border-color: #ecd0a0; }
.status-chip.info { background: #e2ecfb; color: #1d4e89; border-color: #bfd3f2; }
.status-chip.bad { background: #fdecea; color: #b42318; border-color: #f3b8b2; }
.status-chip.neutral { background: #eef1ef; color: #50665e; border-color: #d8e0db; }
</style>
