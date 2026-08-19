<template>
  <div class="stats-panel">
    <div class="section-card">
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px">
        <div>
          <h3 class="section-title" style="margin: 0">RDMP 项目概览</h3>
          <p v-if="lastRefreshedText" class="refresh-time">
            当前展示上次刷新结果 · 刷新于 {{ lastRefreshedText }}
          </p>
        </div>
        <el-button type="primary" :loading="loading" :disabled="loading" @click="loadStats">刷新统计</el-button>
      </div>

      <el-alert v-if="!hasToken" type="warning" :closable="false" style="margin-bottom: 16px">
        请先在「系统设置」中配置 RDMP Token 后再刷新统计。
      </el-alert>

      <!-- 进度条 -->
      <div v-if="loading || progress.total > 0" style="margin-bottom: 16px">
        <el-progress
          :percentage="progressPercent"
          :status="progressPercent >= 100 ? 'success' : ''"
          :stroke-width="20"
          :text-inside="true"
          :format="(p) => `${progress.completed} / ${progress.total}（${p}%`"
        />
        <p v-if="loading" style="color: var(--muted-fg); font-size: 13px; margin-top: 8px">
          正在并发获取项目统计数据{{ statsList.length ? '，当前仍展示上次刷新结果…' : '，请耐心等待…' }}
        </p>
      </div>

      <el-table
        v-loading="(loading || cacheLoading) && statsList.length === 0"
        :data="sortedStatsList"
        border
        stripe
        size="small"
        empty-text="点击「刷新统计」获取项目概览"
      >
        <el-table-column prop="project_name" label="项目名称" min-width="200" show-overflow-tooltip />
        <el-table-column prop="project_id" label="项目ID" width="100" align="center" />
        <el-table-column prop="visit_count" label="访视数" width="90" align="center" />
        <el-table-column prop="form_count" label="表单数" width="90" align="center" />
        <el-table-column prop="form_group_count" label="字段组数" width="100" align="center" />
        <el-table-column prop="field_count" label="字段数" width="90" align="center" />
        <el-table-column prop="dictionary_count" label="数据字典" width="100" align="center" />
        <el-table-column prop="test_item_count" label="检测项" width="90" align="center" />
        <el-table-column prop="rule_count" label="逻辑规则数" width="110" align="center" />
        <el-table-column label="状态" width="140" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.error" type="danger" size="small">{{ row.error }}</el-tag>
            <el-tag v-else type="success" size="small">正常</el-tag>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="statsList.length" class="stat-grid" style="margin-top: 16px">
        <div class="stat-item">
          <div class="num">{{ statsList.length }}</div>
          <div class="label">项目总数</div>
        </div>
        <div class="stat-item">
          <div class="num">{{ totalVisits }}</div>
          <div class="label">访视总数</div>
        </div>
        <div class="stat-item">
          <div class="num">{{ totalForms }}</div>
          <div class="label">表单总数</div>
        </div>
        <div class="stat-item">
          <div class="num">{{ totalFormGroups }}</div>
          <div class="label">字段组总数</div>
        </div>
        <div class="stat-item">
          <div class="num">{{ totalRules }}</div>
          <div class="label">规则总数</div>
        </div>
      </div>

      <div v-if="validStats.length" class="metric-summary">
        <h3 class="section-title">项目结构统计</h3>
        <p class="metric-summary-hint">平均数与中位数仅基于成功拉取的项目。数据字典按 CodeList 去重；检测项按实验室标准字段结构识别。</p>
        <div class="stat-grid">
          <div v-for="item in metricSummaries" :key="item.label" class="stat-item metric-item">
            <div class="label">{{ item.label }}</div>
            <div class="metric-value">平均 {{ formatMetric(item.average) }}</div>
            <div class="metric-median">中位 {{ formatMetric(item.median) }}</div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchLatestRdmpProjectStats, fetchRdmpProjectStatsStream } from '../api'

const loading = ref(false)
const cacheLoading = ref(false)
const statsList = ref([])
const hasToken = ref(true)
const progress = ref({ completed: 0, total: 0 })
const lastRefreshedAt = ref('')

const lastRefreshedText = computed(() => {
  if (!lastRefreshedAt.value) return ''
  const date = new Date(lastRefreshedAt.value)
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
    hour12: false,
  }).format(date)
})

const progressPercent = computed(() => {
  if (!progress.value.total) return 0
  return Math.round((progress.value.completed / progress.value.total) * 100)
})

const sortedStatsList = computed(() => {
  return [...statsList.value].sort((a, b) => (a.project_name || '').localeCompare(b.project_name || ''))
})

