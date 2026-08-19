<template>
  <div>
    <div class="section-card">
      <el-alert type="success" :closable="false" show-icon>
        <template #title>
          当前项目：{{ activeProject.name }}
        </template>
        DVP 文件将保存至项目 <code>dvp/</code> 目录；RDMP 推送将使用项目映射上下文。
      </el-alert>
    </div>

    <div class="section-card">
      <h3 class="section-title">上传 DVP 文件</h3>
      <el-upload
        drag
        :auto-upload="false"
        :limit="1"
        accept=".xlsx,.xls"
        :on-change="handleFileChange"
        :on-remove="handleFileRemove"
        :file-list="fileList"
      >
        <el-icon style="font-size: 48px; color: var(--muted-fg)"><UploadFilled /></el-icon>
        <div>将 DVP Excel 文件拖到此处，或<em>点击上传</em></div>
        <template #tip>
          <div class="el-upload__tip">支持 .xlsx / .xls，模板参考 DVP文件.xlsx</div>
        </template>
      </el-upload>

      <el-collapse v-model="guideOpen" style="margin-top: 16px">
        <el-collapse-item title="操作说明（建议顺序：预览解析 → 本地构建 → 试运行 → 正式创建）" name="guide">
          <div class="action-guide-list">
            <div v-for="item in ACTION_GUIDES" :key="item.key" class="action-guide-item">
              <el-tag :type="item.tagType" size="small">{{ item.label }}</el-tag>
              <p>{{ item.desc }}</p>
            </div>
          </div>
        </el-collapse-item>
      </el-collapse>

      <div style="margin-top: 16px; display: flex; flex-wrap: wrap; gap: 12px">
        <el-button type="primary" :loading="parsing" :disabled="!canOperate" @click="handleParse">
          {{ parsing ? '正在解析（AI 分类中，请耐心等待）…' : '预览解析' }}
        </el-button>
        <el-button type="success" :loading="building" :disabled="!canOperate" @click="handleBuild">
          {{ building ? '正在构建…' : '本地构建草案' }}
        </el-button>
        <el-button type="warning" :loading="pushingDry" :disabled="!canOperate" @click="handlePush(true)">
          {{ pushingDry ? '试运行中…' : 'RDMP 试运行' }}
        </el-button>
        <el-button type="danger" :loading="pushing" :disabled="!canOperate" @click="handlePush(false)">
          {{ pushing ? '推送中…' : '推送到 RDMP 创建' }}
        </el-button>
      </div>
      <div v-if="parsing && parseProgress.total > 0" style="margin-top: 12px">
        <el-progress
          :percentage="parseProgressPercent"
          :stroke-width="18"
          :text-inside="true"
          :format="(p) => `${parseProgress.completed} / ${parseProgress.total}（${p}%`"
        />
      </div>
      <p v-if="parsing" class="hint" style="color: var(--warning); margin-top: 8px">
        AI 正在分批分类 DVP 核查条目（每批 30 条），请勿离开页面…
      </p>
      <div v-if="building && buildProgress.total > 0" style="margin-top: 12px">
        <el-progress
          :percentage="buildProgressPercent"
          :stroke-width="18"
          :text-inside="true"
          status="success"
          :format="(p) => `${buildProgress.completed} / ${buildProgress.total}（${p}%`"
        />
        <p class="hint" style="color: var(--warning); margin-top: 6px">
          {{ buildPhase === 'save' ? '正在保存构建记录…' : 'AI 正在分批分类（每批 30 条）…' }}
        </p>
      </div>
      <div v-if="(pushing || pushingDry) && pushProgress.total > 0" style="margin-top: 12px">
        <el-progress
          :percentage="pushProgressPercent"
          :stroke-width="18"
          :text-inside="true"
          status="warning"
          :format="(p) => `${pushProgress.completed} / ${pushProgress.total}（${p}%`"
        />
        <p class="hint" style="color: var(--warning); margin-top: 6px">
          {{ pushPhase === 'push' ? (pushingDry ? '正在逐条试运行…' : '正在逐条推送 RDMP…') : 'AI 正在分批分类（每批 30 条）…' }}
        </p>
      </div>
      <p v-if="activeDvpLabel" class="result-meta">当前使用：{{ activeDvpLabel }}</p>
      <p v-else-if="dvpFiles.length" class="result-meta">请上传新文件，或点击下方列表中的「使用」选择已有 DVP</p>
    </div>

    <div class="section-card">
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px">
        <h3 class="section-title" style="margin: 0">已上传 DVP 文件</h3>
        <el-button size="small" :loading="dvpFilesLoading" @click="loadDvpFiles">刷新</el-button>
      </div>
      <el-table
        v-loading="dvpFilesLoading"
        :data="dvpFiles"
        border
        stripe
        size="small"
        empty-text="暂无 DVP 文件，请上传"
      >
        <el-table-column prop="name" label="文件名" min-width="200" show-overflow-tooltip />
        <el-table-column label="大小" width="100" align="right">
          <template #default="{ row }">{{ formatSize(row.size) }}</template>
        </el-table-column>
        <el-table-column label="上传时间" width="180">
          <template #default="{ row }">{{ formatBeijingTime(row.modified_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="200" align="center">
          <template #default="{ row }">
            <el-button link type="primary" @click="selectExistingDvp(row.name)">使用</el-button>
            <el-button link type="primary" @click="handleDownloadDvp(row.name)">下载</el-button>
            <el-button link type="danger" @click="handleDeleteDvp(row.name)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <div
      v-for="result in actionResultList"
      :key="result.action"
      class="section-card action-result-card"
    >
      <div class="action-result-header">
        <h3 class="section-title" style="margin: 0">{{ actionTitle(result.action) }}</h3>
        <span class="action-result-time">{{ formatBeijingTime(result.at) }}</span>
      </div>

      <el-alert
        :type="result.success ? 'success' : 'error'"
        :closable="false"
        show-icon
        :title="result.message"
        :description="!result.success && result.errorDetail ? result.errorDetail : undefined"
        style="margin-bottom: 12px"
      />

      <el-collapse v-if="!result.success && (result.errorDetail || result.errorTraceback)" style="margin-bottom: 12px">
        <el-collapse-item title="查看错误详情" name="error">
          <div v-if="result.errorDetail" style="margin-bottom: 8px; color: var(--destructive); font-weight: 600;">
            {{ result.errorDetail }}
          </div>
          <pre v-if="result.errorTraceback" style="background: var(--destructive-soft); padding: 12px; border-radius: 4px; font-size: 12px; color: var(--destructive); overflow-x: auto; white-space: pre-wrap; word-break: break-all; max-height: 400px; overflow-y: auto;">{{ result.errorTraceback }}</pre>
        </el-collapse-item>
      </el-collapse>

      <template v-if="result.success && result.summary">
        <div class="stat-grid">
          <div class="stat-item">
            <div class="num">{{ result.summary.total_rows }}</div>
            <div class="label">DVP 条目</div>
          </div>
          <div class="stat-item">
            <div class="num">{{ result.summary.auto_count }}</div>
            <div class="label">可自动生成</div>
          </div>
          <div class="stat-item">
            <div class="num">{{ result.summary.manual_count }}</div>
            <div class="label">需人工完善</div>
          </div>
          <div v-for="(count, type) in result.summary.type_stats" :key="type" class="stat-item">
            <div class="num">{{ count }}</div>
            <div class="label">{{ typeLabel(type) }}</div>
          </div>
        </div>
        <p v-if="result.filename" class="result-meta">文件：{{ result.filename }}</p>
        <p v-if="result.recordId" class="result-meta">构建记录 ID：{{ result.recordId }}</p>
        <el-alert
          v-if="result.summary?.manual_count > 0"
          type="warning"
          :closable="false"
          show-icon
          style="margin-top: 12px"
          :title="`${result.summary.manual_count} 条规则需人工完善`"
          :description="result.manualReasons?.length
            ? result.manualReasons.join('；')
            : '部分字段未能自动识别，请在下方规则表中完善路径与表达式'"
        />
        <el-alert
          v-else-if="result.classificationSource"
          :type="result.classificationSource === 'cursor_sdk' ? 'success' : 'warning'"
          :closable="false"
          show-icon
          style="margin-top: 12px"
          :title="result.classificationSource === 'cursor_sdk' ? '核查类型由 Cursor SDK AI 识别' : 'Cursor 未就绪，分类结果不可用'"
          :description="result.classificationError || 'AI 分类未生效，请检查超级管理中的 Cursor API Key 或查看后端日志'"
        />
      </template>

      <el-collapse v-if="result.success && result.formMapping && result.formMapping.matchedForms?.length" style="margin-top: 12px">
        <el-collapse-item :title="`表单匹配（${result.formMapping.matchedForms.length} 个）`" name="form_mapping">
          <div v-if="result.formMapping.labStructuralCount > 0" style="margin-bottom: 8px">
            <el-tag type="info" size="small" style="margin-right: 4px">LAB 结构发现</el-tag>
            <span style="font-size: 13px; color: var(--muted-fg)">
              通过字段结构（SYSLBORRES + LBCLSIG + ZCZFW）自动发现
            </span>
          </div>
          <el-table :data="result.formMapping.matchedForms" border stripe size="small">
            <el-table-column prop="dvpFormName" label="DVP 表单名" min-width="160" show-overflow-tooltip />
            <el-table-column prop="rdmpFormName" label="RDMP 表单名" width="140" />
            <el-table-column prop="rdmpFormOid" label="表单 OID" width="100" />
            <el-table-column label="匹配方式" width="130" align="center">
              <template #default="{ row }">
                <el-tag :type="matchLevelTagType(row.matchLevel)" size="small">
                  {{ matchLevelLabel(row.matchLevel) }}
                </el-tag>
              </template>
            </el-table-column>
          </el-table>
          <div v-if="result.formMapping.allLabCapableForms?.length" style="margin-top: 12px">
            <h5 style="margin: 0 0 8px">项目中所有 LAB 表单</h5>
            <el-tag
              v-for="f in result.formMapping.allLabCapableForms"
              :key="f.formId || f.form_oid"
              size="small"
              style="margin: 2px"
            >{{ f.formName || f.form_name }} ({{ f.formOid || f.form_oid }})</el-tag>
          </div>
        </el-collapse-item>
      </el-collapse>

      <template v-if="result.success && result.pushSummary">
        <div class="stat-grid" style="margin-top: 12px">
          <div class="stat-item">
            <div class="num">{{ result.pushSummary.total }}</div>
            <div class="label">总计</div>
          </div>
          <div class="stat-item">
            <div class="num" style="color: var(--success)">
              {{ result.pushSummary.success + (result.pushSummary.dry_run_ok || 0) }}
            </div>
            <div class="label">{{ result.dryRun ? '校验通过' : '创建成功' }}</div>
          </div>
          <div class="stat-item">
            <div class="num" style="color: var(--destructive)">{{ result.pushSummary.failed }}</div>
            <div class="label">失败</div>
          </div>
          <div class="stat-item">
            <div class="num" style="color: var(--warning)">{{ result.pushSummary.skipped }}</div>
            <div class="label">跳过</div>
          </div>
        </div>
        <el-table
          v-if="result.pushResults?.length"
          :data="result.pushResults"
          border
          stripe
          size="small"
          style="margin-top: 12px"
        >
          <el-table-column prop="seq" label="序号" width="60" align="center" />
          <el-table-column prop="rule_name" label="规则名称" min-width="180" show-overflow-tooltip />
          <el-table-column prop="check_type" label="类型" width="140" />
          <el-table-column label="状态" width="110" align="center">
            <template #default="{ row }">
              <el-tag :type="statusTagType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="message" label="说明" min-width="220" show-overflow-tooltip />
        </el-table>
      </template>

      <div v-if="result.success && result.rules?.length" style="margin-top: 16px">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px">
          <h4 style="margin: 0">生成的逻辑规则（{{ result.rules.length }} 条）</h4>
          <el-button size="small" @click="exportRules(result.rules)">导出 JSON</el-button>
        </div>
        <RuleTable :rules="result.rules" />
      </div>
    </div>

    <div class="section-card">
      <h3 class="section-title">构建历史</h3>
      <el-table v-loading="historyLoading" :data="history" border stripe size="small" empty-text="暂无历史记录">
        <el-table-column prop="filename" label="文件名" min-width="180" />
        <el-table-column prop="total_rows" label="条目数" width="80" align="center" />
        <el-table-column prop="rule_count" label="规则数" width="80" align="center" />
        <el-table-column label="构建时间" width="180">
          <template #default="{ row }">{{ formatBeijingTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="140" align="center">
          <template #default="{ row }">
            <el-button link type="primary" @click="loadHistory(row.id)">查看</el-button>
            <el-button link type="danger" @click="handleDeleteHistory(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'
