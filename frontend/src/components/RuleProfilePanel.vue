<template>
  <div class="rule-profile-page">
    <section class="section-card profile-header">
      <SectionToolbar title="规则画像" :subtitle="`${summary?.source_label || '正在加载规则画像数据'}；规则详情持久化后自动参与统计。`">
        <template #actions>
          <el-button type="primary" :loading="accountSyncLoading" @click="startAccountSync">同步当前账号规则</el-button>
          <el-button :loading="summaryLoading" @click="loadAll">刷新画像</el-button>
        </template>
      </SectionToolbar>
    </section>

    <TaskStatus
      v-if="accountSync?.status"
      title="账号规则同步"
      :status="accountSync.status"
      :completed="Number(accountSync.completed_projects || accountSync.synced_projects || 0)"
      :total="Number(accountSync.total_projects || accountSync.synced_projects || 0)"
      :succeeded="accountSync.status === 'completed' ? Number(accountSync.synced_projects || 0) : null"
      :failed="accountSync.status === 'completed' ? Number(accountSync.failed_projects || 0) : null"
      :current="accountSync.current_project_name || ''"
    />

    <div v-loading="summaryLoading" class="profile-content">
      <el-alert v-if="error" type="error" :closable="false" show-icon :title="error" />
      <template v-else-if="summary">
        <el-alert type="warning" :closable="false" show-icon class="method-alert">
          <template #title>{{ summary.source_label || '当前画像口径' }}</template>
          {{ summary.selection_note }} 当前画像基础包含 {{ number(summary.selected_rows) }} 条规则，页面统计和列表均使用全部规则。
        </el-alert>

        <div class="stat-grid profile-stat-grid">
          <div v-for="item in statItems" :key="item.label" class="stat-item"><div class="num">{{ item.value }}</div><div class="label">{{ item.label }}</div></div>
        </div>

        <section class="dashboard-grid overview-grid">
          <ProfileChart title="规则场景分布" :total="`总数 ${number(summary.selected_rows)}`" :option="sceneOption" :has-data="sceneStats.length > 0" :height="300" @chart-click="onSceneChartClick" />
          <ProfileChart title="语义类型分布" subtitle="按规则数排序；点击柱形筛选规则全集" :total="`总数 ${number(summary.selected_rows)}`" :option="categoryOption" :has-data="categoryStats.length > 0" :height="300" @chart-click="onCategoryChartClick" />
        </section>

        <section class="dashboard-grid signal-grid">
          <ProfileChart title="信号分类" subtitle="色块面积代表规则数量；点击色块筛选规则全集" :total="`总数 ${number(summary.selected_rows)}`" :option="signalOption" :has-data="signalStats.length > 0" :height="330" @chart-click="onSignalChartClick" />
        </section>

        <section class="dashboard-grid detail-grid">
          <ProfileChart title="规则复杂程度" :total="`总数 ${number(summary.selected_rows)}`" :option="complexityOption" :has-data="complexityStats.length > 0" :height="260" @chart-click="onComplexityChartClick">
            <el-popover placement="top-start" :width="440" trigger="click">
              <div class="complexity-definition">
                <strong>复杂度定义（语义启发式评分）</strong>
                <div class="complexity-levels"><span><b>简单</b>：得分 &lt; 3</span><span><b>中等</b>：3 ≤ 得分 &lt; 5</span><span><b>复杂</b>：5 ≤ 得分 &lt; 7</span><span><b>高复杂</b>：得分 ≥ 7</span></div>
                <p>基础分 1.0；每个字段 +0.55（最多 6 个），每个条件/比较操作符 +0.45（最多 5 个）。</p>
                <p>条件规则 +1.3，跨访视 +1.8，重复记录 +1.5，规则文本 ≥80 字 +0.8，衍生或激活场景 +0.8。</p>
                <small>当前依据可读规则文本计算，用于画像分层，不等同于执行引擎的计算复杂度。</small>
              </div>
              <template #reference><button class="definition-trigger" type="button" aria-label="查看复杂度判定说明">判定说明 ⓘ</button></template>
            </el-popover>
          </ProfileChart>
          <ProfileChart title="缺失规则子类型" subtitle="可重复和跨访视类型按规则语义推断" :total="`缺失规则总数 ${number(missingRuleTotal)}`" :option="missingTypeOption" :has-data="missingTypeStats.length > 0" :height="260" @chart-click="onMissingTypeChartClick" />
          <ProfileChart title="结构范围" :total="`总数 ${number(summary.selected_rows)}`" :option="scopeOption" :has-data="scopeStats.length > 0" :height="260" />
        </section>

        <ProfileChart class="project-chart" title="项目规则规模 Top 12" subtitle="项目名称未同步时以“名称待同步”展示" :total="`总数 ${number(summary.selected_rows)} · 共 ${summary.project_count} 个项目`" :option="projectOption" :has-data="topProjectStats.length > 0" :height="420" @chart-click="onProjectChartClick" />

        <section class="section-card rules-card">
          <div class="table-heading">
            <div><h3 class="section-title">画像基础规则全集</h3><p class="profile-subtitle">当前筛选 {{ number(ruleTotal) }} 条；点击图表可联动筛选，使用服务端分页，不会截断为固定样本数。</p></div>
            <div class="filters">
              <el-select v-model="scene" clearable placeholder="全部场景" style="width: 150px"><el-option v-for="item in sceneStats" :key="item.scene" :label="item.label" :value="item.scene" /></el-select>
              <el-select v-model="category" clearable placeholder="全部语义类型" style="width: 180px"><el-option v-for="item in categoryStats" :key="item.category" :label="item.label" :value="item.category" /></el-select>
              <el-select v-model="signalType" clearable placeholder="全部信号" style="width: 170px"><el-option v-for="item in signalStats" :key="item.signal_type" :label="item.label" :value="item.signal_type" /></el-select>
              <el-select v-model="complexityLevel" clearable placeholder="全部复杂度" style="width: 140px"><el-option v-for="item in complexityStats" :key="item.complexity_level" :label="item.label" :value="item.complexity_level" /></el-select>
              <el-select v-model="missingType" clearable placeholder="全部缺失子类型" style="width: 190px"><el-option v-for="item in missingTypeStats" :key="item.missing_type" :label="item.label" :value="item.missing_type" /></el-select>
              <el-select v-model="projectId" clearable filterable placeholder="全部项目" style="width: 360px"><el-option v-for="item in projectStats" :key="item.project_id" :label="projectDisplayName(item)" :value="item.project_id" /></el-select>
              <el-input v-model="keyword" clearable placeholder="搜索 OID 或规则内容" style="width: 260px" />
            </div>
          </div>
          <div v-if="activeFilters.length" class="active-filters" aria-live="polite">
            <span>当前筛选：</span>
            <el-tag v-for="item in activeFilters" :key="item.key" closable @close="item.clear">{{ item.label }}</el-tag>
            <el-button link type="primary" @click="clearAllFilters">清除全部</el-button>
          </div>

          <el-table v-loading="rulesLoading" :data="rules" border stripe size="small" max-height="520" empty-text="暂无匹配规则">
            <el-table-column type="expand" width="44"><template #default="{ row }"><div class="rule-detail"><el-descriptions :column="2" border size="small"><el-descriptions-item label="规则 ID">{{ row.id }}</el-descriptions-item><el-descriptions-item label="规则 OID">{{ row.oid }}</el-descriptions-item><el-descriptions-item label="规则场景">{{ row.scene_label }}</el-descriptions-item><el-descriptions-item label="规则状态">{{ statusLabel(row.status) }}</el-descriptions-item><el-descriptions-item label="项目 ID / 编号">{{ row.project_id }} · {{ projectCode(row) }}</el-descriptions-item><el-descriptions-item label="项目名称">{{ projectName(row) }}</el-descriptions-item><el-descriptions-item label="版本 ID">{{ row.version_id }}</el-descriptions-item><el-descriptions-item label="快照 ID">{{ row.snapshot_id }}</el-descriptions-item><el-descriptions-item label="缺失子类型">{{ row.missing_type_label }}</el-descriptions-item><el-descriptions-item label="复杂度得分">{{ row.complexity_score }}</el-descriptions-item></el-descriptions><el-divider content-position="left">构建级解析</el-divider><el-descriptions :column="2" border size="small"><el-descriptions-item label="逆向构建能力">{{ row.construction?.build_reason || '历史规则库暂无 AST' }}</el-descriptions-item><el-descriptions-item label="写法模式">{{ row.construction?.writing_pattern || '未解析' }}</el-descriptions-item><el-descriptions-item label="目标字段">{{ row.construction?.target?.field?.name || row.target_field_name || '未识别' }}</el-descriptions-item><el-descriptions-item label="目标路径">{{ row.construction?.target?.path || row.target_path || '未识别' }}</el-descriptions-item><el-descriptions-item label="非空参与字段">{{ (row.construction?.guard_fields || []).filter(Boolean).join('、') || '无' }}</el-descriptions-item><el-descriptions-item label="结构特征">跨访视 {{ row.construction?.tags?.has_cross_scope ? '是' : '否' }}；可重复 {{ row.construction?.tags?.has_repeatability ? '是' : '否' }}</el-descriptions-item><el-descriptions-item label="条件表达式" :span="2">{{ row.construction?.condition_expression || '无' }}</el-descriptions-item><el-descriptions-item label="结果表达式" :span="2">{{ row.construction?.assertion_expression || '无' }}</el-descriptions-item></el-descriptions></div></template></el-table-column>
            <el-table-column label="项目 ID / 编号 / 名称" width="300" show-overflow-tooltip><template #default="{ row }">{{ projectDisplayName(row) }}</template></el-table-column>
            <el-table-column prop="oid" label="规则 OID" width="140" show-overflow-tooltip />
            <el-table-column prop="category_label" label="语义类型" width="140"><template #default="{ row }"><el-tag size="small" :type="categoryTag(row.category)">{{ row.category_label }}</el-tag></template></el-table-column>
            <el-table-column prop="signal_label" label="信号分类" width="140" show-overflow-tooltip />
            <el-table-column prop="complexity_label" label="复杂度" width="85" align="center" />
            <el-table-column prop="name" label="规则内容" min-width="360" show-overflow-tooltip />
            <el-table-column prop="status" label="状态" width="70" align="center"><template #default="{ row }">{{ row.status === 0 ? '启用' : row.status === 1 ? '停用' : row.status }}</template></el-table-column>
            <el-table-column label="操作" width="76" fixed="right" align="center"><template #default="{ row }"><el-button link type="primary" @click="showRuleDetail(row)">详情</el-button></template></el-table-column>
          </el-table>
          <el-pagination v-model:current-page="page" v-model:page-size="pageSize" layout="sizes, prev, pager, next, total" :page-sizes="[20, 50, 100, 200]" :total="ruleTotal" size="small" class="profile-pagination" @current-change="loadRules" @size-change="handleSizeChange" />

          <el-dialog v-model="detailVisible" :title="selectedRuleDetail ? `${selectedRuleDetail.oid || selectedRuleDetail.rule_id} · 规则详情` : '规则详情'" width="min(960px, 92vw)" destroy-on-close>
            <div v-loading="detailLoading" class="detail-dialog-body">
              <el-tabs v-if="selectedRuleDetail" v-model="detailTab">
                <el-tab-pane label="业务摘要" name="summary">
                  <el-descriptions :column="1" border size="small">
                    <el-descriptions-item label="规则名称">{{ selectedRuleDetail.name || '-' }}</el-descriptions-item>
                    <el-descriptions-item label="质疑文案">{{ selectedRuleDetail.parsed_content?.query_text || selectedRuleDetail.query_description || '-' }}</el-descriptions-item>
                    <el-descriptions-item label="目标路径">{{ selectedRuleDetail.parsed_content?.target?.path || selectedRuleDetail.target_path || '-' }}</el-descriptions-item>
                    <el-descriptions-item label="条件表达式">{{ selectedRuleDetail.parsed_content?.condition_expression || '-' }}</el-descriptions-item>
                    <el-descriptions-item label="结果表达式">{{ selectedRuleDetail.parsed_content?.result_expression || '-' }}</el-descriptions-item>
                  </el-descriptions>
                </el-tab-pane>
                <el-tab-pane label="构建 AST" name="ast"><pre class="detail-json">{{ formatJson(selectedRuleDetail.ast) }}</pre></el-tab-pane>
                <el-tab-pane label="解析详情" name="parsed"><pre class="detail-json">{{ formatJson(selectedRuleDetail.parsed_content) }}</pre></el-tab-pane>
                <el-tab-pane label="原始 RDMP JSON" name="raw"><pre class="detail-json">{{ formatJson(selectedRuleDetail.raw_detail) }}</pre></el-tab-pane>
              </el-tabs>
              <el-empty v-else-if="!detailLoading" description="暂无规则详情" />
            </div>
          </el-dialog>
        </section>
      </template>
    </div>
  </div>
