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

      <p v-if="activeDvpLabel" class="result-meta">当前使用：{{ activeDvpLabel }}</p>
      <p v-else-if="dvpFiles.length" class="result-meta">请上传新文件，或点击下方列表中的「使用」选择已有 DVP</p>
    </div>

    <div class="section-card">
      <div class="workflow-heading">
        <div>
          <h3 class="section-title" style="margin: 0">规则构建流程</h3>
          <p class="hint">按顺序完成预览、构建、试运行和正式创建；每一步的结果会保留在对应标签页。</p>
        </div>
        <el-tag type="info" effect="plain">4 步流程</el-tag>
      </div>
      <el-alert
        class="workflow-source-status"
        :type="activeDvpLabel ? 'success' : 'info'"
        :closable="false"
        show-icon
        :title="activeDvpLabel ? `当前 DVP：${activeDvpLabel}` : '请先上传或选择一个 DVP 文件，再开始第 1 步解析'"
      />
      <el-tabs v-model="activeStep" class="workflow-tabs" stretch>
        <el-tab-pane v-for="item in ACTION_GUIDES" :key="item.key" :name="item.key">
          <template #label>
            <span>{{ item.step }}. {{ item.label }}</span>
          </template>
          <div class="workflow-tab-content">
            <el-tag :type="item.tagType" size="small">第 {{ item.step }} 步</el-tag>
            <p class="workflow-description">{{ item.desc }}</p>
            <el-button
              :type="item.buttonType"
              :loading="actionLoading(item.key)"
              :disabled="!canOperate || (item.key === 'push' && !canCreate)"
              @click="runAction(item.key)"
            >
              {{ actionButtonLabel(item.key) }}
            </el-button>
            <p v-if="item.key === 'push' && !dryRunChecked" class="hint workflow-progress-hint">
              请先完成第 3 步 RDMP 试运行，再进行正式创建。
            </p>
            <p v-else-if="item.key === 'push' && dryRunFailureCount > 0" class="hint workflow-progress-hint">
              试运行发现 {{ dryRunFailureCount }} 条失败规则；请先处理失败项后重新试运行，避免正式创建产生部分失败。
            </p>

            <div v-if="item.key === 'parse' && parsing" class="workflow-progress">
              <el-progress v-if="parseProgress.total > 0" :percentage="parseProgressPercent" :stroke-width="18" :text-inside="true" :format="progressLabel(parseProgress)" />
              <div class="parse-operation-controls">
                <el-button size="small" :type="parsePaused ? 'success' : 'warning'" plain @click="toggleParsePause">
                  {{ parsePaused ? '继续解析' : '暂停解析' }}
                </el-button>
                <el-button size="small" type="danger" plain :loading="parseTerminating" @click="terminateParse">
                  终止解析
                </el-button>
              </div>
            </div>
            <p v-if="item.key === 'parse' && parsing" class="hint workflow-progress-hint">
              {{ parsePaused ? '解析已暂停；继续后将从当前进度读取剩余结果。' : '正在按本地规则模板解析 DVP 核查条目，请勿离开页面…' }}
            </p>

            <div v-if="item.key === 'build' && building && buildProgress.total > 0" class="workflow-progress">
              <el-progress :percentage="buildProgressPercent" :stroke-width="18" :text-inside="true" status="success" :format="progressLabel(buildProgress)" />
              <p class="hint workflow-progress-hint">{{ buildPhase === 'save' ? '正在保存构建记录…' : 'AI 正在分批分类（每批 30 条）…' }}</p>
            </div>

            <div v-if="['dry_run', 'push'].includes(item.key) && actionLoading(item.key) && pushProgress.total > 0" class="workflow-progress">
              <el-progress :percentage="pushProgressPercent" :stroke-width="18" :text-inside="true" status="warning" :format="progressLabel(pushProgress)" />
              <p class="hint workflow-progress-hint">{{ pushStatus || (pushPhase === 'push' ? (pushingDry ? '正在逐条试运行…' : '正在逐条推送 RDMP…') : '正在解析 DVP 条目…') }}</p>
              <div v-if="pushCurrentRule?.rule_name || pushCurrentRule?.rule_oid" class="push-current-rule">
                当前规则：{{ pushCurrentRule.rule_oid || '-' }} · {{ pushCurrentRule.rule_name || '未命名规则' }}
              </div>
              <el-alert v-if="pushLastItem" class="push-last-result" :type="pushLastItem.status === 'failed' ? 'error' : 'success'" :closable="false" show-icon>
                刚完成：{{ pushLastItem.rule_oid || '-' }} · {{ STATUS_LABELS[pushLastItem.status] || pushLastItem.status }}{{ pushLastItem.message ? `：${pushLastItem.message}` : '' }}
              </el-alert>
            </div>
          </div>
        </el-tab-pane>
      </el-tabs>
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
      v-for="result in activeActionResult"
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

      <RequiredRuleMetrics
        v-if="result.success && result.requiredMetrics?.total > 0"
        :metrics="result.requiredMetrics"
      />

      <el-collapse
        v-if="result.success && result.formMapping && (result.formMapping.matchedForms?.length || result.formMapping.unmatchedForms?.length)"
        style="margin-top: 12px"
      >
        <el-collapse-item
          :title="`表单匹配（已匹配 ${result.formMapping.matchedForms.length} 个，待完善 ${result.formMapping.unmatchedRuleCount} 条）`"
          name="form_mapping"
        >
          <div v-if="result.formMapping.labStructuralCount > 0" style="margin-bottom: 8px">
            <el-tag type="info" size="small" style="margin-right: 4px">LAB 结构发现</el-tag>
            <span style="font-size: 13px; color: var(--muted-fg)">
              通过字段结构（SYSLBORRES + LBCLSIG + ZCZFW）自动发现
            </span>
          </div>
          <el-table v-if="result.formMapping.matchedForms.length" :data="result.formMapping.matchedForms" border stripe size="small">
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
          <el-alert
            v-if="result.formMapping.unmatchedForms.length"
            type="warning"
            :closable="false"
            show-icon
            style="margin-top: 12px"
            :title="`${result.formMapping.unmatchedRuleCount} 条规则未匹配到 RDMP 表单，已标记为待完善，不会进入下一步骤`"
          />
          <el-table
            v-if="result.formMapping.unmatchedForms.length"
            :data="result.formMapping.unmatchedForms"
            border
            stripe
            size="small"
            style="margin-top: 8px"
          >
            <el-table-column prop="dvpFormName" label="未匹配的 DVP 表单" min-width="260" show-overflow-tooltip />
            <el-table-column prop="ruleCount" label="影响规则" width="100" align="center" />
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
            <div class="label failure-label">
              失败
              <el-popover
                v-if="result.pushSummary.failed > 0"
                placement="top"
                :width="560"
                trigger="hover"
                popper-class="failure-summary-popper"
              >
                <template #reference>
                  <el-icon class="failure-info-icon" aria-label="查看失败原因汇总"><InfoFilled /></el-icon>
                </template>
                <div class="failure-summary-popover">
                  <strong>失败原因汇总</strong>
                  <p>共 {{ result.pushSummary.failed }} 条，按相同原因归并：</p>
                  <ol>
                    <li v-for="entry in failureSummaryEntries(result.pushResults)" :key="entry.message">
                      <span class="failure-summary-count">{{ entry.count }} 条</span>
                      <span>{{ entry.message }}</span>
                    </li>
                  </ol>
                </div>
              </el-popover>
            </div>
          </div>
          <div class="stat-item">
            <div class="num" style="color: var(--muted-fg)">{{ result.pushSummary.skipped }}</div>
            <div class="label">RDMP 跳过</div>
          </div>
          <div v-if="result.excludedManualCount" class="stat-item">
            <div class="num" style="color: var(--warning)">{{ result.excludedManualCount }}</div>
            <div class="label manual-label">
              待完善未进入
              <el-popover
                v-if="manualSummaryEntries(result.pushSummary?.excluded_manual_rules).length"
                placement="top"
                :width="560"
                trigger="hover"
                popper-class="failure-summary-popper"
              >
                <template #reference>
                  <el-icon class="manual-info-icon" aria-label="查看待人工完善原因汇总"><InfoFilled /></el-icon>
                </template>
                <div class="failure-summary-popover">
                  <strong>待人工完善原因汇总</strong>
                  <p>共 {{ result.excludedManualCount }} 条，按相同原因归并：</p>
                  <ol>
                    <li v-for="entry in manualSummaryEntries(result.pushSummary?.excluded_manual_rules)" :key="entry.message">
                      <span class="manual-summary-count">{{ entry.count }} 条</span>
                      <span>{{ entry.message }}</span>
                    </li>
                  </ol>
                </div>
              </el-popover>
            </div>
          </div>
        </div>
        <el-alert
          v-if="result.pushSummary.failed > 0"
          type="error"
          :closable="false"
          show-icon
          style="margin-top: 12px"
          :title="`${result.pushSummary.failed} 条规则未通过，请按下方原因汇总处理后重新试运行`"
          description="点击“失败”旁的信息图标查看原因汇总；下方表格可查看每条失败规则的具体说明。"
        />
        <el-table
          v-if="result.pushResults?.length"
          :data="result.pushResults"
          border
          stripe
          size="small"
          style="margin-top: 12px"
        >
          <el-table-column prop="seq" label="序号" width="60" align="center" />
          <el-table-column prop="rule_oid" label="OID" width="130" show-overflow-tooltip />
          <el-table-column prop="rule_name" label="规则名称" min-width="180" show-overflow-tooltip />
          <el-table-column label="类型" width="140">
            <template #default="{ row }">{{ typeLabel(row.check_type) }}</template>
          </el-table-column>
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
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px">
        <h3 class="section-title" style="margin: 0">推送与试运行记录</h3>
        <el-button size="small" :loading="pushHistoryLoading" @click="loadPushHistory">刷新</el-button>
      </div>
      <el-table v-loading="pushHistoryLoading" :data="pushHistory" border stripe size="small" empty-text="暂无推送或试运行记录">
        <el-table-column prop="filename" label="文件名" min-width="200" show-overflow-tooltip />
        <el-table-column label="类型" width="100" align="center">
          <template #default="{ row }"><el-tag :type="row.dry_run ? 'warning' : 'success'" size="small">{{ row.dry_run ? '试运行' : '正式创建' }}</el-tag></template>
        </el-table-column>
        <el-table-column label="成功" width="80" align="center">
          <template #default="{ row }">{{ (row.summary?.success || 0) + (row.summary?.dry_run_ok || 0) }}</template>
        </el-table-column>
        <el-table-column label="失败" width="80" align="center">
          <template #default="{ row }"><span :class="{ 'failure-count': row.summary?.failed }">{{ row.summary?.failed || 0 }}</span></template>
        </el-table-column>
        <el-table-column label="时间" width="180"><template #default="{ row }">{{ formatBeijingTime(row.created_at) }}</template></el-table-column>
        <el-table-column label="操作" width="100" align="center"><template #default="{ row }"><el-button link type="primary" @click="loadPushRecord(row.id)">查看</el-button></template></el-table-column>
      </el-table>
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
import { InfoFilled, UploadFilled } from '@element-plus/icons-vue'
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
  fetchPushHistory,
  fetchPushHistoryDetail,
} from '../api'
import RuleTable from './RuleTable.vue'
import RequiredRuleMetrics from './RequiredRuleMetrics.vue'
import { formatBeijingTime, formatBeijingTimeNow } from '../utils/time.js'
import { extractApiError, apiErrorDetail, isApiSuccess } from '../utils/apiError.js'