import {
  parseDvpFileStream,
  buildDvpRulesStream,
  fetchBuildHistory,
  fetchBuildDetail,
  deleteBuildHistory,
  pushDvpToRdmpStream,
  fetchProjectDvpFiles,
  deleteProjectDvpFile,
  downloadProjectDvpFile,
} from '../api'
import RuleTable from './RuleTable.vue'
import { formatBeijingTime, formatBeijingTimeNow } from '../utils/time.js'
import { extractApiError, apiErrorDetail, isApiSuccess } from '../utils/apiError.js'

const props = defineProps({
  activeProject: { type: Object, required: true },
})

const ACTION_GUIDES = [
  {
    key: 'parse',
    label: '预览解析',
    tagType: 'primary',
    desc: '仅解析 Excel 并 AI 分类，在下方回显条目统计与规则草案；不写入构建历史，适合快速预览。',
  },
  {
    key: 'build',
    label: '本地构建草案',
    tagType: 'success',
    desc: '在本地完成解析与规则生成，DVP 保存到项目 dvp/ 目录，并写入构建历史；不调用 RDMP，不影响线上规则。',
  },
  {
    key: 'dry_run',
    label: 'RDMP 试运行',
    tagType: 'warning',
    desc: '连接 RDMP，解析字段、组装表达式并做语法校验；校验通过即标记成功，不会在 RDMP 创建规则。',
  },
  {
    key: 'push',
    label: '推送到 RDMP 创建',
    tagType: 'danger',
    desc: '在试运行基础上，对校验通过的规则调用 RDMP 创建接口，正式写入当前项目映射的版本/快照。',
  },
]