</template>

<script setup>
import { computed, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref, watch } from 'vue'
import projectCatalog from '../../../Reference and Test Materials/08 项目信息.json'
import ProfileChart from './ProfileChart.vue'
import SectionToolbar from './SectionToolbar.vue'
import TaskStatus from './TaskStatus.vue'
import { ElMessage } from 'element-plus'
import { fetchRuleProfile, fetchRuleProfileAccountSync, fetchRuleProfileRuleDetail, fetchRuleProfileRules, startRuleProfileAccountSync } from '../api'

const props = defineProps({
  projectFilter: { type: Object, default: () => ({ projectId: null, revision: 0 }) },
})

const summaryLoading = ref(false)
const rulesLoading = ref(false)
const error = ref('')
const summary = ref(null)
const rules = ref([])
const ruleTotal = ref(0)
const keyword = ref('')
const category = ref('')
const signalType = ref('')
const missingType = ref('')
const complexityLevel = ref('')
const projectId = ref(null)
const scene = ref(null)
const page = ref(1)
const pageSize = ref(20)
const detailVisible = ref(false)
const detailLoading = ref(false)
const selectedRuleDetail = ref(null)
const detailTab = ref('ast')
const accountSync = ref(null)
const accountSyncLoading = ref(false)
let keywordTimer = null
let accountSyncTimer = null
let rulesRequestId = 0