const props = defineProps({
  activeProject: { type: Object, required: true },
})

const ACTION_GUIDES = [
  {
    key: 'parse',
    step: 1,
    label: '预览解析',
    tagType: 'primary',
    buttonType: 'primary',
    desc: '仅解析 Excel 并 AI 分类，在下方回显条目统计与规则草案；不写入构建历史，适合快速预览。',
  },
  {
    key: 'build',
    step: 2,
    label: '本地构建草案',
    tagType: 'success',
    buttonType: 'success',
    desc: '在本地完成解析与规则生成，DVP 保存到项目 dvp/ 目录，并写入构建历史；不调用 RDMP，不影响线上规则。',
  },
  {
    key: 'dry_run',
    step: 3,
    label: 'RDMP 试运行',
    tagType: 'warning',
    buttonType: 'warning',
    desc: '连接 RDMP，解析字段、组装表达式并做语法校验；校验通过即标记成功，不会在 RDMP 创建规则。',
  },
  {
    key: 'push',
    step: 4,
    label: '推送到 RDMP 创建',
    tagType: 'danger',
    buttonType: 'danger',
    desc: '在试运行基础上，对校验通过的规则调用 RDMP 创建接口，正式写入当前项目映射的版本/快照。',
  },
]

const ACTION_ORDER = ['parse', 'build', 'dry_run', 'push']