const ACTION_ORDER = ['parse', 'build', 'dry_run', 'push']

const projectId = computed(() => props.activeProject.id)

const guideOpen = ref(['guide'])
const fileList = ref([])
const selectedFile = ref(null)
const selectedDvpName = ref('')
const parsing = ref(false)
const parseProgress = ref({ completed: 0, total: 0 })
const parsePhase = ref('')
const building = ref(false)
const buildProgress = ref({ completed: 0, total: 0 })
const buildPhase = ref('')
const pushing = ref(false)
const pushingDry = ref(false)
const pushProgress = ref({ completed: 0, total: 0 })
const pushPhase = ref('')
const parseProgressPercent = computed(() => {
  if (!parseProgress.value.total) return 0
  return Math.round((parseProgress.value.completed / parseProgress.value.total) * 100)
})
const buildProgressPercent = computed(() => {
  if (!buildProgress.value.total) return 0
  return Math.round((buildProgress.value.completed / buildProgress.value.total) * 100)
})
const pushProgressPercent = computed(() => {
  if (!pushProgress.value.total) return 0
  return Math.round((pushProgress.value.completed / pushProgress.value.total) * 100)
})
const history = ref([])
const historyLoading = ref(false)
const dvpFiles = ref([])
const dvpFilesLoading = ref(false)
const resultsByAction = ref({
  parse: null,
  build: null,
  dry_run: null,
  push: null,
})