const COLORS = ['#2563eb', '#4f7ff2', '#14b8a6', '#7c5ce5', '#f59e0b', '#ef6b73', '#32a4dd', '#8b5cf6', '#25a56a', '#6b7a90']
const COMPLEXITY_COLORS = ['#38bdf8', '#2563eb', '#7c5ce5', '#ef6b73']

function number(value) { return Number(value || 0).toLocaleString('zh-CN') }
function percentage(value) { return `${Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 2 })}%` }
const PROJECT_CATALOG = new Map(projectCatalog.map((item) => [Number(item.id), item]))
function projectInfo(item) {
  const local = PROJECT_CATALOG.get(Number(item?.project_id)) || {}
  return {
    name: item?.project_name || local.project_name || '名称待同步',
    code: item?.project_code || local.project_code || '编号待同步',
  }
}
function projectName(item) { return projectInfo(item).name }
function projectCode(item) { return projectInfo(item).code }
function projectDisplayName(item) { return `项目 ${item?.project_id} · ${projectCode(item)} · ${projectName(item)}` }
function statusLabel(value) { return value === 0 ? '启用' : value === 1 ? '停用' : String(value ?? '') }
function withPercent(items, total) {
  const denominator = total || 1
  return items.map((item) => ({ ...item, percent: item.percent ?? Math.round((item.count / denominator) * 10000) / 100 }))
}