const projectId = computed(() => props.activeProject.id)

const activeStep = ref('parse')
const fileList = ref([])
const selectedFile = ref(null)
const selectedDvpName = ref('')
const parsing = ref(false)
const parseProgress = ref({ completed: 0, total: 0 })
const parsePhase = ref('')
const parsePaused = ref(false)
const parseTerminating = ref(false)
const parseAbortController = ref(null)
let resolveParseResume = null
const building = ref(false)
const buildProgress = ref({ completed: 0, total: 0 })
const buildPhase = ref('')
const pushing = ref(false)
const pushingDry = ref(false)
const pushProgress = ref({ completed: 0, total: 0 })
const pushPhase = ref('')
const pushStatus = ref('')
const pushCurrentRule = ref(null)
const pushLastItem = ref(null)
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
const pushHistory = ref([])
const pushHistoryLoading = ref(false)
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
  INTABLE_ACTIVATION: '表内激活',
  DYNAMIC_ACTIVATION: '动态激活',
  DERIVED_CALCULATE: '衍生计算',
  CUSTOM: '自定义',
}

const STATUS_LABELS = {
  success: '已创建',
  dry_run_ok: '校验通过',
  failed: '失败',
  skipped: '跳过',
}

const activeActionResult = computed(() => {
  const result = resultsByAction.value[activeStep.value]
  return result ? [result] : []
})

