<template>
  <div class="project-details-page">
    <section class="section-card detail-hero">
      <div>
        <h3 class="section-title">项目详情 · {{ project.name }}</h3>
        <p>项目与 RDMP 映射信息已持久化保存；此页面展示最近同步的数据快照。</p>
      </div>
      <div class="hero-actions">
        <el-button @click="$emit('back')">返回项目列表</el-button>
      </div>
    </section>

    <section class="section-card">
      <el-descriptions :column="2" border size="small">
        <el-descriptions-item label="项目名称">{{ project.name }}</el-descriptions-item>
        <el-descriptions-item label="RDMP 项目">{{ project.rdmp_project_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="项目状态"><el-tag :type="statusTag(project.init_status)" size="small">{{ statusLabel(project.init_status) }}</el-tag></el-descriptions-item>
        <el-descriptions-item label="RDMP 项目 ID">{{ project.rdmp_project_id || '-' }}</el-descriptions-item>
        <el-descriptions-item label="版本 / 快照">{{ project.rdmp_version_id || '-' }} / {{ project.rdmp_snapshot_id || '-' }}</el-descriptions-item>
        <el-descriptions-item label="最近更新">{{ project.updated_at || '-' }}</el-descriptions-item>
      </el-descriptions>
    </section>

    <section class="section-card" v-loading="loading">
      <el-alert v-if="!loading && !data?.synced" type="info" :closable="false" show-icon :title="data?.message || 'RDMP 数据尚未同步，请等待初始化完成'" />
      <template v-else-if="data?.synced">
        <div class="stat-grid">
          <div v-for="item in statItems" :key="item.label" class="stat-item"><div class="num">{{ item.value }}</div><div class="label">{{ item.label }}</div></div>
        </div>
        <el-tabs v-model="activeTab" type="border-card" class="detail-tabs">
          <el-tab-pane label="项目信息" name="project"><el-descriptions :column="2" border size="small"><el-descriptions-item label="项目 ID">{{ data.project?.id || '-' }}</el-descriptions-item><el-descriptions-item label="项目编号">{{ data.project?.code || '-' }}</el-descriptions-item><el-descriptions-item label="状态">{{ data.project?.status || '-' }}</el-descriptions-item><el-descriptions-item label="合作组织">{{ data.project?.tenant_name || '-' }}</el-descriptions-item><el-descriptions-item label="当前版本">{{ data.active_version?.code || data.active_version?.id || '-' }}</el-descriptions-item><el-descriptions-item label="当前快照">{{ data.active_snapshot?.name || data.active_snapshot?.id || '-' }}</el-descriptions-item></el-descriptions></el-tab-pane>
          <el-tab-pane v-for="tab in dataTabs" :key="tab.key" :name="tab.key" :label="`${tab.label} (${(data[tab.key] || []).length})`" lazy>
            <el-table :data="data[tab.key] || []" border stripe size="small" max-height="520" :empty-text="`暂无${tab.label}`">
              <el-table-column v-for="column in tab.columns" :key="column.key" :prop="column.key" :label="column.label" :min-width="column.width || 140" show-overflow-tooltip />
            </el-table>
          </el-tab-pane>
        </el-tabs>
      </template>
    </section>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchProjectRdmpData } from '../api'

const props = defineProps({ project: { type: Object, required: true } })
defineEmits(['back'])

const data = ref(null)
const loading = ref(false)
const activeTab = ref('project')
const statusLabel = (value) => ({ initializing: '初始化中', ready: '就绪', failed: '失败' }[value] || value)
const statusTag = (value) => ({ initializing: 'warning', ready: 'success', failed: 'danger' }[value] || 'info')
const statItems = computed(() => [
  ['visit_count', '访视'], ['form_count', 'CRF 表单'], ['group_count', '字段组'], ['field_count', '字段'], ['rule_count', '逻辑规则'], ['version_count', '版本'],
].map(([key, label]) => ({ label, value: data.value?.summary?.[key] || 0 })))
const dataTabs = [
  { key: 'versions', label: '版本', columns: [{ key: 'id', label: '版本 ID' }, { key: 'code', label: '版本号' }, { key: 'env_name', label: '环境' }, { key: 'status', label: '状态' }] },
  { key: 'snapshots', label: '快照', columns: [{ key: 'id', label: '快照 ID' }, { key: 'name', label: '快照名称' }, { key: 'status', label: '状态' }] },
  { key: 'visits', label: '访视', columns: [{ key: 'order', label: '序号', width: 80 }, { key: 'oid', label: '访视 OID' }, { key: 'name', label: '访视名称' }, { key: 'type', label: '类型' }] },
  { key: 'forms', label: 'CRF 表单', columns: [{ key: 'oid', label: '表单 OID' }, { key: 'name', label: '表单名称' }, { key: 'repeatability', label: '重复性' }, { key: 'approval_status', label: '审批状态' }] },
  { key: 'groups', label: '字段组', columns: [{ key: 'oid', label: '字段组 OID' }, { key: 'name', label: '字段组名称' }, { key: 'form_id', label: '所属表单 ID' }] },
  { key: 'fields', label: '字段', columns: [{ key: 'oid', label: '字段 OID' }, { key: 'name', label: '字段名称' }, { key: 'form_name', label: '所属表单' }, { key: 'group_name', label: '所属字段组' }, { key: 'data_type', label: '数据类型' }] },
  { key: 'rules', label: '逻辑规则', columns: [{ key: 'oid', label: '规则 OID' }, { key: 'name', label: '规则名称' }, { key: 'scene', label: '场景' }, { key: 'status', label: '状态' }, { key: 'desc', label: '描述' }] },
]

async function load() {
  loading.value = true
  try {
    const res = await fetchProjectRdmpData(props.project.id)
    if (res.code !== 0) throw new Error(res.message || '加载项目详情失败')
    data.value = res.data
  } catch (error) {
    data.value = { synced: false, message: error.message || '加载项目详情失败' }
    ElMessage.error(data.value.message)
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.detail-hero { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.detail-hero .section-title { margin: 0; }
.detail-hero p { margin: 8px 0 0; color: var(--muted-fg); font-size: 13px; }
.hero-actions { display: flex; gap: 8px; flex-shrink: 0; }
.detail-tabs { margin-top: 16px; }
@media (max-width: 640px) { .detail-hero { flex-direction: column; } .hero-actions { width: 100%; } }
</style>