const categoryStats = computed(() => withPercent(summary.value?.category_counts || [], summary.value?.selected_rows))
const signalStats = computed(() => withPercent(summary.value?.signal_counts || [], summary.value?.selected_rows))
const projectStats = computed(() => withPercent(summary.value?.project_counts || [], summary.value?.selected_rows))
const sceneStats = computed(() => withPercent(summary.value?.scene_counts || [], summary.value?.selected_rows))
const complexityStats = computed(() => withPercent(summary.value?.complexity_counts || [], summary.value?.selected_rows))
const missingRuleTotal = computed(() => summary.value?.missing_rule_count || (summary.value?.missing_type_counts || []).reduce((sum, item) => sum + item.count, 0))
const missingTypeStats = computed(() => withPercent(summary.value?.missing_type_counts || [], missingRuleTotal.value))
const scopeStats = computed(() => withPercent(summary.value?.scope_counts || [], summary.value?.selected_rows))
const topProjectStats = computed(() => projectStats.value.slice(0, 12))
const statItems = computed(() => [
  { label: summary.value?.data_source === 'rdmp_cache' ? '缓存规则' : '源历史记录', value: number(summary.value?.source_rows) }, { label: '入选项目', value: number(summary.value?.project_count) },
  { label: '画像基础规则', value: number(summary.value?.selected_rows) }, { label: '语义类型', value: number(summary.value?.category_counts?.length) },
])
const activeFilters = computed(() => {
  const configurations = [
    { key: 'scene', value: scene.value, items: sceneStats.value, field: 'scene', clear: () => { scene.value = null } },
    { key: 'category', value: category.value, items: categoryStats.value, field: 'category', clear: () => { category.value = '' } },
    { key: 'signal', value: signalType.value, items: signalStats.value, field: 'signal_type', clear: () => { signalType.value = '' } },
    { key: 'complexity', value: complexityLevel.value, items: complexityStats.value, field: 'complexity_level', clear: () => { complexityLevel.value = '' } },
    { key: 'missing', value: missingType.value, items: missingTypeStats.value, field: 'missing_type', clear: () => { missingType.value = '' } },
    { key: 'project', value: projectId.value, items: projectStats.value, field: 'project_id', clear: () => { projectId.value = null } },
  ]
  return configurations.flatMap((config) => {
    if (config.value === '' || config.value === null || config.value === undefined) return []
    const item = config.items.find((row) => row[config.field] === config.value)
    const label = item?.label || (config.key === 'project' ? projectDisplayName(item || { project_id: config.value }) : String(config.value))
    return [{ key: config.key, label, clear: config.clear }]
  })
})

