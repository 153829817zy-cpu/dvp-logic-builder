<template>
  <div class="rule-profile-page">
    <section class="section-card profile-hero">
      <div>
        <h3 class="section-title">规则详情 · {{ project?.name }}</h3>
        <p class="profile-subtitle">展示该项目已在 RDMP 构建的逻辑规则。规则列表、完整详情及解析结果均读取 MongoDB 缓存。</p>
      </div>
      <div class="hero-actions">
        <el-button @click="$emit('back')">返回项目列表</el-button>
        <el-button type="primary" :loading="refreshing" @click="refresh">刷新 RDMP 规则</el-button>
      </div>
    </section>

    <el-alert v-if="data?.state?.refreshed_at" type="success" :closable="false" show-icon class="profile-alert">
      最近刷新：{{ formatTime(data.state.refreshed_at) }}；已保存 {{ number(data.state.detail_count) }} / {{ number(data.state.rule_count) }} 条规则详情至 MongoDB。
      <template v-if="data.state.failed_count">其中 {{ number(data.state.failed_count) }} 条详情拉取失败：{{ data.state.last_error || '请再次刷新' }}。</template>
    </el-alert>
    <el-alert v-else type="info" :closable="false" show-icon class="profile-alert" title="尚无规则缓存">
      项目初始化完成后会自动拉取并保存 RDMP 规则；也可点击“刷新 RDMP 规则”立即同步。
    </el-alert>

    <section class="section-card rules-card">
      <div class="rules-heading">
        <div>
          <h3 class="section-title">已构建逻辑规则</h3>
          <p class="profile-subtitle">当前共 {{ number(data?.total) }} 条；支持按规则 OID 或名称检索。</p>
        </div>
        <el-input v-model="keyword" clearable placeholder="搜索 OID 或规则名称" style="width: 280px" @keyup.enter="search" />
      </div>

      <el-table v-loading="loading" :data="data?.items || []" border stripe size="small" max-height="600" empty-text="暂无已同步规则">
        <el-table-column type="expand" width="44">
          <template #default="{ row }">
            <div class="rule-detail">
              <el-descriptions :column="2" border size="small">
                <el-descriptions-item label="规则 ID">{{ row.rule_id }}</el-descriptions-item>
                <el-descriptions-item label="规则 OID">{{ row.oid }}</el-descriptions-item>
                <el-descriptions-item label="质疑文案">{{ row.query_description || '-' }}</el-descriptions-item>
                <el-descriptions-item label="目标字段">{{ row.target_field_name || '-' }}</el-descriptions-item>
                <el-descriptions-item label="目标路径" :span="2">{{ row.target_path || '-' }}</el-descriptions-item>
                <el-descriptions-item label="条件表达式" :span="2">{{ row.condition_expression || '-' }}</el-descriptions-item>
                <el-descriptions-item label="结果表达式" :span="2">{{ row.result_expression || '-' }}</el-descriptions-item>
              </el-descriptions>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="rule_id" label="规则 ID" width="145" show-overflow-tooltip />
        <el-table-column prop="oid" label="规则 OID" width="150" show-overflow-tooltip />
        <el-table-column prop="name" label="规则名称" min-width="280" show-overflow-tooltip />
        <el-table-column prop="writing_pattern" label="写法" min-width="180" show-overflow-tooltip />
        <el-table-column label="场景" width="110"><template #default="{ row }">{{ row.list_data?.scene ?? row.list_data?.ruleScene ?? '-' }}</template></el-table-column>
        <el-table-column label="状态" width="90"><template #default="{ row }">{{ row.list_data?.status ?? row.list_data?.ruleStatus ?? '-' }}</template></el-table-column>
        <el-table-column prop="target_field_name" label="目标字段" min-width="150" show-overflow-tooltip />
        <el-table-column prop="target_path" label="目标路径" min-width="220" show-overflow-tooltip />
        <el-table-column label="操作" width="160" fixed="right"><template #default="{ row }"><el-button link type="primary" @click="openDetail(row)">完整详情</el-button><el-button link type="primary" :loading="previewingRuleId === row.rule_id" @click="previewInverse(row)">逆向预检</el-button></template></el-table-column>
      </el-table>
      <el-pagination v-if="data?.total" v-model:current-page="page" :page-size="size" layout="prev, pager, next, total" :total="data.total" size="small" class="profile-pagination" @current-change="load" />
    </section>

    <el-drawer v-model="detailVisible" :title="detail?.name || '规则完整详情'" size="760px" destroy-on-close>
      <template v-if="detail">
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="规则 ID">{{ detail.rule_id }}</el-descriptions-item>
          <el-descriptions-item label="规则 OID">{{ detail.oid }}</el-descriptions-item>
          <el-descriptions-item label="规则名称">{{ detail.name }}</el-descriptions-item>
          <el-descriptions-item label="质疑文案">{{ detail.query_description || '-' }}</el-descriptions-item>
          <el-descriptions-item label="目标字段">{{ detail.target_field_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="目标字段 OID / UID">{{ detail.target_field_oid || '-' }} / {{ detail.target_field_uid || '-' }}</el-descriptions-item>
          <el-descriptions-item label="目标表单 / 访视">{{ detail.target_form_name || '-' }} / {{ detail.target_visit_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="条件表达式">{{ detail.condition_expression || '-' }}</el-descriptions-item>
          <el-descriptions-item label="结果表达式">{{ detail.result_expression || '-' }}</el-descriptions-item>
          <el-descriptions-item label="目标路径">{{ detail.target_path || '-' }}</el-descriptions-item>
        </el-descriptions>
        <h4 class="detail-title">原始 RDMP JSON</h4>
        <pre class="detail-json">{{ JSON.stringify(detail.detail_data, null, 2) }}</pre>
      </template>
    </el-drawer>

    <el-dialog v-model="previewVisible" title="逆向构建预检" width="760px" destroy-on-close>
      <template v-if="preview">
        <el-alert :type="preview.grammar_valid ? 'success' : 'warning'" :closable="false" show-icon>
          {{ preview.grammar_valid ? 'RDMP grammarCheck 通过：尚未创建或发布规则。' : 'RDMP grammarCheck 未通过：尚未创建或发布规则。' }}
        </el-alert>
        <el-descriptions :column="2" border size="small" class="preview-summary">
          <el-descriptions-item label="当前版本 / 快照">{{ preview.version_id }} / {{ preview.snapshot_id }}</el-descriptions-item>
          <el-descriptions-item label="字段重绑定数">{{ preview.binding_count }}</el-descriptions-item>
          <el-descriptions-item label="RDMP 返回信息" :span="2">{{ preview.grammar_message || '-' }}</el-descriptions-item>
        </el-descriptions>
        <h4 class="detail-title">重绑定后的规则 JSON</h4>
        <pre class="detail-json">{{ JSON.stringify(preview.detail, null, 2) }}</pre>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchProjectRdmpRuleDetail, fetchProjectRdmpRules, previewProjectRdmpRuleInverse, refreshProjectRdmpRules } from '../api'

const props = defineProps({ project: { type: Object, required: true } })
defineEmits(['back'])

const data = ref(null)
const loading = ref(false)
const refreshing = ref(false)
const page = ref(1)
const size = 50
const keyword = ref('')
const detail = ref(null)
const detailVisible = ref(false)
const preview = ref(null)
const previewVisible = ref(false)
const previewingRuleId = ref('')

const number = (value) => new Intl.NumberFormat('zh-CN').format(value || 0)
const formatTime = (value) => {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

async function load() {
  const projectId = props.project.id
  loading.value = true
  try {
    const res = await fetchProjectRdmpRules(projectId, { page: page.value, size, keyword: keyword.value.trim() || undefined })
    if (res.code !== 0) throw new Error(res.message || '读取规则缓存失败')
    // 项目切换后，旧请求即使晚返回也不能覆盖新项目的数据。
    if (props.project.id === projectId) data.value = res.data
  } catch (error) {
    if (props.project.id === projectId) {
      data.value = null
      ElMessage.error(error.message || '读取 MongoDB 规则缓存失败')
    }
  } finally {
    if (props.project.id === projectId) loading.value = false
  }
}

function search() { page.value = 1; load() }

async function refresh() {
  const projectId = props.project.id
  refreshing.value = true
  try {
    const res = await refreshProjectRdmpRules(projectId)
    if (res.code !== 0) throw new Error(res.message || '刷新失败')
    if (props.project.id !== projectId) return
    ElMessage.success(res.message || 'RDMP 规则已刷新')
    page.value = 1
    await load()
  } catch (error) {
    if (props.project.id === projectId) ElMessage.error(error.message || '刷新 RDMP 规则失败')
  } finally {
    if (props.project.id === projectId) refreshing.value = false
  }
}

async function openDetail(row) {
  const projectId = props.project.id
  try {
    const res = await fetchProjectRdmpRuleDetail(projectId, row.rule_id)
    if (res.code !== 0) throw new Error(res.message || '读取详情失败')
    if (props.project.id !== projectId) return
    detail.value = res.data
    detailVisible.value = true
  } catch (error) {
    if (props.project.id === projectId) ElMessage.error(error.message || '读取规则详情失败')
  }
}

async function previewInverse(row) {
  const projectId = props.project.id
  previewingRuleId.value = row.rule_id
  try {
    const res = await previewProjectRdmpRuleInverse(projectId, row.rule_id)
    if (res.code !== 0) throw new Error(res.message || '逆向构建预检失败')
    if (props.project.id !== projectId) return
    preview.value = res.data
    previewVisible.value = true
    ElMessage.success(res.message || '逆向构建预检完成')
  } catch (error) {
    if (props.project.id === projectId) ElMessage.error(error.message || '逆向构建预检失败')
  } finally {
    if (props.project.id === projectId) previewingRuleId.value = ''
  }
}

watch(() => props.project.id, () => {
  // 详情、预检结果均属于某个项目，切换时必须完全丢弃。
  page.value = 1
  keyword.value = ''
  data.value = null
  detail.value = null
  detailVisible.value = false
  preview.value = null
  previewVisible.value = false
  previewingRuleId.value = ''
  load()
})
onMounted(load)
</script>

<style scoped>
.rule-profile-page { overflow-y: auto; height: 100%; }
.profile-hero, .rules-heading, .hero-actions { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.profile-hero { margin-bottom: 16px; }.section-title { margin: 0; }.profile-subtitle { margin: 6px 0 0; color: var(--muted-fg); font-size: 13px; }.profile-alert { margin-bottom: 16px; }.rules-card { margin-bottom: 0; }.profile-pagination { margin-top: 14px; justify-content: flex-end; }.rule-detail { padding: 12px; }.detail-title { margin: 20px 0 8px; }.preview-summary { margin-top: 16px; }.detail-json { max-height: calc(100vh - 360px); overflow: auto; margin: 0; padding: 12px; background: var(--bg); border-radius: 6px; color: var(--fg); font-size: 12px; line-height: 1.55; white-space: pre-wrap; word-break: break-word; }
@media (max-width: 768px) { .profile-hero, .rules-heading { align-items: flex-start; flex-direction: column; } }
</style>