// ── 从 sessionStorage 恢复操作结果（刷新不丢失）──
function _persistResults() {
  try {
    const slim = {}
    for (const key of ACTION_ORDER) {
      const val = resultsByAction.value[key]
      if (!val) continue
      // pushSummary 可能很大，只保留摘要信息，详细 pushResults 需要重新操作获取
      const { pushResults, ...rest } = val
      slim[key] = rest
    }
    sessionStorage.setItem('dvp_build_results', JSON.stringify(slim))
  } catch { /* quota exceeded, ignore */ }
}

function _restoreResults() {
  try {
    const raw = sessionStorage.getItem('dvp_build_results')
    if (!raw) return
    const saved = JSON.parse(raw)
    for (const key of ACTION_ORDER) {
      if (saved[key]) {
        resultsByAction.value = {
          ...resultsByAction.value,
          [key]: { ...saved[key], pushResults: undefined },
        }
      }
    }
  } catch { /* ignore */ }
}

watch(resultsByAction, _persistResults, { deep: true })

const TYPE_LABELS = {
  REQUIRED: '必填核查',
  CONDITIONAL_REQUIRED: '条件必填',
  COMPARISON: '比较核查',
  LAB: '实验室核查',
  CUSTOM: '自定义',
}

const STATUS_LABELS = {
  success: '已创建',
  dry_run_ok: '校验通过',
  failed: '失败',
  skipped: '跳过',
}