function tooltipFormatter(params) {
  const item = Array.isArray(params) ? params[0]?.data : params?.data
  if (!item) return ''
  return `<strong>${item.displayName || item.name}</strong><br/>规则数：${number(item.value)}<br/>占比：${percentage(item.percent)}`
}
function horizontalBarOption(items, { selectedValue, colors = COLORS, labelWidth = 116, project = false, showPercent = true } = {}) {
  const filterFor = (item) => project ? item.project_id : (item.category || item.complexity_level || item.missing_type || item.scope_type)
  const rows = items.map((item, index) => {
    const filterValue = filterFor(item)
    const muted = selectedValue !== '' && selectedValue !== null && selectedValue !== undefined && selectedValue !== filterValue
    const displayName = project ? projectDisplayName(item) : item.label
    return { value: item.count, name: displayName, displayName, percent: item.percent, filterValue, itemStyle: { color: muted ? '#dce6f7' : colors[index % colors.length] } }
  })
  return {
    animationDuration: 500, grid: { left: labelWidth, right: 92, top: 12, bottom: 8, containLabel: false },
    tooltip: { trigger: 'item', confine: true, formatter: tooltipFormatter, extraCssText: 'box-shadow:0 8px 24px rgba(15,23,42,.16);border:0;' },
    xAxis: { type: 'value', show: false },
    yAxis: { type: 'category', inverse: true, data: rows.map((row) => row.name), axisTick: { show: false }, axisLine: { show: false }, axisLabel: { color: '#475569', fontSize: 12, formatter: (value) => value.length > 16 ? `${value.slice(0, 16)}…` : value } },
    series: [{ type: 'bar', data: rows, barMaxWidth: 22, showBackground: true, backgroundStyle: { color: '#edf2fa', borderRadius: 8 }, itemStyle: { borderRadius: [0, 8, 8, 0] }, label: { show: true, position: 'right', color: '#1e293b', fontSize: 12, formatter: ({ data }) => showPercent ? `${number(data.value)}  ${percentage(data.percent)}` : number(data.value) }, emphasis: { focus: 'series', itemStyle: { shadowBlur: 10, shadowColor: 'rgba(37,99,235,.28)' } } }],
  }
}