const canOperate = computed(() => Boolean(selectedFile.value || selectedDvpName.value))
const dryRunResult = computed(() => resultsByAction.value.dry_run)
const dryRunChecked = computed(() => Boolean(dryRunResult.value?.success && dryRunResult.value?.pushSummary))
const dryRunFailureCount = computed(() => Number(dryRunResult.value?.pushSummary?.failed || 0))
const canCreate = computed(() => dryRunChecked.value && dryRunFailureCount.value === 0)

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

function actionLoading(action) {
  return {
    parse: parsing.value,
    build: building.value,
    dry_run: pushingDry.value,
    push: pushing.value,
  }[action] || false
}

function actionButtonLabel(action) {
  if (action === 'parse') {
    if (!parsing.value) return '开始预览解析'
    return parsePhase.value === 'ai_enrich'
      ? '规则解析完成，正在由 AI 补充复杂规则…'
      : '正在解析（本地规则模板识别中）…'
  }
  if (action === 'build') return building.value ? '正在构建…' : '开始本地构建'
  if (action === 'dry_run') return pushingDry.value ? '试运行中…' : '开始 RDMP 试运行'
  return pushing.value ? '推送中…' : '推送到 RDMP 创建'
}

function progressLabel(progress) {
  return (percentage) => `${progress.completed} / ${progress.total}（${percentage}%）`
}