const actionResultList = computed(() =>
  ACTION_ORDER.map((key) => resultsByAction.value[key]).filter(Boolean),
)

const canOperate = computed(() => Boolean(selectedFile.value || selectedDvpName.value))

const activeDvpLabel = computed(() => {
  if (selectedFile.value) return selectedFile.value.name
  if (selectedDvpName.value) return `${selectedDvpName.value}（已上传）`
  return ''
})

function actionTitle(action) {
  const map = {
    parse: '预览解析 · 结果',
    build: '本地构建草案 · 结果',
    dry_run: 'RDMP 试运行 · 结果',
    push: '推送到 RDMP 创建 · 结果',
  }
  return map[action] || '操作结果'
}

function formatTime() {
  return formatBeijingTimeNow()
}

function recordResult(action, payload) {
  resultsByAction.value = {
    ...resultsByAction.value,
    [action]: {
      action,
      at: formatTime(),
      ...payload,
    },
  }
}

function recordFailure(action, err, fallback) {
  const message = extractApiError(err, fallback)
  const detail = apiErrorDetail(err)
  const tb = (err && typeof err === 'object' && err.traceback) ? err.traceback : ''
  recordResult(action, {
    success: false,
    message,
    errorDetail: detail && detail !== message ? detail : '',
    errorTraceback: tb,
  })
  ElMessage.error(message)
}

function collectManualReasons(rules) {
  return [...new Set(
    (rules || [])
      .filter((rule) => rule.needs_manual && rule.manual_reason)
      .map((rule) => rule.manual_reason),
  )]
}

function normalizeFormMapping(fm) {
  if (!fm) return null
  return {
    labStructuralCount: fm.lab_structural_count || 0,
    matchedForms: (fm.matched_forms || []).map((m) => ({
      dvpFormName: m.dvp_form_name,
      rdmpFormName: m.rdmp_form_name,
      rdmpFormOid: m.rdmp_form_oid,
      matchLevel: m.match_level,
    })),
    allLabCapableForms: fm.all_lab_capable_forms || [],
  }
}

function buildParseSuccessResult(data) {
  const manualReasons = collectManualReasons(data.rules)
  return {
    success: true,
    message: `解析完成，共 ${data.summary.total_rows} 条 DVP，生成 ${data.rules.length} 条规则草案`,
    filename: data.filename,
    summary: data.summary,
    rules: data.rules,
    classificationSource: data.classification_source || '',
    classificationError: data.classification_error || '',
    manualReasons,
    formMapping: normalizeFormMapping(data.form_mapping),
  }
}

function typeLabel(type) {
  return TYPE_LABELS[type] || type
}

function matchLevelLabel(level) {
  const map = {
    exact: '精确匹配',
    bracket_split: '括号拆分',
    lab_structural: 'LAB 结构发现',
    substring: '子串包含',
  }
  return map[level] || level
}

function matchLevelTagType(level) {
  if (level === 'exact' || level === 'bracket_split') return 'success'
  if (level === 'lab_structural') return ''
  return 'warning'
}

function statusLabel(status) {
  return STATUS_LABELS[status] || status
}

function statusTagType(status) {
  const map = {
    success: 'success',
    dry_run_ok: 'warning',
    failed: 'danger',
    skipped: 'info',
  }
  return map[status] || ''
}

function resetBuildState() {
  selectedFile.value = null
  selectedDvpName.value = ''
  fileList.value = []
  resultsByAction.value = {
    parse: null,
    build: null,
    dry_run: null,
    push: null,
  }
}

function dvpSourcePayload() {
  if (selectedFile.value) {
    return { file: selectedFile.value, projectId: projectId.value }
  }
  if (selectedDvpName.value) {
    return { projectId: projectId.value, dvpFilename: selectedDvpName.value }
  }
  return null
}

function selectExistingDvp(name) {
  selectedDvpName.value = name
  selectedFile.value = null
  fileList.value = []
}

