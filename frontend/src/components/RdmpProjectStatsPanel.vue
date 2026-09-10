<template>
  <div class="stats-panel">
    <div class="section-card">
      <SectionToolbar title="RDMP 项目概览" :subtitle="lastRefreshedText ? `当前展示上次刷新结果 · 刷新于 ${lastRefreshedText}` : '尚未同步项目概览数据'">
        <template #actions><el-button type="primary" :loading="loading" :disabled="loading" @click="loadStats">刷新统计</el-button></template>
      </SectionToolbar>

      <el-alert v-if="!hasToken" type="warning" :closable="false" style="margin-bottom: 16px">
        请先在「系统设置」中配置 RDMP Token 后再刷新统计。
      </el-alert>

      <TaskStatus
        v-if="loading || lastRefreshedAt"
        title="项目概览同步"
        :status="loading ? 'running' : 'completed'"
        :completed="loading ? progress.completed : statsList.length"
        :total="loading ? progress.total : statsList.length"
        :succeeded="loading ? null : validStats.length"
        :failed="loading ? null : statsList.length - validStats.length"
        :current="loading ? (statsList.length ? '正在保留并刷新上次结果' : '正在并发获取项目统计数据') : ''"
        :refreshed-at="loading ? '' : lastRefreshedText"
      />

      <div v-if="statsList.length" class="stat-grid overview-stat-grid">
        <div class="stat-item">
          <div class="num">{{ formatMetric(statsList.length) }}</div>
          <div class="label">项目总数</div>
        </div>
        <div class="stat-item">
          <div class="num">{{ formatMetric(totalVisits) }}</div>
          <div class="label">访视总数</div>
        </div>
        <div class="stat-item">
          <div class="num">{{ formatMetric(totalForms) }}</div>
          <div class="label">表单总数</div>
        </div>
        <div class="stat-item">
          <div class="num">{{ formatMetric(totalFormGroups) }}</div>
          <div class="label">字段组总数</div>
        </div>
        <div class="stat-item">
          <div class="num">{{ formatMetric(totalRules) }}</div>
          <div class="label">规则总数</div>
        </div>
        <div class="stat-item">
          <div class="num profile-coverage-value">{{ profileAvailabilityLoading ? '—' : `${profileProjectCount} / ${statsList.length}` }}</div>
          <div class="label">已画像项目</div>
        </div>
      </div>

      <el-table
        v-loading="(loading || cacheLoading) && statsList.length === 0"
        :data="sortedStatsList"
        border
        stripe
        size="small"
        empty-text="点击「刷新统计」获取项目概览"
      >
        <el-table-column type="expand" width="44">
          <template #default="{ row }">
            <el-descriptions :column="3" border size="small" class="project-structure-detail">
              <el-descriptions-item label="访视">{{ formatMetric(row.visit_count) }}</el-descriptions-item>
              <el-descriptions-item label="CRF 表单">{{ formatMetric(row.form_count) }}</el-descriptions-item>
              <el-descriptions-item label="字段组">{{ formatMetric(row.form_group_count) }}</el-descriptions-item>
              <el-descriptions-item label="字段">{{ formatMetric(row.field_count) }}</el-descriptions-item>
              <el-descriptions-item label="数据字典">{{ formatMetric(row.dictionary_count) }}</el-descriptions-item>
              <el-descriptions-item label="检测项">{{ formatMetric(row.test_item_count) }}</el-descriptions-item>
            </el-descriptions>
          </template>
        </el-table-column>
        <el-table-column prop="project_name" label="项目名称" min-width="200" show-overflow-tooltip />
        <el-table-column prop="project_id" label="项目ID" width="100" align="center" />
        <el-table-column label="CRF 结构" min-width="180" align="center">
          <template #default="{ row }">访 {{ formatMetric(row.visit_count) }} · 表 {{ formatMetric(row.form_count) }} · 字段 {{ formatMetric(row.field_count) }}</template>
        </el-table-column>
        <el-table-column prop="rule_count" label="逻辑规则数" width="110" align="center" />
        <el-table-column label="状态" width="140" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.error" type="danger" size="small">{{ row.error }}</el-tag>
            <el-tag v-else type="success" size="small">正常</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="规则画像" width="100" fixed="right" align="center">
          <template #default="{ row }">
            <el-tooltip :content="profileActionHint(row)" placement="top">
              <span><el-button link type="primary" :disabled="!hasRuleProfile(row)" @click="showRuleProfile(row)">{{ profileActionLabel(row) }}</el-button></span>
            </el-tooltip>
          </template>
        </el-table-column>
      </el-table>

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

    <el-drawer v-model="profileVisible" :title="profileTitle" size="min(980px, 94vw)" destroy-on-close>
      <div v-loading="profileLoading" class="project-profile-body">
        <template v-if="projectProfile?.available">
          <el-alert type="info" :closable="false" show-icon class="project-profile-note">
            基于该项目当前已完成拉取的 RDMP 规则详情快照；“信号”表示规则主要识别的数据风险分类。
          </el-alert>
          <div class="stat-grid project-profile-stats">
            <div class="stat-item"><div class="num">{{ formatMetric(projectProfile.total_rules) }}</div><div class="label">画像规则</div></div>
            <div class="stat-item"><div class="num">{{ formatMetric(projectProfile.missing_rule_count) }}</div><div class="label">缺失类规则</div><div class="profile-stat-ratio">占比 {{ projectRulePercent(projectProfile.missing_rule_count) }}</div></div>
            <div class="stat-item"><div class="num">{{ formatMetric(projectProfile.complex_rule_count) }}</div><div class="label">复杂 / 高复杂</div><div class="profile-stat-ratio">占比 {{ projectRulePercent(projectProfile.complex_rule_count) }}</div></div>
            <div class="stat-item"><div class="num">{{ formatMetric(projectProfile.buildable_rule_count) }}</div><div class="label">可自动构建</div><div class="profile-stat-ratio">占比 {{ projectRulePercent(projectProfile.buildable_rule_count) }}</div></div>
          </div>
          <div class="project-profile-charts">
            <ProfileChart title="语义类型" :total="`总数 ${formatMetric(projectProfile.total_rules)}`" :option="categoryOption" :has-data="projectProfile.category_counts?.length > 0" :height="260" />
            <ProfileChart title="风险信号分类" subtitle="每条规则仅归入一个主要风险分类" :total="`总数 ${formatMetric(projectProfile.total_rules)}`" :option="signalOption" :has-data="projectProfile.signal_counts?.length > 0" :height="260" />
            <ProfileChart title="复杂程度" :total="`总数 ${formatMetric(projectProfile.total_rules)}`" :option="complexityOption" :has-data="projectProfile.complexity_counts?.length > 0" :height="230" />
            <ProfileChart title="规则场景" :total="`总数 ${formatMetric(projectProfile.total_rules)}`" :option="sceneOption" :has-data="projectProfile.scene_counts?.length > 0" :height="230" />
            <ProfileChart class="project-profile-missing-chart" title="缺失规则子类型" subtitle="占比以该项目缺失规则总数为分母" :total="`缺失规则 ${formatMetric(projectProfile.missing_rule_count)}`" :option="missingTypeOption" :has-data="projectProfile.missing_type_counts?.length > 0" :height="230" />
          </div>
          <div class="project-profile-footer">
            <span v-if="profileRefreshedText">规则快照刷新于 {{ profileRefreshedText }}</span>
            <el-button type="primary" @click="openFullRuleProfile">查看该项目规则全集</el-button>
          </div>
        </template>
        <el-empty v-else-if="!profileLoading" :description="projectProfile?.message || '暂无项目规则画像'">
          <el-button type="primary" @click="profileVisible = false">知道了</el-button>
        </el-empty>
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import ProfileChart from './ProfileChart.vue'
import SectionToolbar from './SectionToolbar.vue'
import TaskStatus from './TaskStatus.vue'
import { fetchLatestRdmpProjectStats, fetchRdmpProjectStatsStream, fetchRuleProfile, fetchRuleProfileProject } from '../api'

