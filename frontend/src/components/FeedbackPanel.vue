<template>
  <div class="feedback-page">
    <el-row :gutter="16">
      <!-- 左：提交表单 -->
      <el-col :xs="24" :lg="9">
        <el-card class="section-card" shadow="never">
          <template #header>
            <div class="card-header">
              <span>提交问题反馈</span>
            </div>
          </template>

          <el-form ref="formRef" :model="form" :rules="rules" label-width="92px" label-position="right">
            <el-form-item label="问题标题" prop="title">
              <el-input v-model="form.title" placeholder="一句话概括问题，如：知情同意书无法生成表达式" maxlength="120" show-word-limit />
            </el-form-item>

            <el-row :gutter="12">
              <el-col :span="12">
                <el-form-item label="类型" prop="type">
                  <el-select v-model="form.type" style="width: 100%">
                    <el-option v-for="o in TYPE_OPTIONS" :key="o.value" :label="o.label" :value="o.value" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item v-if="form.type === 'bug'" label="严重程度" prop="severity">
                  <el-select v-model="form.severity" style="width: 100%">
                    <el-option v-for="o in SEVERITY_OPTIONS" :key="o.value" :label="o.label" :value="o.value" />
                  </el-select>
                </el-form-item>
              </el-col>
            </el-row>

            <el-form-item label="详细描述" prop="description">
              <el-input
                v-model="form.description"
                type="textarea"
                :rows="4"
                placeholder="请描述问题的具体表现、预期与实际结果"
                maxlength="2000"
                show-word-limit
              />
            </el-form-item>

            <el-form-item label="截图">
              <el-upload
                v-model:file-list="screenshotList"
                list-type="picture-card"
                :auto-upload="false"
                accept="image/*"
                :limit="5"
              >
                <el-icon><Plus /></el-icon>
              </el-upload>
              <div class="tip-text">最多 5 张，支持上传图片（非必填）</div>
            </el-form-item>

            <el-collapse v-model="extraOpen" class="extra-collapse">
              <el-collapse-item name="extra">
                <template #title>
                  <span class="collapse-title">补充信息（选填）</span>
                </template>
                <el-form-item label="复现步骤">
                  <el-input
                    v-model="form.steps"
                    type="textarea"
                    :rows="3"
                    placeholder="1. 打开…  2. 点击…  3. 出现…"
                    maxlength="2000"
                  />
                </el-form-item>
                <el-form-item label="环境/版本">
                  <el-input v-model="form.environment" placeholder="如：Chrome 120 / 内网环境" />
                </el-form-item>
                <el-form-item label="来源页面">
                  <el-input v-model="form.source_page" placeholder="如：问题上报页 / 规则构建页" />
                </el-form-item>
                <el-form-item label="联系方式">
                  <el-input v-model="form.contact" placeholder="企业微信 / 邮箱，便于回访" />
                </el-form-item>
              </el-collapse-item>
            </el-collapse>

            <el-form-item>
              <el-button type="primary" :loading="submitting" @click="handleSubmit">提交反馈</el-button>
              <el-button @click="resetForm">重置</el-button>
            </el-form-item>
          </el-form>
        </el-card>
      </el-col>

      <!-- 右：列表 -->
      <el-col :xs="24" :lg="15">
        <el-card class="section-card" shadow="never">
          <template #header>
            <div class="card-header">
              <span>问题列表</span>
              <el-button text type="primary" :icon="Refresh" @click="loadList">刷新</el-button>
            </div>
          </template>

          <!-- 状态统计 -->
          <div class="stats-row">
            <el-tag
              v-for="s in STATUS_OPTIONS"
              :key="s.value"
              :type="statusTag(s.value)"
              effect="light"
              class="stat-tag"
            >
              {{ s.label }}：{{ stats[s.value] || 0 }}
            </el-tag>
          </div>

          <!-- 筛选 -->
          <el-form :inline="true" class="filter-row">
            <el-form-item label="类型">
              <el-select v-model="filters.type" placeholder="全部" clearable style="width: 120px" @change="onFilterChange">
                <el-option v-for="o in TYPE_OPTIONS" :key="o.value" :label="o.label" :value="o.value" />
              </el-select>
            </el-form-item>
            <el-form-item label="状态">
              <el-select v-model="filters.status" placeholder="全部" clearable style="width: 120px" @change="onFilterChange">
                <el-option v-for="o in STATUS_OPTIONS" :key="o.value" :label="o.label" :value="o.value" />
              </el-select>
            </el-form-item>
            <el-form-item>
              <el-input v-model="filters.keyword" placeholder="搜索标题/描述/提交人" clearable style="width: 220px" @keyup.enter="onFilterChange" @clear="onFilterChange" />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :icon="Search" @click="onFilterChange">查询</el-button>
            </el-form-item>
          </el-form>

          <el-table v-loading="loading" :data="list" border stripe size="small" empty-text="暂无反馈">
            <el-table-column prop="title" label="标题" min-width="180" show-overflow-tooltip>
              <template #default="{ row }">
                <span class="title-link" @click="openDetail(row)">{{ row.title }}</span>
              </template>
            </el-table-column>
            <el-table-column label="类型" width="96">
              <template #default="{ row }">
                <el-tag :type="typeTag(row.type)" size="small" effect="light">{{ typeLabel(row.type) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column v-if="hasBugRows" label="严重" width="72">
              <template #default="{ row }">
                <el-tag v-if="row.type === 'bug'" :type="severityTag(row.severity)" size="small">{{ severityLabel(row.severity) }}</el-tag>
                <span v-else class="muted">-</span>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="96">
              <template #default="{ row }">
                <el-tag :type="statusTag(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="contact" label="提交人" width="110" show-overflow-tooltip />
            <el-table-column prop="created_at" label="创建时间" width="160" />
            <el-table-column label="操作" width="120" fixed="right">
              <template #default="{ row }">
                <el-button text type="primary" size="small" @click="openDetail(row)">查看</el-button>
                <el-button text type="danger" size="small" @click="handleDelete(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>

          <div class="pager">
            <el-pagination
              v-model:current-page="page"
              v-model:page-size="size"
              :total="total"
              :page-sizes="[10, 20, 50]"
              layout="total, sizes, prev, pager, next"
              background
              @current-change="loadList"
              @size-change="onSizeChange"
            />
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 详情抽屉 -->
    <el-drawer v-model="drawerVisible" title="问题详情" size="520px" direction="rtl">
      <div v-if="current" v-loading="saving">
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="标题">{{ current.title }}</el-descriptions-item>
          <el-descriptions-item label="类型">
            <el-tag :type="typeTag(current.type)" size="small" effect="light">{{ typeLabel(current.type) }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item v-if="current.type === 'bug'" label="严重程度">
            <el-tag :type="severityTag(current.severity)" size="small">{{ severityLabel(current.severity) }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag :type="statusTag(current.status)" size="small">{{ statusLabel(current.status) }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="提交人">{{ current.contact || '匿名' }}</el-descriptions-item>
          <el-descriptions-item label="来源页面">{{ current.source_page || '-' }}</el-descriptions-item>
          <el-descriptions-item label="环境">{{ current.environment || '-' }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ current.created_at }}</el-descriptions-item>
          <el-descriptions-item v-if="current.resolved_at" label="解决时间">{{ current.resolved_at }}</el-descriptions-item>
        </el-descriptions>

        <h4 class="detail-h">详细描述</h4>
        <p class="detail-p">{{ current.description }}</p>

        <template v-if="current.steps">
          <h4 class="detail-h">复现步骤</h4>
          <p class="detail-p">{{ current.steps }}</p>
        </template>

        <template v-if="current.attachments && current.attachments.length">
          <h4 class="detail-h">截图附件</h4>
          <div class="attach-list">
            <el-image
              v-for="att in current.attachments"
              :key="att.filename"
              :src="att.url"
              :preview-src-list="current.attachments.map(a => a.url)"
              fit="cover"
              class="attach-img"
            />
          </div>
        </template>

        <el-divider />

        <h4 class="detail-h">处理（维护侧）</h4>
        <el-form label-width="80px" size="small">
          <el-form-item label="状态">
            <el-select v-model="editStatus" style="width: 100%">
              <el-option v-for="o in STATUS_OPTIONS" :key="o.value" :label="o.label" :value="o.value" />
            </el-select>
          </el-form-item>
          <el-form-item label="处理人">
            <el-input v-model="editAssignee" placeholder="指派处理人（选填）" />
          </el-form-item>
          <el-form-item label="处理说明">
            <el-input v-model="editResolution" type="textarea" :rows="3" placeholder="处理结论 / 解决方案 / 拒绝理由" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="saving" @click="saveStatus">保存处理</el-button>
          </el-form-item>
        </el-form>
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Refresh, Search } from '@element-plus/icons-vue'
import {
  deleteFeedback,
  fetchFeedbackDetail,
  fetchFeedbackList,
  submitFeedback,
  updateFeedback,
} from '../api/feedback'

const TYPE_OPTIONS = [
  { value: 'bug', label: '缺陷 Bug' },
  { value: 'feature', label: '功能建议' },
  { value: 'question', label: '使用疑问' },
  { value: 'other', label: '其他' },
]
const SEVERITY_OPTIONS = [
  { value: 'low', label: '低' },
  { value: 'medium', label: '中' },
  { value: 'high', label: '高' },
  { value: 'critical', label: '紧急' },
]
const STATUS_OPTIONS = [
  { value: 'new', label: '待处理' },
  { value: 'acknowledged', label: '已确认' },
  { value: 'in_progress', label: '处理中' },
  { value: 'resolved', label: '已解决' },
  { value: 'closed', label: '已关闭' },
  { value: 'rejected', label: '不处理' },
]

const TYPE_LABEL = Object.fromEntries(TYPE_OPTIONS.map(o => [o.value, o.label]))
const SEVERITY_LABEL = Object.fromEntries(SEVERITY_OPTIONS.map(o => [o.value, o.label]))
const STATUS_LABEL = Object.fromEntries(STATUS_OPTIONS.map(o => [o.value, o.label]))
const TYPE_TAG = { bug: 'danger', feature: 'success', question: 'info', other: 'warning' }
const SEVERITY_TAG = { low: 'info', medium: '', high: 'warning', critical: 'danger' }
const STATUS_TAG = { new: 'info', acknowledged: 'warning', in_progress: 'primary', resolved: 'success', closed: 'info', rejected: 'danger' }

function typeLabel(v) { return TYPE_LABEL[v] || v }
function severityLabel(v) { return SEVERITY_LABEL[v] || v }
function statusLabel(v) { return STATUS_LABEL[v] || v }
function typeTag(v) { return TYPE_TAG[v] || 'info' }
function severityTag(v) { return SEVERITY_TAG[v] || 'info' }
function statusTag(v) { return STATUS_TAG[v] || 'info' }

// ---------------- 提交表单 ----------------
const formRef = ref()
const submitting = ref(false)
const form = reactive({
  title: '',
  type: 'bug',
  severity: 'medium',
  description: '',
  steps: '',
  environment: '',
  contact: '',
  source_page: '',
})
const screenshotList = ref([])
const extraOpen = ref([])
const rules = {
  title: [{ required: true, message: '请填写问题标题', trigger: 'blur' }],
  description: [{ required: true, message: '请填写问题描述', trigger: 'blur' }],
}

function resetForm() {
  formRef.value?.resetFields()
  form.severity = 'medium'
  form.steps = ''
  form.environment = ''
  form.contact = ''
  form.source_page = ''
  extraOpen.value = []
  screenshotList.value = []
}

async function handleSubmit() {
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  submitting.value = true
  try {
    const payload = {
      ...form,
      screenshots: screenshotList.value.map(f => f.raw).filter(Boolean),
    }
    const res = await submitFeedback(payload)
    if (res.code === 0) {
      ElMessage.success('反馈已提交，感谢你的反馈')
      resetForm()
      loadList()
    } else {
      ElMessage.error(res.message || '提交失败')
    }
  } catch (e) {
    ElMessage.error(e.message || '提交失败')
  } finally {
    submitting.value = false
  }
}

// ---------------- 列表 ----------------
const list = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(10)
const stats = ref({})
const loading = ref(false)
const filters = reactive({ type: '', status: '', keyword: '' })

const hasBugRows = computed(() => list.value.some(r => r.type === 'bug'))

async function loadList() {
  loading.value = true
  try {
    const res = await fetchFeedbackList({
      type: filters.type || undefined,
      status: filters.status || undefined,
      keyword: filters.keyword || undefined,
      page: page.value,
      size: size.value,
    })
    if (res.code === 0) {
      list.value = res.data.items
      total.value = res.data.total
      stats.value = res.data.stats
    }
  } catch (e) {
    ElMessage.error(e.message || '加载列表失败')
  } finally {
    loading.value = false
  }
}

function onFilterChange() {
  page.value = 1
  loadList()
}
function onSizeChange() {
  page.value = 1
  loadList()
}

// ---------------- 详情 / 维护 ----------------
const drawerVisible = ref(false)
const current = ref(null)
const editStatus = ref('')
const editAssignee = ref('')
const editResolution = ref('')
const saving = ref(false)

async function openDetail(row) {
  try {
    const res = await fetchFeedbackDetail(row.id)
    if (res.code === 0) {
      current.value = res.data
      editStatus.value = res.data.status
      editAssignee.value = res.data.assignee || ''
      editResolution.value = res.data.resolution || ''
      drawerVisible.value = true
    } else {
      ElMessage.error(res.message || '加载详情失败')
    }
  } catch (e) {
    ElMessage.error(e.message || '加载详情失败')
  }
}

async function saveStatus() {
  if (!current.value) return
  saving.value = true
  try {
    const res = await updateFeedback(current.value.id, {
      status: editStatus.value,
      assignee: editAssignee.value,
      resolution: editResolution.value,
    })
    if (res.code === 0) {
      ElMessage.success('处理已保存')
      current.value = res.data
      loadList()
    } else {
      ElMessage.error(res.message || '保存失败')
    }
  } catch (e) {
    ElMessage.error(e.message || '保存失败')
  } finally {
    saving.value = false
  }
}

async function handleDelete(row) {
  try {
    await ElMessageBox.confirm(`确认删除「${row.title}」？此操作不可恢复。`, '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    const res = await deleteFeedback(row.id)
    if (res.code === 0) {
      ElMessage.success('已删除')
      loadList()
    } else {
      ElMessage.error(res.message || '删除失败')
    }
  } catch (e) {
    ElMessage.error(e.message || '删除失败')
  }
}

onMounted(loadList)
</script>

<style scoped>
.feedback-page {
  padding: 4px;
}
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-weight: 600;
}
.tip-text {
  color: var(--muted-fg);
  font-size: 12px;
  margin-top: 6px;
}
.extra-collapse {
  border: none;
  margin-bottom: 8px;
}
.collapse-title {
  font-size: 13px;
  color: var(--muted-fg);
}
.stats-row {
  margin-bottom: 12px;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.stat-tag {
  cursor: default;
}
.filter-row {
  margin-bottom: 12px;
}
.title-link {
  color: var(--primary);
  cursor: pointer;
}
.title-link:hover {
  text-decoration: underline;
}
.muted {
  color: var(--muted-fg);
}
.pager {
  margin-top: 14px;
  display: flex;
  justify-content: flex-end;
}
.detail-h {
  margin: 16px 0 6px;
  font-size: 14px;
  color: var(--fg);
}
.detail-p {
  margin: 0;
  white-space: pre-wrap;
  line-height: 1.7;
  color: var(--muted-fg);
  background: var(--bg);
  padding: 10px 12px;
  border-radius: 4px;
}
.attach-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.attach-img {
  width: 120px;
  height: 120px;
  border-radius: 4px;
  border: 1px solid var(--border);
}
</style>