const sceneOption = computed(() => ({
  color: COLORS, tooltip: { trigger: 'item', formatter: tooltipFormatter, extraCssText: 'box-shadow:0 8px 24px rgba(15,23,42,.16);border:0;' },
  legend: { bottom: 0, icon: 'circle', itemWidth: 8, itemHeight: 8, textStyle: { color: '#475569', fontSize: 12 } },
  graphic: [{ type: 'text', left: 'center', top: '39%', style: { text: `${number(summary.value?.selected_rows)}\n规则总数`, textAlign: 'center', fill: '#1e293b', fontSize: 16, fontWeight: 700, lineHeight: 24 } }],
  series: [{ type: 'pie', radius: ['55%', '75%'], center: ['50%', '46%'], minAngle: 4, itemStyle: { borderColor: '#fff', borderWidth: 4, borderRadius: 7 }, label: { show: false }, data: sceneStats.value.map((item) => ({ value: item.count, name: item.label, displayName: item.label, percent: item.percent, filterValue: item.scene, selected: scene.value === item.scene })), emphasis: { scale: true, scaleSize: 8 } }],
}))
const categoryOption = computed(() => horizontalBarOption(categoryStats.value, { selectedValue: category.value, labelWidth: 130 }))
const complexityOption = computed(() => horizontalBarOption(complexityStats.value, { selectedValue: complexityLevel.value, colors: COMPLEXITY_COLORS, labelWidth: 72 }))
const missingTypeOption = computed(() => horizontalBarOption(missingTypeStats.value, { selectedValue: missingType.value, colors: ['#2563eb', '#4f7ff2', '#8b5cf6', '#a78bfa'], labelWidth: 144 }))
const scopeOption = computed(() => horizontalBarOption(scopeStats.value, { colors: ['#2563eb', '#4f7ff2', '#14b8a6', '#8b5cf6'], labelWidth: 90 }))
const projectOption = computed(() => horizontalBarOption(topProjectStats.value, { selectedValue: projectId.value, labelWidth: 210, project: true, showPercent: false, colors: ['#2563eb'] }))
const signalOption = computed(() => ({
  tooltip: { formatter: tooltipFormatter, extraCssText: 'box-shadow:0 8px 24px rgba(15,23,42,.16);border:0;' },
  series: [{ type: 'treemap', roam: false, nodeClick: false, breadcrumb: { show: false }, label: { show: true, formatter: ({ data }) => `${data.name}\n${number(data.value)} · ${percentage(data.percent)}`, color: '#fff', fontSize: 12, lineHeight: 18 }, upperLabel: { show: false }, itemStyle: { borderColor: '#fff', borderWidth: 3, gapWidth: 3, borderRadius: 7 }, emphasis: { itemStyle: { borderColor: '#1d4ed8', borderWidth: 3 } }, color: COLORS, data: signalStats.value.map((item) => ({ value: item.count, name: item.label, displayName: item.label, percent: item.percent, filterValue: item.signal_type })) }],
}))