function handleFileChange(uploadFile) {
  selectedFile.value = uploadFile.raw
  fileList.value = [uploadFile]
  selectedDvpName.value = ''
}

function handleFileRemove() {
  selectedFile.value = null
  fileList.value = []
}

function formatSize(bytes) {
  if (!bytes && bytes !== 0) return '-'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

async function loadDvpFiles() {
  dvpFilesLoading.value = true
  try {
    const res = await fetchProjectDvpFiles(projectId.value)
    if (res.code === 0) {
      dvpFiles.value = res.data || []
      if (!selectedFile.value && !selectedDvpName.value && dvpFiles.value.length === 1) {
        selectedDvpName.value = dvpFiles.value[0].name
      }
    }
  } finally {
    dvpFilesLoading.value = false
  }
}

function handleDownloadDvp(name) {
  downloadProjectDvpFile(projectId.value, name)
}

async function handleDeleteDvp(name) {
  try {
    await ElMessageBox.confirm(`确定删除 DVP 文件「${name}」？`, '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    const res = await deleteProjectDvpFile(projectId.value, name)
    if (res.code === 0) {
      ElMessage.success('已删除')
      if (selectedDvpName.value === name) {
        selectedDvpName.value = ''
      }
      await loadDvpFiles()
    } else {
      ElMessage.error(res.message || '删除失败')
    }
  } catch (e) {
    ElMessage.error(e.message || '删除失败')
  }
}

async function handleParse() {
  const payload = dvpSourcePayload()
  if (!payload) return
  parsing.value = true
  parseProgress.value = { completed: 0, total: 0 }
  try {
    await parseDvpFileStream(payload, (event) => {
      if (event.type === 'total') {
        parseProgress.value.total = event.total
      } else if (event.type === 'progress') {
        parseProgress.value.completed = event.completed
        parseProgress.value.total = event.total
      } else if (event.type === 'done') {
        if (event.data) {
          const result = buildParseSuccessResult(event.data)
          recordResult('parse', result)
          if (result.summary?.manual_count > 0) {
            ElMessage.warning(`${result.summary.manual_count} 条规则需人工完善`)
          } else {
            ElMessage.success('解析完成')
          }
          loadDvpFiles()
        }
      } else if (event.type === 'error') {
        recordFailure('parse', event, '解析失败')
      }
    })
  } catch (e) {
    recordFailure('parse', e, '解析失败')
  } finally {
    parsing.value = false
  }
}

async function handleBuild() {
  const payload = dvpSourcePayload()
  if (!payload) return
  building.value = true
  buildProgress.value = { completed: 0, total: 0 }
  buildPhase.value = ''
  try {
    await buildDvpRulesStream(payload, (event) => {
      if (event.type === 'total') {
        buildProgress.value.total = event.total
        buildPhase.value = event.phase || 'classify'
      } else if (event.type === 'progress') {
        buildProgress.value.completed = event.completed
        buildProgress.value.total = event.total
        buildPhase.value = event.phase || 'classify'
      } else if (event.type === 'done') {
        const d = event.data
        recordResult('build', {
          success: true,
          message: '本地构建完成，已保存至项目 dvp/ 目录',
          filename: d.filename,
          summary: d.summary,
          rules: d.rules,
          recordId: d.record_id,
          classificationSource: d.classification_source || '',
          classificationError: d.classification_error || '',
          manualReasons: collectManualReasons(d.rules),
          formMapping: normalizeFormMapping(d.form_mapping),
        })
        ElMessage.success('构建完成')
        loadHistoryList()
        loadDvpFiles()
      } else if (event.type === 'error') {
        recordFailure('build', event, '构建失败')
      }
    })
  } catch (e) {
    recordFailure('build', e, '构建失败')
  } finally {
    building.value = false
  }
}

async function handlePush(dryRun) {
  const payload = dvpSourcePayload()
  if (!payload) return
  if (props.activeProject.init_status !== 'ready') {
    ElMessage.warning('项目尚未初始化完成')
    return
  }

  const action = dryRun ? 'dry_run' : 'push'

  if (!dryRun) {
    try {
      await ElMessageBox.confirm(
        '将把 DVP 中可自动识别的规则创建到 RDMP 逻辑规则列表，是否继续？',
        '确认推送',
        { type: 'warning' },
      )
    } catch {
      return
    }
  }

  if (dryRun) {
    pushingDry.value = true
  } else {
    pushing.value = true
  }
  pushProgress.value = { completed: 0, total: 0 }
  pushPhase.value = ''

  try {
    await pushDvpToRdmpStream({
      ...payload,
      rdmpConfig: null,
      dryRun,
      localProjectId: projectId.value,
    }, (event) => {
      if (event.type === 'total') {
        pushProgress.value.total = event.total
        pushPhase.value = event.phase || 'classify'
      } else if (event.type === 'progress') {
        pushProgress.value.completed = event.completed
        pushProgress.value.total = event.total
        pushPhase.value = event.phase || 'push'
      } else if (event.type === 'done') {
        const d = event.data
        const s = d.summary
        const okCount = s.success + (s.dry_run_ok || 0)
        recordResult(action, {
          success: true,
          message: dryRun
            ? `试运行完成：${okCount}/${s.total} 条语法校验通过，未创建规则`
            : `推送完成：${okCount}/${s.total} 条已创建到 RDMP`,
          filename: activeDvpLabel.value,
          pushSummary: s,
          pushResults: d.results,
          dryRun,
          formMapping: normalizeFormMapping(d.form_mapping),
        })
        ElMessage.success(dryRun ? '试运行完成' : '推送完成')
      } else if (event.type === 'error') {
        recordFailure(action, event, dryRun ? '试运行失败' : '推送失败')
      }
    })
  } catch (e) {
    recordFailure(action, e, dryRun ? '试运行失败' : '推送失败')
  } finally {
    pushingDry.value = false
    pushing.value = false
  }
}

async function loadHistoryList() {
  historyLoading.value = true
  try {
    const res = await fetchBuildHistory()
    if (res.code === 0) {
      history.value = res.data
    }
  } catch (e) {
    ElMessage.error(e.message || '加载历史记录失败')
  } finally {
    historyLoading.value = false
  }
}

async function loadHistory(id) {
  try {
    const res = await fetchBuildDetail(id)
    if (res.code === 0) {
      recordResult('build', {
        success: true,
        message: `已加载历史构建记录（${res.data.filename}）`,
        filename: res.data.filename,
        summary: {
          total_rows: res.data.total_rows,
          type_stats: res.data.type_stats,
          auto_count: res.data.rules.filter((r) => !r.needs_manual).length,
          manual_count: res.data.rules.filter((r) => r.needs_manual).length,
        },
        rules: res.data.rules,
        recordId: id,
      })
      ElMessage.success('已加载历史记录')
    }
  } catch (e) {
    ElMessage.error('加载历史失败')
  }
}

async function handleDeleteHistory(row) {
  try {
    await ElMessageBox.confirm(
      `确定删除构建记录「${row.filename}」？此操作不可恢复。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    return
  }
  try {
    const res = await deleteBuildHistory(row.id)
    if (res.code === 0) {
      ElMessage.success('已删除')
      const buildResult = resultsByAction.value.build
      if (buildResult?.recordId === row.id) {
        resultsByAction.value = { ...resultsByAction.value, build: null }
      }
      await loadHistoryList()
    } else {
      ElMessage.error(res.message || '删除失败')
    }
  } catch (e) {
    ElMessage.error(e.message || '删除失败')
  }
}

function exportRules(rules) {
  const blob = new Blob([JSON.stringify(rules, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `dvp_rules_${Date.now()}.json`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

onMounted(() => {
  _restoreResults()
  loadHistoryList()
  loadDvpFiles()
})

watch(projectId, () => {
  resetBuildState()
  loadDvpFiles()
})
</script>

<style scoped>
.action-guide-list {
  display: grid;
  gap: 12px;
}
.action-guide-item p {
  margin: 6px 0 0;
  font-size: 13px;
  color: var(--muted-fg);
  line-height: 1.6;
}
.action-result-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
  gap: 12px;
}
.action-result-time {
  font-size: 12px;
  color: var(--muted-fg);
  white-space: nowrap;
}
.result-meta {
  color: var(--muted-fg);
  font-size: 13px;
  margin: 8px 0 0;
}
.action-result-card + .action-result-card {
  margin-top: 0;
}
</style>
