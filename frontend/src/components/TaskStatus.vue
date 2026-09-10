<template>
  <section class="task-status" :class="`is-${status}`" aria-live="polite">
    <div class="task-status-heading">
      <div>
        <strong>{{ title }}</strong>
        <p>{{ statusText }}</p>
      </div>
      <el-tag :type="tagType" size="small">{{ tagText }}</el-tag>
    </div>
    <el-progress v-if="status === 'running' && total" :percentage="percent" :stroke-width="10" :show-text="false" />
    <p v-if="current" class="task-status-current">当前：{{ current }}</p>
    <div v-if="status !== 'running' && (succeeded !== null || failed !== null)" class="task-status-result">
      <span v-if="succeeded !== null">成功 {{ format(succeeded) }}</span>
      <span v-if="failed !== null" :class="{ 'has-failure': failed > 0 }">失败 {{ format(failed) }}</span>
    </div>
  </section>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  title: { type: String, required: true },
  status: { type: String, default: 'completed' },
  completed: { type: Number, default: 0 },
  total: { type: Number, default: 0 },
  succeeded: { type: Number, default: null },
  failed: { type: Number, default: null },
  current: { type: String, default: '' },
  refreshedAt: { type: String, default: '' },
})
const format = (value) => Number(value || 0).toLocaleString('zh-CN')
const percent = computed(() => Math.min(100, Math.round(props.completed * 100 / (props.total || 1))))
const tagType = computed(() => ({ running: 'primary', failed: 'danger', completed: props.failed > 0 ? 'warning' : 'success' }[props.status] || 'info'))
const tagText = computed(() => ({ running: '进行中', failed: '失败', completed: '已完成' }[props.status] || '待执行'))
const statusText = computed(() => {
  if (props.status === 'running') return `已处理 ${format(props.completed)} / ${format(props.total)}`
  if (props.status === 'failed') return '本次任务未完成，请检查失败原因后重试。'
  return props.refreshedAt ? `最近完成于 ${props.refreshedAt}` : '已完成'
})
</script>

<style scoped>
.task-status { margin-bottom: 16px; padding: 12px 14px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--bg); }
.task-status.is-running { border-color: var(--el-color-primary-light-5); background: var(--primary-soft); }
.task-status-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }.task-status-heading strong { font-size: 13px; }.task-status-heading p { margin: 4px 0 10px; color: var(--muted-fg); font-size: 12px; }.task-status-current { margin: 8px 0 0; color: var(--fg); font-size: 12px; }.task-status-result { display: flex; gap: 16px; color: var(--muted-fg); font-size: 12px; }.has-failure { color: var(--destructive); font-weight: 600; }
</style>