const emit = defineEmits(['open-rule-profile'])

const loading = ref(false)
const cacheLoading = ref(false)
const statsList = ref([])
const hasToken = ref(true)
const progress = ref({ completed: 0, total: 0 })
const lastRefreshedAt = ref('')
const profileVisible = ref(false)
const profileLoading = ref(false)
const profileProject = ref(null)
const projectProfile = ref(null)
const profileRuleCounts = ref(new Map())
const profileAvailabilityLoading = ref(false)

const PROFILE_COLORS = ['#2563eb', '#4f7ff2', '#14b8a6', '#7c5ce5', '#f59e0b', '#ef6b73', '#32a4dd', '#8b5cf6']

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

const profileTitle = computed(() => profileProject.value ? `项目 ${profileProject.value.project_id} · ${profileProject.value.project_name || '名称待同步'} · 规则画像` : '项目规则画像')
const profileRefreshedText = computed(() => formatDateTime(projectProfile.value?.last_refreshed_at))
const profileProjectCount = computed(() => profileRuleCounts.value.size)

function distributionOption(items, labelWidth = 120) {
  const rows = (items || []).map((item, index) => ({
    value: item.count,
    name: item.label,
    percent: item.percent,
    itemStyle: { color: PROFILE_COLORS[index % PROFILE_COLORS.length] },
  }))
  return {
    animationDuration: 400,
    grid: { left: labelWidth, right: 86, top: 10, bottom: 8 },
    tooltip: { trigger: 'item', formatter: ({ data }) => `<strong>${data.name}</strong><br/>规则数：${formatMetric(data.value)}<br/>占比：${data.percent}%` },
    xAxis: { type: 'value', show: false },
    yAxis: { type: 'category', inverse: true, data: rows.map((row) => row.name), axisTick: { show: false }, axisLine: { show: false }, axisLabel: { color: '#475569', fontSize: 12, formatter: (value) => value.length > 14 ? `${value.slice(0, 14)}…` : value } },
    series: [{ type: 'bar', data: rows, barMaxWidth: 20, showBackground: true, backgroundStyle: { color: '#edf2fa', borderRadius: 7 }, itemStyle: { borderRadius: [0, 7, 7, 0] }, label: { show: true, position: 'right', color: '#1e293b', fontSize: 12, formatter: ({ data }) => `${formatMetric(data.value)} · ${data.percent}%` } }],
  }
}