function eventFilterValue(event) { return event?.data?.filterValue }
function toggle(target, value, emptyValue = '') { target.value = target.value === value ? emptyValue : value }
function onSceneChartClick(event) { toggle(scene, eventFilterValue(event), null) }
function onCategoryChartClick(event) { toggle(category, eventFilterValue(event)) }
function onSignalChartClick(event) { toggle(signalType, eventFilterValue(event)) }
function onComplexityChartClick(event) { toggle(complexityLevel, eventFilterValue(event)) }
function onMissingTypeChartClick(event) { toggle(missingType, eventFilterValue(event)) }
function onProjectChartClick(event) { toggle(projectId, eventFilterValue(event), null) }
function categoryTag(value) {
  const map = { REQUIRED: 'info', CONDITIONAL_REQUIRED: 'primary', DATE_TIME: 'warning', RANGE: 'warning', CONSISTENCY: 'danger', LAB: 'success', DERIVATION: 'success', IN_FORM_ACTIVATION: 'primary', DYNAMIC_ACTIVATION: 'primary' }
  return map[value] || 'info'
}
function formatJson(value) { return JSON.stringify(value || {}, null, 2) }
async function showRuleDetail(row) {
  detailVisible.value = true
  detailLoading.value = true
  selectedRuleDetail.value = null
  detailTab.value = 'summary'
  try {
    const response = await fetchRuleProfileRuleDetail(row.project_id, row.id)
    if (response.code !== 0) throw new Error(response.message || '加载规则详情失败')
    selectedRuleDetail.value = response.data
  } catch (loadError) {
    error.value = loadError.message || '加载规则详情失败'
  } finally {
    detailLoading.value = false
  }
}
function stopAccountSyncPoll() { clearTimeout(accountSyncTimer); accountSyncTimer = null }
async function loadAccountSyncState() {
  try {
    const response = await fetchRuleProfileAccountSync()
    if (response.code !== 0) throw new Error(response.message || '读取规则同步状态失败')
    accountSync.value = response.data
    if (response.data?.status === 'running') {
      stopAccountSyncPoll()
      accountSyncTimer = setTimeout(loadAccountSyncState, 1500)
    } else if (response.data?.status === 'completed') {
      await loadAll()
    }
  } catch (_) {
    // 同步状态失败不影响已有画像查看；下一次进入页面会重试。
  }
}
async function startAccountSync() {
  accountSyncLoading.value = true
  try {
    const response = await startRuleProfileAccountSync()
    if (response.code !== 0) throw new Error(response.message || '启动全量规则同步失败')
    accountSync.value = response.data
    ElMessage.success('已开始同步当前账号可访问项目的规则详情')
    await loadAccountSyncState()
  } catch (startError) {
    ElMessage.error(startError.message || '启动全量规则同步失败')
  } finally {
    accountSyncLoading.value = false
  }
}
async function loadSummary() {
  summaryLoading.value = true; error.value = ''
  try { const response = await fetchRuleProfile(); if (response.code !== 0) throw new Error(response.message || '加载规则画像失败'); summary.value = response.data }
  catch (loadError) { summary.value = null; error.value = loadError.message || '加载规则画像失败' }
  finally { summaryLoading.value = false }
}
async function loadRules() {
  if (!summary.value) return
  const requestId = ++rulesRequestId
  rulesLoading.value = true
  try {
    const response = await fetchRuleProfileRules({ page: page.value, size: pageSize.value, keyword: keyword.value.trim() || undefined, category: category.value || undefined, signal_type: signalType.value || undefined, missing_type: missingType.value || undefined, complexity_level: complexityLevel.value || undefined, project_id: projectId.value || undefined, scene: scene.value === null || scene.value === '' ? undefined : scene.value })
    if (response.code !== 0) throw new Error(response.message || '加载规则列表失败')
    if (requestId !== rulesRequestId) return
    rules.value = response.data.items || []; ruleTotal.value = response.data.total || 0
  } catch (loadError) {
    if (requestId === rulesRequestId) {
      rules.value = []; ruleTotal.value = 0; error.value = loadError.message || '加载规则列表失败'
    }
  } finally { if (requestId === rulesRequestId) rulesLoading.value = false }
}
async function loadAll() { await loadSummary(); if (summary.value) await loadRules() }
function handleSizeChange() { page.value = 1; loadRules() }
function clearAllFilters() {
  scene.value = null
  category.value = ''
  signalType.value = ''
  complexityLevel.value = ''
  missingType.value = ''
  projectId.value = null
  keyword.value = ''
}
watch([category, signalType, missingType, complexityLevel, projectId, scene], () => { page.value = 1; loadRules() })
watch(keyword, () => { clearTimeout(keywordTimer); keywordTimer = setTimeout(() => { page.value = 1; loadRules() }, 300) })
watch(() => props.projectFilter?.revision, () => {
  const selectedId = Number(props.projectFilter?.projectId)
  if (selectedId) projectId.value = selectedId
})
onActivated(() => { if (accountSync.value?.status === 'running') loadAccountSyncState() })
onDeactivated(() => { rulesRequestId += 1; stopAccountSyncPoll() })
onBeforeUnmount(() => { clearTimeout(keywordTimer); stopAccountSyncPoll() })
onMounted(() => { loadAll(); loadAccountSyncState() })
</script>