function runAction(action) {
  if (action === 'parse') return handleParse()
  if (action === 'build') return handleBuild()
  return handlePush(action === 'dry_run')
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

function clearActionResult(action) {
  resultsByAction.value = {
    ...resultsByAction.value,
    [action]: null,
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
    unmatchedForms: (fm.unmatched_forms || []).map((item) => ({
      dvpFormName: item.dvp_form_name,
      ruleCount: item.rule_count || 0,
    })),
    unmatchedRuleCount: fm.unmatched_rule_count || 0,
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
    requiredMetrics: data.required_metrics || null,
  }
}

function typeLabel(type) {
  return TYPE_LABELS[type] || type
}

function matchLevelLabel(level) {
  const map = {
    exact: '精确匹配',
    normalized_exact: '格式归一匹配',
    bracket_split: '括号拆分',
    lab_structural: 'LAB 结构发现',
    substring: '子串包含',
  }
  return map[level] || level
}

function matchLevelTagType(level) {
  if (level === 'exact' || level === 'normalized_exact' || level === 'bracket_split') return 'success'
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

function failureSummaryEntries(results) {
  const groups = new Map()
  for (const result of results || []) {
    if (result.status !== 'failed') continue
    const message = (result.message || '未知失败').trim()
    groups.set(message, (groups.get(message) || 0) + 1)
  }
  return [...groups.entries()]
    .sort((a, b) => b[1] - a[1])
    .map(([message, count]) => ({ message, count }))
}

function manualSummaryEntries(rules) {
  const groups = new Map()
  for (const rule of rules || []) {
    const message = (rule.manual_reason || '需人工完善').trim()
    groups.set(message, (groups.get(message) || 0) + 1)
  }
  return [...groups.entries()]
    .sort((a, b) => b[1] - a[1])
    .map(([message, count]) => ({ message, count }))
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

function clearActionResults() {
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
  clearActionResults()
  activeStep.value = 'parse'
}

function handleFileChange(uploadFile) {
  selectedFile.value = uploadFile.raw
  fileList.value = [uploadFile]
  selectedDvpName.value = ''
  clearActionResults()
  activeStep.value = 'parse'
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
  clearActionResult('parse')
  parsing.value = true
  parseProgress.value = { completed: 0, total: 0 }
  parsePhase.value = ''
  parsePaused.value = false
  parseTerminating.value = false
  const controller = new AbortController()
  parseAbortController.value = controller
  try {
    await parseDvpFileStream(payload, (event) => {
      if (event.type === 'total') {
        parseProgress.value.total = event.total
        parsePhase.value = event.phase || ''
      } else if (event.type === 'progress') {
        parseProgress.value.completed = event.completed
        parseProgress.value.total = event.total
        parsePhase.value = event.phase || parsePhase.value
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
    }, { controller, waitForResume: waitForParseResume })
  } catch (e) {
    if (parseTerminating.value) {
      ElMessage.info('已终止本次解析')
    } else {
      recordFailure('parse', e, '解析失败')
    }
  } finally {
    if (parseAbortController.value === controller) parseAbortController.value = null
    parsePaused.value = false
    parseTerminating.value = false
    parsing.value = false
  }
}

function waitForParseResume() {
  if (!parsePaused.value) return Promise.resolve()
  return new Promise((resolve) => {
    resolveParseResume = resolve
  })
}

function toggleParsePause() {
  if (!parsing.value || parseTerminating.value) return
  parsePaused.value = !parsePaused.value
  if (!parsePaused.value && resolveParseResume) {
    resolveParseResume()
    resolveParseResume = null
  }
  ElMessage.info(parsePaused.value ? '已暂停解析' : '已继续解析')
}

function terminateParse() {
  if (!parsing.value || parseTerminating.value) return
  parseTerminating.value = true
  parsePaused.value = false
  if (resolveParseResume) {
    resolveParseResume()
    resolveParseResume = null
  }
  parseAbortController.value?.abort()
}

async function handleBuild() {
  const payload = dvpSourcePayload()
  if (!payload) return
  clearActionResult('build')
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
          excludedManualCount: d.excluded_manual_count || 0,
          requiredMetrics: d.required_metrics || null,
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

  if (!dryRun && !canCreate.value) {
    ElMessage.warning(
      dryRunChecked.value
        ? `试运行仍有 ${dryRunFailureCount.value} 条失败规则，请先处理后再创建`
        : '请先完成 RDMP 试运行',
    )
    return
  }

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
  clearActionResult(action)
  pushProgress.value = { completed: 0, total: 0 }
  pushPhase.value = ''
  pushStatus.value = dryRun ? '正在准备 RDMP 试运行…' : '正在准备推送到 RDMP…'
  pushCurrentRule.value = null
  pushLastItem.value = null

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
      } else if (event.type === 'status') {
        pushPhase.value = event.phase || 'push'
        pushStatus.value = event.message || '正在等待 RDMP 响应…'
        if (event.item) pushCurrentRule.value = event.item
      } else if (event.type === 'progress') {
        pushProgress.value.completed = event.completed
        pushProgress.value.total = event.total
        pushPhase.value = event.phase || 'push'
        if (event.item) {
          pushLastItem.value = event.item
          pushCurrentRule.value = event.item
          pushStatus.value = event.item.status === 'failed'
            ? `第 ${event.completed} 条试运行失败，继续处理下一条。`
            : `第 ${event.completed}/${event.total} 条已完成。`
        }
      } else if (event.type === 'done') {
        const d = event.data
        const s = d.summary
        const okCount = s.success + (s.dry_run_ok || 0)
        recordResult(action, {
          success: true,
          message: dryRun
            ? `试运行完成：${okCount}/${s.total} 条语法校验通过，未创建规则${d.excluded_manual_count ? `；${d.excluded_manual_count} 条待完善规则未进入试运行` : ''}`
            : `推送完成：${okCount}/${s.total} 条已创建到 RDMP${d.excluded_manual_count ? `；${d.excluded_manual_count} 条待完善规则未进入创建` : ''}`,
          filename: activeDvpLabel.value,
          pushSummary: s,
          pushResults: d.results,
          dryRun,
          pushRecordId: d.push_record_id,
          formMapping: normalizeFormMapping(d.form_mapping),
          excludedManualCount: d.excluded_manual_count || 0,
          requiredMetrics: d.required_metrics || s.required_metrics || null,
        })
        ElMessage.success(dryRun ? '试运行完成' : '推送完成')
        loadPushHistory()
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
    const res = await fetchBuildHistory(projectId.value)
    if (res.code === 0) {
      history.value = res.data
    }
  } catch (e) {
    ElMessage.error(e.message || '加载历史记录失败')
  } finally {
    historyLoading.value = false
  }
}

async function loadPushHistory() {
  pushHistoryLoading.value = true
  try {
    const res = await fetchPushHistory(projectId.value)
    if (res.code === 0) pushHistory.value = res.data || []
  } catch (e) {
    ElMessage.error(e.message || '加载推送记录失败')
  } finally {
    pushHistoryLoading.value = false
  }
}

async function loadPushRecord(id) {
  try {
    const res = await fetchPushHistoryDetail(id)
    if (res.code !== 0) return
    const record = res.data
    const action = record.dry_run ? 'dry_run' : 'push'
    recordResult(action, {
      success: true,
      message: record.dry_run ? '已加载 RDMP 试运行记录' : '已加载 RDMP 正式创建记录',
      filename: record.filename,
      pushSummary: record.summary,
      pushResults: record.results,
      dryRun: record.dry_run,
      pushRecordId: record.id,
      excludedManualCount: record.summary?.excluded_manual || 0,
      requiredMetrics: record.summary?.required_metrics || null,
    })
    activeStep.value = action
    ElMessage.success('已加载推送记录')
  } catch (e) {
    ElMessage.error(e.message || '加载推送记录失败')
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
        requiredMetrics: res.data.required_metrics || null,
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
  loadPushHistory()
})

watch(projectId, () => {
  resetBuildState()
  loadDvpFiles()
  loadPushHistory()
})
</script>

<style scoped>
.workflow-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 12px;
}
.workflow-heading .hint {
  margin: 6px 0 0;
}
.workflow-source-status { margin-bottom: 12px; }
.workflow-tabs :deep(.el-tabs__header) {
  margin-bottom: 0;
}
.workflow-tabs :deep(.el-tabs__item) {
  font-weight: 600;
}
.workflow-tab-content {
  padding: 20px 4px 4px;
}
.workflow-description {
  margin: 10px 0 16px;
  max-width: 760px;
  color: var(--muted-fg);
  font-size: 13px;
  line-height: 1.7;
}
.workflow-progress {
  margin-top: 16px;
}
.parse-operation-controls {
  display: flex;
  gap: 8px;
  margin-top: 10px;
}
.push-current-rule {
  margin-top: 8px;
  color: var(--muted-fg);
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.push-last-result { margin-top: 8px; }
.workflow-progress-hint {
  margin: 8px 0 0;
  color: var(--warning);
}
.failure-count {
  color: var(--destructive);
  font-weight: 600;
}
.failure-label {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.manual-label {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
}
.manual-info-icon {
  cursor: help;
  color: var(--warning);
  font-size: 14px;
}
.manual-summary-count { display: inline-block; min-width: 36px; color: var(--warning); font-weight: 600; }
.failure-info-icon {
  cursor: help;
  color: var(--destructive);
  font-size: 14px;
}
.failure-summary-popover {
  color: var(--fg);
  font-size: 12px;
  line-height: 1.55;
}
.failure-summary-popover p { margin: 4px 0 8px; color: var(--muted-fg); }
.failure-summary-popover ol { max-height: 260px; margin: 0; padding-left: 20px; overflow: auto; }
.failure-summary-popover li { margin: 0 0 8px; }
.failure-summary-count { display: inline-block; min-width: 36px; color: var(--destructive); font-weight: 600; }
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
@media (max-width: 640px) {
  .workflow-heading {
    align-items: stretch;
    flex-direction: column;
  }
  .workflow-tabs :deep(.el-tabs__item) {
    padding: 0 8px;
    font-size: 12px;
  }
}
</style>