const categoryOption = computed(() => distributionOption(projectProfile.value?.category_counts, 132))
const signalOption = computed(() => distributionOption(projectProfile.value?.signal_counts, 132))
const complexityOption = computed(() => distributionOption(projectProfile.value?.complexity_counts, 82))
const sceneOption = computed(() => distributionOption(projectProfile.value?.scene_counts, 92))
const missingTypeOption = computed(() => distributionOption(projectProfile.value?.missing_type_counts, 164))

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
  const numberValue = Number(value) || 0
  return numberValue.toLocaleString('zh-CN', {
    minimumFractionDigits: Number.isInteger(numberValue) ? 0 : 1,
    maximumFractionDigits: 1,
  })
}

function projectRulePercent(value) {
  const total = Number(projectProfile.value?.total_rules) || 0
  return `${((Number(value) || 0) * 100 / (total || 1)).toLocaleString('zh-CN', { maximumFractionDigits: 1 })}%`
}

function formatDateTime(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
  }).format(date)
}

function hasRuleProfile(project) {
  return (profileRuleCounts.value.get(Number(project?.project_id)) || 0) > 0
}

function profileActionLabel(project) {
  if (hasRuleProfile(project)) return '查看画像'
  return Number(project?.rule_count) > 0 ? '待拉取' : '暂无规则'
}

function profileActionHint(project) {
  if (hasRuleProfile(project)) return `已缓存 ${profileRuleCounts.value.get(Number(project.project_id)).toLocaleString('zh-CN')} 条规则，可查看画像`
  if (project?.error) return project.error
  if (Number(project?.rule_count) > 0) return '请先在“规则构建”中刷新该项目的“规则详情”，再生成画像'
  return '该项目当前快照没有逻辑规则'
}

async function loadProfileAvailability() {
  profileAvailabilityLoading.value = true
  try {
    const res = await fetchRuleProfile()
    const profile = res.code === 0 ? res.data : null
    if (profile?.data_source !== 'rdmp_cache') return
    profileRuleCounts.value = new Map((profile.project_counts || []).map((item) => [Number(item.project_id), Number(item.count) || 0]))
  } catch (_) {
    // 规则画像不可用时保留“待拉取”状态，不影响项目概览主体。
  } finally {
    profileAvailabilityLoading.value = false
  }
}

async function showRuleProfile(project) {
  profileProject.value = project
  profileVisible.value = true
  profileLoading.value = true
  projectProfile.value = null
  try {
    const res = await fetchRuleProfileProject(project.project_id)
    if (res.code !== 0) throw new Error(res.message || '加载项目规则画像失败')
    projectProfile.value = res.data
  } catch (e) {
    profileVisible.value = false
    ElMessage.error(e?.message || '加载项目规则画像失败')
  } finally {
    profileLoading.value = false
  }
}

function openFullRuleProfile() {
  if (!profileProject.value) return
  emit('open-rule-profile', profileProject.value)
  profileVisible.value = false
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

onMounted(() => {
  loadLatestStats()
  loadProfileAvailability()
})
</script>

<style scoped>
.stats-panel {
  /* 与规则构建页面保持一致：不限制最大宽度，由 .app-content 统一约束 */
}

.stat-grid {
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
}
.overview-stat-grid { margin: 0 0 16px; }.profile-coverage-value { font-size: 23px !important; }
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
.project-structure-detail { margin: 10px 24px; }
.project-profile-body { min-height: 180px; }.project-profile-note { margin-bottom: 16px; }.project-profile-stats { margin-bottom: 16px; }.profile-stat-ratio { margin-top: 5px; color: var(--muted-fg); font-size: 12px; }.project-profile-charts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }.project-profile-missing-chart { grid-column: 1 / -1; }.project-profile-footer { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-top: 16px; color: var(--muted-fg); font-size: 12px; }
@media (max-width: 760px) { .project-profile-charts { grid-template-columns: 1fr; }.project-profile-footer { align-items: stretch; flex-direction: column; } }
</style>