<style scoped>
.rule-profile-page { height: 100%; overflow-x: hidden; overflow-y: auto; }
.table-heading { display: flex; align-items: center; justify-content: space-between; gap: 20px; }
.profile-subtitle { margin: 0; color: var(--muted-fg); font-size: 13px; }
.profile-content { min-height: 260px; }.method-alert { margin-bottom: 16px; }.profile-stat-grid { grid-template-columns: repeat(4, minmax(150px, 1fr)); }
.dashboard-grid { display: grid; gap: 16px; margin-bottom: 16px; }.overview-grid { grid-template-columns: minmax(290px, .82fr) minmax(460px, 1.18fr); }.signal-grid { grid-template-columns: 1fr; }.detail-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }.project-chart { margin-bottom: 16px; }.rules-card { margin-bottom: 0; }
.definition-trigger { margin: 0 0 2px 18px; padding: 2px 6px; border: 0; border-radius: 10px; color: var(--primary); background: var(--primary-soft); cursor: help; font: inherit; font-size: 11px; }
.complexity-definition { color: var(--fg); font-size: 12px; line-height: 1.65; }.complexity-definition > strong { display: block; margin-bottom: 8px; font-size: 14px; }.complexity-levels { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px 10px; margin-bottom: 8px; }.complexity-levels span { padding: 5px 8px; border-radius: var(--radius-sm); background: var(--muted); }.complexity-definition p { margin: 6px 0; color: var(--muted-fg); }.complexity-definition small { display: block; margin-top: 8px; color: var(--muted-fg); }
.filters { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 10px; }.active-filters { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 14px; color: var(--muted-fg); font-size: 12px; }.active-filters .el-tag { min-width: auto; }.rule-detail { padding: 12px 24px; }.profile-pagination { justify-content: flex-end; margin-top: 12px; }.detail-dialog-body { min-height: 120px; }.detail-json { max-height: 55vh; margin: 0; padding: 12px; overflow: auto; border-radius: 6px; background: var(--bg); color: var(--fg); font-size: 12px; line-height: 1.55; white-space: pre-wrap; word-break: break-word; }
@media (max-width: 1180px) { .detail-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 900px) { .overview-grid, .detail-grid { grid-template-columns: 1fr; } .table-heading { align-items: stretch; flex-direction: column; } .filters { justify-content: flex-start; } .profile-stat-grid { grid-template-columns: repeat(2, minmax(130px, 1fr)); } }
</style>