const totalVisits = computed(() => statsList.value.reduce((s, r) => s + (r.visit_count || 0), 0))
const totalForms = computed(() => statsList.value.reduce((s, r) => s + (r.form_count || 0), 0))
const totalFormGroups = computed(() => statsList.value.reduce((s, r) => s + (r.form_group_count || 0), 0))
const totalRules = computed(() => statsList.value.reduce((s, r) => s + (r.rule_count || 0), 0))
const validStats = computed(() => statsList.value.filter((r) => !r.error))

function average(rows, key) {
  if (!rows.length) return 0
  return rows.reduce((sum, row) => sum + (Number(row[key]) || 0), 0) / rows.length
}

function median(rows, key) {
  if (!rows.length) return 0
  const values = rows.map((row) => Number(row[key]) || 0).sort((a, b) => a - b)
  const middle = Math.floor(values.length / 2)
  return values.length % 2 ? values[middle] : (values[middle - 1] + values[middle]) / 2
}

const metricSummaries = computed(() => {
  const rows = validStats.value
  return [
    ['访视', 'visit_count'],
    ['表单', 'form_count'],
    ['字段组', 'form_group_count'],
    ['字段', 'field_count'],
    ['数据字典', 'dictionary_count'],
    ['检测项', 'test_item_count'],
  ].map(([label, key]) => ({ label, average: average(rows, key), median: median(rows, key) }))
})

function formatMetric(value) {
  return Number.isInteger(value) ? value : value.toFixed(1)
}

async function loadLatestStats() {
  cacheLoading.value = true
  try {
    const res = await fetchLatestRdmpProjectStats()
    const cached = res.data
    if (Array.isArray(cached?.stats_list) && cached.stats_list.length) {
      statsList.value = cached.stats_list
      lastRefreshedAt.value = cached.refreshed_at || ''
    }
  } catch (e) {
    ElMessage.warning(e?.message || '读取上次项目概览结果失败')
  } finally {
    cacheLoading.value = false
  }
}

async function loadStats() {
  loading.value = true
  progress.value = { completed: 0, total: 0 }
  hasToken.value = true
  const refreshedStats = []

  try {
    await fetchRdmpProjectStatsStream(null, (event) => {
      if (event.type === 'total') {
        progress.value.total = event.total
      } else if (event.type === 'progress') {
        progress.value.completed = event.completed
        progress.value.total = event.total
        if (event.data) {
          refreshedStats.push(event.data)
        }
      } else if (event.type === 'done') {
        progress.value.completed = event.total
        progress.value.total = event.total
        if (event.refreshed_at) lastRefreshedAt.value = event.refreshed_at
        if (!event.saved_to_database) {
          ElMessage.warning(event.message || '统计完成，但保存到数据库失败')
        }
      } else if (event.type === 'error') {
        const msg = event.message || '获取失败'
        if (msg.includes('Token') || msg.includes('token')) {
          hasToken.value = false
        }
        ElMessage.error(msg)
      }
    })
    if (refreshedStats.length) {
      statsList.value = refreshedStats
      if (!lastRefreshedAt.value) lastRefreshedAt.value = new Date().toISOString()
      ElMessage.success(`已获取 ${statsList.value.length} 个项目统计`)
    }
  } catch (e) {
    const msg = e?.message || '获取项目统计失败'
    if (msg.includes('Token') || msg.includes('token')) {
      hasToken.value = false
    }
    ElMessage.error(msg)
  } finally {
    loading.value = false
  }
}

onMounted(loadLatestStats)
</script>

<style scoped>
.stats-panel {
  max-width: 1200px;
  margin: 0 auto;
}

.stat-grid {
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
}
.refresh-time {
  margin: 5px 0 0;
  color: var(--muted-fg);
  font-size: 12px;
  line-height: 1.5;
}

.stat-item {
  flex: 1;
  min-width: 120px;
  text-align: center;
  background: var(--bg);
  border-radius: var(--radius-sm);
  padding: 16px 8px;
}

.stat-item .num {
  font-size: 28px;
  font-weight: 700;
  color: var(--primary);
}

.stat-item .label {
  font-size: 13px;
  color: var(--muted-fg);
  margin-top: 4px;
}
.metric-summary {
  margin-top: 28px;
  padding-top: 20px;
  border-top: 1px solid var(--border);
}
.metric-summary-hint {
  margin: -4px 0 14px;
  color: var(--muted-fg);
  font-size: 12px;
}
.metric-item {
  text-align: left;
  padding: 14px 16px;
}
.metric-value {
  margin-top: 8px;
  color: var(--primary);
  font-size: 18px;
  font-weight: 700;
}
.metric-median {
  margin-top: 4px;
  color: var(--muted-fg);
  font-size: 13px;
}
</style>
