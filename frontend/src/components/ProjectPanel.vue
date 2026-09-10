<template>
  <div>
    <div class="section-card">
      <SectionToolbar title="项目列表" subtitle="选择已初始化项目后，即可上传 DVP、构建并推送逻辑规则。">
        <template #actions><el-button type="primary" :loading="createPreparing" @click="openCreateDialog">创建项目</el-button></template>
      </SectionToolbar>

      <div class="build-summary-grid">
        <div class="build-summary-item">
          <span class="label">项目总数</span>
          <strong>{{ number(projects.length) }}</strong>
        </div>
        <div class="build-summary-item">
          <span class="label">已就绪</span>
          <strong>{{ number(portfolioMetrics.readyProjects) }}</strong>
        </div>
        <div class="build-summary-item">
          <span class="label">初始化中</span>
          <strong>{{ number(portfolioMetrics.initializingProjects) }}</strong>
        </div>
        <div class="build-summary-item">
          <span class="label">累计构建规则</span>
          <strong>{{ number(portfolioMetrics.totalRules) }}</strong>
        </div>
      </div>

      <el-table
        v-loading="listLoading"
        :data="projects"
        border
        stripe
        empty-text="暂无项目，请先创建"
      >
        <el-table-column prop="name" label="项目名称" min-width="180" show-overflow-tooltip />
        <el-table-column prop="rdmp_project_name" label="RDMP 项目" min-width="140" show-overflow-tooltip />
        <el-table-column label="状态" width="110" align="center">
          <template #default="{ row }">
            <el-tag :type="statusTag(row.init_status)" size="small">{{ statusLabel(row.init_status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="250" fixed="right" align="center">
          <template #default="{ row }">
            <el-tooltip :disabled="row.init_status === 'ready'" content="项目初始化完成后才能构建规则" placement="top">
              <span><el-button type="primary" size="small" :disabled="row.init_status !== 'ready'" @click="openBuilder(row)">构建规则</el-button></span>
            </el-tooltip>
            <el-dropdown trigger="click" @command="(command) => handleProjectAction(command, row)">
              <el-button link type="primary">更多<el-icon class="more-icon"><ArrowDown /></el-icon></el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="detail">项目详情</el-dropdown-item>
                  <el-dropdown-item command="rules" :disabled="row.init_status === 'initializing'">已构建规则</el-dropdown-item>
                  <el-dropdown-item command="reinit" :disabled="row.init_status === 'initializing'">重新初始化</el-dropdown-item>
                  <el-dropdown-item command="delete" divided :disabled="row.init_status === 'initializing'" class="danger-menu-item">删除项目</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 创建项目 -->
    <el-dialog v-model="showCreate" title="创建项目" width="min(720px, 92vw)" destroy-on-close @closed="resetCreate">
      <el-form v-loading="createPreparing" :model="form" label-width="120px">
        <el-form-item label="项目名称" required>
          <el-input v-model="form.name" placeholder="便于识别的名称" />
        </el-form-item>
        <el-divider content-position="left">RDMP 映射</el-divider>
        <el-form-item label="RDMP 地址">
          <el-input v-model="form.rdmp_base_url" />
        </el-form-item>
        <el-form-item label="Token">
          <el-alert
            v-if="tokenFetching"
            type="info"
            :closable="false"
            show-icon
            title="正在自动获取 Token…"
            description="使用系统设置中已保存的 RDMP 账号与验证码模型"
          />
          <el-alert
            v-else-if="accountHasToken"
            type="success"
            :closable="false"
            show-icon
            :title="`已配置 Token：${accountTokenMasked}`"
            description="来自系统设置，可在「系统设置 → RDMP 账号」重新获取"
          />
          <el-alert
            v-else
            type="warning"
            :closable="false"
            show-icon
            title="尚未配置 Token"
            description="可在下方手动填写 Token，或在「系统设置 → RDMP 账号」自动获取"
          />
        </el-form-item>
        <el-form-item label="RDMP 项目" required>
          <el-select
            v-model="form.rdmp_project_id"
            filterable
            placeholder="选择 RDMP 项目"
            style="width: 100%"
            :loading="rdmpProjectsLoading"
            @change="onRdmpProjectChange"
          >
            <el-option
              v-for="p in rdmpProjects"
              :key="p.id"
              :label="p.projectName || p.name || p.id"
              :value="p.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="CRF 版本">
          <el-select
            v-model="form.rdmp_version_id"
            clearable
            placeholder="留空则自动选最新"
            style="width: 100%"
            :loading="versionsLoading"
            @change="onVersionChange"
          >
            <el-option
              v-for="v in versions"
              :key="String(v.id)"
              :label="v.versionCode || v.versionName || v.id"
              :value="String(v.id)"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="工作快照">
          <el-select
            v-model="form.rdmp_snapshot_id"
            clearable
            placeholder="留空则自动选工作区快照"
            style="width: 100%"
            :loading="snapshotsLoading"
          >
            <el-option
              v-for="s in snapshots"
              :key="String(s.snapshotId)"
              :label="s.snapshotName || s.snapshotId"
              :value="String(s.snapshotId)"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showCreate = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="handleCreate">创建并开始初始化</el-button>
      </template>
    </el-dialog>

    <!-- 初始化进度 -->
    <el-dialog
      v-model="showProgress"
      :title="progress.reinit ? '项目重新初始化' : '项目初始化'"
      width="520px"
      :close-on-click-modal="false"
      :show-close="initDone"
    >
      <el-progress :percentage="progress.percent || 0" :status="progressStatus" />
      <p style="margin: 12px 0 8px">{{ progress.message }}</p>
      <el-timeline v-if="progress.steps?.length">
        <el-timeline-item
          v-for="(step, i) in progress.steps"
          :key="i"
          :type="step.status === 'done' ? 'success' : step.status === 'failed' ? 'danger' : 'primary'"
        >
          {{ step.message || step.step }}
        </el-timeline-item>
      </el-timeline>
      <template #footer>
        <el-button v-if="initDone" type="primary" @click="showProgress = false">完成</el-button>
      </template>
    </el-dialog>

    <!-- 项目详情 -->
    <el-dialog
      v-model="showDetail"
      :title="detailProject ? `项目详情 - ${detailProject.name}` : '项目详情'"
      width="920px"
      destroy-on-close
      @opened="loadRdmpData"
    >
      <template v-if="detailProject">
        <el-descriptions :column="2" border size="small" style="margin-bottom: 16px">
          <el-descriptions-item label="RDMP 项目">{{ detailProject.rdmp_project_name }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag :type="statusTag(detailProject.init_status)" size="small">
              {{ statusLabel(detailProject.init_status) }}
            </el-tag>
          </el-descriptions-item>
        </el-descriptions>

        <div v-if="rdmpLoading" v-loading="true" style="min-height: 120px" />

        <el-alert
          v-else-if="!rdmpData?.synced"
          type="info"
          :closable="false"
          show-icon
          :title="rdmpData?.message || 'RDMP 数据尚未同步，请等待初始化完成'"
        />

        <template v-else>
          <div class="rdmp-stat-grid">
            <div v-for="item in rdmpStatItems" :key="item.label" class="rdmp-stat-item">
              <div class="num">{{ item.value }}</div>
              <div class="label">{{ item.label }}</div>
            </div>
          </div>

          <el-tabs v-model="rdmpTab" type="border-card" style="margin-top: 16px">
            <el-tab-pane label="项目信息" name="project">
              <el-descriptions :column="2" border size="small">
                <el-descriptions-item label="项目 ID">{{ rdmpData.project.id }}</el-descriptions-item>
                <el-descriptions-item label="项目名称">{{ rdmpData.project.name }}</el-descriptions-item>
                <el-descriptions-item label="项目编号">{{ rdmpData.project.code || '-' }}</el-descriptions-item>
                <el-descriptions-item label="状态">{{ rdmpData.project.status || '-' }}</el-descriptions-item>
                <el-descriptions-item label="合作组织">{{ rdmpData.project.tenant_name || '-' }}</el-descriptions-item>
                <el-descriptions-item label="当前版本">
                  {{ rdmpData.active_version?.code || rdmpData.active_version?.id || '-' }}
                </el-descriptions-item>
                <el-descriptions-item label="当前快照">
                  {{ rdmpData.active_snapshot?.name || rdmpData.active_snapshot?.id || '-' }}
                </el-descriptions-item>
                <el-descriptions-item label="快照状态">{{ rdmpData.active_snapshot?.status ?? '-' }}</el-descriptions-item>
              </el-descriptions>
            </el-tab-pane>

            <el-tab-pane :label="`版本 (${rdmpData.versions.length})`" name="versions">
              <el-table :data="rdmpData.versions" border stripe size="small" max-height="360" empty-text="暂无版本">
                <el-table-column prop="id" label="版本 ID" width="100" />
                <el-table-column prop="code" label="版本号" min-width="140" />
                <el-table-column prop="env_name" label="环境" min-width="120" />
                <el-table-column prop="status" label="状态" width="100" />
                <el-table-column label="当前" width="70" align="center">
                  <template #default="{ row }">
                    <el-tag v-if="row.id === rdmpData.active_version?.id" size="small" type="success">是</el-tag>
                  </template>
                </el-table-column>
              </el-table>
            </el-tab-pane>

            <el-tab-pane :label="`快照 (${rdmpData.snapshots.length})`" name="snapshots">
              <el-table :data="rdmpData.snapshots" border stripe size="small" max-height="360" empty-text="暂无快照">
                <el-table-column prop="id" label="快照 ID" width="100" />
                <el-table-column prop="name" label="快照名称" min-width="180" />
                <el-table-column prop="status" label="状态" width="100" />
                <el-table-column label="当前" width="70" align="center">
                  <template #default="{ row }">
                    <el-tag v-if="row.id === rdmpData.active_snapshot?.id" size="small" type="success">是</el-tag>
                  </template>
                </el-table-column>
              </el-table>
            </el-tab-pane>

            <el-tab-pane :label="`访视 (${rdmpData.visits.length})`" name="visits" lazy>
              <el-table :data="pagedData('visits')" border stripe size="small" max-height="360" empty-text="暂无访视">
                <el-table-column prop="order" label="序号" width="70" align="center" />
                <el-table-column prop="oid" label="访视 OID" min-width="140" show-overflow-tooltip />
                <el-table-column prop="name" label="访视名称" min-width="180" show-overflow-tooltip />
                <el-table-column prop="type" label="类型" width="100" />
              </el-table>
              <el-pagination
                v-if="rdmpData.visits.length > 50"
                layout="prev, pager, next, total"
                :total="rdmpData.visits.length"
                :page-size="50"
                v-model:current-page="detailPagination.visits.page"
                size="small"
                style="margin-top: 8px; justify-content: flex-end"
              />
            </el-tab-pane>

            <el-tab-pane :label="`CRF 表单 (${rdmpData.forms.length})`" name="forms" lazy>
              <el-table :data="pagedData('forms')" border stripe size="small" max-height="360" empty-text="暂无表单">
                <el-table-column prop="oid" label="表单 OID" min-width="140" show-overflow-tooltip />
                <el-table-column prop="name" label="表单名称" min-width="200" show-overflow-tooltip />
                <el-table-column prop="repeatability" label="重复性" width="100" />
                <el-table-column prop="approval_status" label="审批状态" width="110" />
              </el-table>
              <el-pagination
                v-if="rdmpData.forms.length > 50"
                layout="prev, pager, next, total"
                :total="rdmpData.forms.length"
                :page-size="50"
                v-model:current-page="detailPagination.forms.page"
                size="small"
                style="margin-top: 8px; justify-content: flex-end"
              />
            </el-tab-pane>

            <el-tab-pane :label="`字段组 (${rdmpData.groups.length})`" name="groups" lazy>
              <el-table :data="pagedData('groups')" border stripe size="small" max-height="360" empty-text="暂无字段组">
                <el-table-column prop="oid" label="字段组 OID" min-width="140" show-overflow-tooltip />
                <el-table-column prop="name" label="字段组名称" min-width="200" show-overflow-tooltip />
                <el-table-column prop="form_id" label="所属表单 ID" width="110" />
              </el-table>
              <el-pagination
                v-if="rdmpData.groups.length > 50"
                layout="prev, pager, next, total"
                :total="rdmpData.groups.length"
                :page-size="50"
                v-model:current-page="detailPagination.groups.page"
                size="small"
                style="margin-top: 8px; justify-content: flex-end"
              />
            </el-tab-pane>

            <el-tab-pane :label="`字段 (${rdmpData.fields.length})`" name="fields" lazy>
              <el-table :data="pagedData('fields')" border stripe size="small" max-height="360" empty-text="暂无字段">
                <el-table-column prop="oid" label="字段 OID" min-width="130" show-overflow-tooltip />
                <el-table-column prop="name" label="字段名称" min-width="160" show-overflow-tooltip />
                <el-table-column prop="form_name" label="所属表单" min-width="140" show-overflow-tooltip />
                <el-table-column prop="group_name" label="所属字段组" min-width="130" show-overflow-tooltip />
                <el-table-column prop="data_type" label="数据类型" width="100" />
                <el-table-column prop="required" label="必填" width="70" align="center" />
              </el-table>
              <el-pagination
                v-if="rdmpData.fields.length > 50"
                layout="prev, pager, next, total"
                :total="rdmpData.fields.length"
                :page-size="50"
                v-model:current-page="detailPagination.fields.page"
                size="small"
                style="margin-top: 8px; justify-content: flex-end"
              />
            </el-tab-pane>

            <el-tab-pane :label="`逻辑规则 (${rdmpData.rules.length})`" name="rules" lazy>
              <el-table :data="pagedData('rules')" border stripe size="small" max-height="360" empty-text="暂无规则">
                <el-table-column prop="oid" label="规则 OID" min-width="130" show-overflow-tooltip />
                <el-table-column prop="name" label="规则名称" min-width="180" show-overflow-tooltip />
                <el-table-column prop="scene" label="场景" width="110" />
                <el-table-column prop="status" label="状态" width="90" />
                <el-table-column prop="desc" label="描述" min-width="200" show-overflow-tooltip />
              </el-table>
              <el-pagination
                v-if="rdmpData.rules.length > 50"
                layout="prev, pager, next, total"
                :total="rdmpData.rules.length"
                :page-size="50"
                v-model:current-page="detailPagination.rules.page"
                size="small"
                style="margin-top: 8px; justify-content: flex-end"
              />
            </el-tab-pane>
          </el-tabs>
        </template>
      </template>

      <template #footer>
        <el-button @click="showDetail = false">关闭</el-button>
        <el-button
          type="primary"
          :disabled="detailProject?.init_status === 'initializing'"
          @click="handleReinit(detailProject)"
        >
          重新初始化
        </el-button>
      </template>
    </el-dialog>

    <!-- RDMP 已构建规则（MongoDB 缓存） -->
    <el-dialog
      v-model="showRdmpRules"
      :title="ruleProject ? `RDMP 逻辑规则 · ${ruleProject.name}` : 'RDMP 逻辑规则'"
      width="1120px"
      top="6vh"
      destroy-on-close
    >
      <div class="rule-cache-toolbar">
        <div>
          <div class="rule-cache-meta">
            <template v-if="rdmpRulesData?.state?.refreshed_at">
              最近刷新：{{ formatTime(rdmpRulesData.state.refreshed_at) }}
              · 已保存 {{ rdmpRulesData.state.detail_count }} / {{ rdmpRulesData.state.rule_count }} 条详情至 MongoDB
            </template>
            <template v-else>尚未拉取规则，点击“刷新 RDMP 规则”开始同步。</template>
          </div>
          <el-text v-if="rdmpRulesData?.state?.failed_count" type="warning" size="small">
            {{ rdmpRulesData.state.failed_count }} 条详情拉取失败：{{ rdmpRulesData.state.last_error || '请再次刷新' }}
          </el-text>
        </div>
        <div style="display: flex; gap: 8px">
          <el-input v-model="rdmpRuleKeyword" clearable placeholder="搜索 OID 或规则名称" style="width: 220px" @keyup.enter="loadRdmpRules" />
          <el-button :loading="rdmpRulesLoading" @click="loadRdmpRules">查询</el-button>
          <el-button type="primary" :loading="rdmpRulesRefreshing" @click="refreshRdmpRules">刷新 RDMP 规则</el-button>
        </div>
      </div>

      <el-table v-loading="rdmpRulesLoading" :data="rdmpRulesData?.items || []" border stripe size="small" max-height="510" empty-text="暂无已缓存规则">
        <el-table-column prop="oid" label="规则 OID" width="145" show-overflow-tooltip />
        <el-table-column prop="name" label="规则名称" min-width="250" show-overflow-tooltip />
        <el-table-column label="场景" width="120" show-overflow-tooltip>
          <template #default="{ row }">{{ row.list_data?.scene ?? row.list_data?.ruleScene ?? '-' }}</template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">{{ row.list_data?.status ?? row.list_data?.ruleStatus ?? '-' }}</template>
        </el-table-column>
        <el-table-column label="目标路径" min-width="230" show-overflow-tooltip>
          <template #default="{ row }">{{ row.parsed_content?.target?.path || '-' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="88" fixed="right">
          <template #default="{ row }"><el-button link type="primary" @click="openRdmpRuleDetail(row)">查看详情</el-button></template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-if="rdmpRulesData?.total"
        v-model:current-page="rdmpRulePage"
        :page-size="rdmpRuleSize"
        layout="prev, pager, next, total"
        :total="rdmpRulesData.total"
        size="small"
        style="margin-top: 12px; justify-content: flex-end"
        @current-change="loadRdmpRules"
      />
    </el-dialog>

    <el-drawer v-model="showRdmpRuleDetail" :title="rdmpRuleDetail?.name || 'RDMP 规则详情'" size="760px" destroy-on-close>
      <template v-if="rdmpRuleDetail">
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="规则 ID">{{ rdmpRuleDetail.rule_id }}</el-descriptions-item>
          <el-descriptions-item label="规则 OID">{{ rdmpRuleDetail.oid }}</el-descriptions-item>
          <el-descriptions-item label="规则名称">{{ rdmpRuleDetail.name }}</el-descriptions-item>
          <el-descriptions-item label="质疑文案">{{ rdmpRuleDetail.parsed_content?.query_text || '-' }}</el-descriptions-item>
          <el-descriptions-item label="条件表达式">{{ rdmpRuleDetail.parsed_content?.condition_expression || '-' }}</el-descriptions-item>
          <el-descriptions-item label="结果表达式">{{ rdmpRuleDetail.parsed_content?.result_expression || '-' }}</el-descriptions-item>
          <el-descriptions-item label="目标路径">{{ rdmpRuleDetail.parsed_content?.target?.path || '-' }}</el-descriptions-item>
        </el-descriptions>
        <h4 style="margin: 20px 0 8px">原始 RDMP 规则详情</h4>
        <pre class="rule-detail-json">{{ JSON.stringify(rdmpRuleDetail.detail_data, null, 2) }}</pre>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowDown } from '@element-plus/icons-vue'
import SectionToolbar from './SectionToolbar.vue'
import {
  createProject,
  deleteProject,
  fetchProjects,
  fetchProjectInitStatus,
  fetchProjectRdmpData,
  fetchProjectRdmpRuleDetail,
  fetchProjectRdmpRules,
  fetchRdmpProjects,
  fetchRdmpSnapshots,
  fetchRdmpVersions,
  fetchAccountSettings,
  fetchAccountToken,
  refreshProjectRdmpRules,
  reinitProject,
} from '../api'

const emit = defineEmits(['open-rdmp-rules', 'open-builder', 'open-project-detail'])

const projects = ref([])
const listLoading = ref(false)
const showCreate = ref(false)
const createPreparing = ref(false)
const tokenFetching = ref(false)
const showProgress = ref(false)
const showDetail = ref(false)
const creating = ref(false)
const detailProject = ref(null)
const rdmpData = ref(null)
const rdmpLoading = ref(false)
const rdmpTab = ref('project')
const showRdmpRules = ref(false)
const ruleProject = ref(null)
const rdmpRulesData = ref(null)
const rdmpRulesLoading = ref(false)
const rdmpRulesRefreshing = ref(false)
const rdmpRulePage = ref(1)
const rdmpRuleSize = 50
const rdmpRuleKeyword = ref('')
const showRdmpRuleDetail = ref(false)
const rdmpRuleDetail = ref(null)
// 分页控制（避免大数据量卡死）
const detailPagination = ref({
  fields: { page: 1, size: 50 },
  groups: { page: 1, size: 50 },
  rules: { page: 1, size: 50 },
  visits: { page: 1, size: 50 },
  forms: { page: 1, size: 50 },
})

const rdmpProjects = ref([])
const rdmpProjectsLoading = ref(false)
const versions = ref([])
const versionsLoading = ref(false)
const snapshots = ref([])
const snapshotsLoading = ref(false)
const accountHasToken = ref(false)
const accountTokenMasked = ref('')

const progress = ref({ percent: 0, message: '', steps: [], status: 'running' })
const pollingId = ref(null)
const currentInitProjectId = ref('')

const form = reactive({
  name: '',
  rdmp_base_url: '',
  rdmp_project_id: null,
  rdmp_project_name: '',
  rdmp_version_id: '',
  rdmp_snapshot_id: '',
})

const initDone = computed(() => ['done', 'failed'].includes(progress.value.status))
const number = (value) => new Intl.NumberFormat('zh-CN').format(value || 0)
const portfolioMetrics = computed(() => projects.value.reduce((total, project) => {
  const stats = project.build_stats || {}
  total.totalRules += Number(stats.total_rules || 0)
  if (project.init_status === 'ready') total.readyProjects += 1
  if (project.init_status === 'initializing') total.initializingProjects += 1
  return total
}, { totalRules: 0, readyProjects: 0, initializingProjects: 0 }))
const progressStatus = computed(() => {
  if (progress.value.status === 'failed') return 'exception'
  if (progress.value.status === 'done') return 'success'
  return undefined
})

const rdmpStatItems = computed(() => {
  const s = rdmpData.value?.summary
  if (!s) return []
  return [
    { label: '访视', value: s.visit_count },
    { label: 'CRF 表单', value: s.form_count },
    { label: '字段组', value: s.group_count },
    { label: '字段', value: s.field_count },
    { label: '逻辑规则', value: s.rule_count },
    { label: '版本', value: s.version_count },
  ]
})

function pagedData(key) {
  const all = rdmpData.value?.[key] || []
  const pg = detailPagination.value[key]
  if (!pg) return all
  const start = (pg.page - 1) * pg.size
  return all.slice(start, start + pg.size)
}

function statusLabel(s) {
  const map = { initializing: '初始化中', ready: '就绪', failed: '失败' }
  return map[s] || s
}

function statusTag(s) {
  const map = { initializing: 'warning', ready: 'success', failed: 'danger' }
  return map[s] || 'info'
}

async function loadProjects() {
  listLoading.value = true
  try {
    const res = await fetchProjects()
    if (res.code === 0) {
      projects.value = res.data || []
    }
  } finally {
    listLoading.value = false
  }
}

function resetCreate() {
  Object.assign(form, {
    name: '',
    rdmp_project_id: null,
    rdmp_project_name: '',
    rdmp_version_id: '',
    rdmp_snapshot_id: '',
  })
  rdmpProjects.value = []
  versions.value = []
  snapshots.value = []
}

async function refreshAccountContext() {
  const accRes = await fetchAccountSettings()
  if (accRes.code === 0) {
    form.rdmp_base_url = accRes.data.rdmp_base_url || form.rdmp_base_url
    accountHasToken.value = !!accRes.data.has_token
    accountTokenMasked.value = accRes.data.token_masked || ''
    return accRes.data
  }
  return null
}

async function tryAutoFetchToken(account) {
  if (!account?.username || !account?.has_password) return false
  tokenFetching.value = true
  try {
    const res = await fetchAccountToken({
      rdmp_base_url: form.rdmp_base_url,
      username: account.username,
    })
    if (res.code === 0) {
      accountHasToken.value = true
      await refreshAccountContext()
      return true
    }
    ElMessage.warning(res.message || '自动获取 Token 失败')
  } catch (e) {
    ElMessage.warning(e.message || '自动获取 Token 失败，请在系统设置中手动填写 Token')
  } finally {
    tokenFetching.value = false
  }
  return false
}

async function openCreateDialog() {
  createPreparing.value = true
  resetCreate()
  try {
    const account = await refreshAccountContext()
    if (!accountHasToken.value) {
      await tryAutoFetchToken(account)
    }
    showCreate.value = true
    if (accountHasToken.value) {
      await loadRdmpProjects()
    }
  } finally {
    createPreparing.value = false
  }
}

async function loadRdmpProjects() {
  if (!accountHasToken.value) {
    ElMessage.warning('请先在系统设置中填写或获取 RDMP Token')
    return
  }
  rdmpProjectsLoading.value = true
  try {
    const res = await fetchRdmpProjects(form.rdmp_base_url)
    if (res.code === 0) rdmpProjects.value = res.data || []
  } catch (e) {
    ElMessage.error(e.message || '加载 RDMP 项目失败')
  } finally {
    rdmpProjectsLoading.value = false
  }
}

async function onRdmpProjectChange(id) {
  const p = rdmpProjects.value.find((x) => x.id === id)
  form.rdmp_project_name = p?.projectName || p?.name || ''
  form.rdmp_version_id = ''
  form.rdmp_snapshot_id = ''
  snapshots.value = []
  if (!id) return
  versionsLoading.value = true
  try {
    const res = await fetchRdmpVersions(id, form.rdmp_base_url)
    if (res.code === 0) versions.value = res.data || []
  } finally {
    versionsLoading.value = false
  }
}

async function onVersionChange(versionId) {
  form.rdmp_snapshot_id = null
  snapshots.value = []
  if (!versionId) return
  snapshotsLoading.value = true
  try {
    const res = await fetchRdmpSnapshots(versionId, form.rdmp_base_url)
    if (res.code === 0) snapshots.value = res.data || []
  } finally {
    snapshotsLoading.value = false
  }
}

async function handleCreate() {
  if (!form.name || !form.rdmp_project_id) {
    ElMessage.warning('请填写必填项')
    return
  }
  if (!accountHasToken.value) {
    ElMessage.warning('请先在系统设置中填写或获取 RDMP Token')
    return
  }
  creating.value = true
  try {
    const res = await createProject({ ...form })
    if (res.code === 0) {
      ElMessage.success(res.message || '创建成功')
      showCreate.value = false
      await loadProjects()
      startPolling(res.data.id)
    } else {
      ElMessage.error(res.message || '创建失败')
    }
  } catch (e) {
    ElMessage.error(e.message || '创建失败')
  } finally {
    creating.value = false
  }
}

function startPolling(projectId) {
  currentInitProjectId.value = projectId
  showProgress.value = true
  progress.value = { percent: 0, message: '开始初始化…', steps: [], status: 'running' }
  stopPolling()
  pollingId.value = setInterval(async () => {
    try {
      const res = await fetchProjectInitStatus(projectId)
      if (res.code === 0) {
        progress.value = res.data
        if (['done', 'failed'].includes(res.data.status)) {
          stopPolling()
          loadProjects()
          if (showDetail.value && detailProject.value?.id === projectId && res.data.status === 'done') {
            loadRdmpData()
          }
        }
      }
    } catch (_) { /* ignore */ }
  }, 1500)
}

function stopPolling() {
  if (pollingId.value) {
    clearInterval(pollingId.value)
    pollingId.value = null
  }
}

function openDetail(row) {
  emit('open-project-detail', row)
}

async function loadRdmpData() {
  if (!detailProject.value?.id || detailProject.value.init_status === 'initializing') return
  rdmpLoading.value = true
  try {
    const res = await fetchProjectRdmpData(detailProject.value.id)
    if (res.code === 0) rdmpData.value = res.data
  } catch (e) {
    rdmpData.value = { synced: false, message: e.message || '加载失败' }
  } finally {
    rdmpLoading.value = false
  }
}

function formatTime(value) {
  if (!value) return '-'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

async function openRdmpRules(row) {
  emit('open-rdmp-rules', row)
}

async function loadRdmpRules() {
  if (!ruleProject.value?.id) return
  rdmpRulesLoading.value = true
  try {
    const res = await fetchProjectRdmpRules(ruleProject.value.id, {
      page: rdmpRulePage.value,
      size: rdmpRuleSize,
      keyword: rdmpRuleKeyword.value.trim() || undefined,
    })
    if (res.code === 0) rdmpRulesData.value = res.data
    else ElMessage.error(res.message || '读取规则缓存失败')
  } catch (e) {
    ElMessage.error(e.message || '读取 MongoDB 规则缓存失败')
  } finally {
    rdmpRulesLoading.value = false
  }
}

async function refreshRdmpRules() {
  if (!ruleProject.value?.id) return
  rdmpRulesRefreshing.value = true
  try {
    const res = await refreshProjectRdmpRules(ruleProject.value.id)
    if (res.code !== 0) throw new Error(res.message || '刷新失败')
    ElMessage.success(res.message || 'RDMP 规则已刷新')
    rdmpRulePage.value = 1
    await loadRdmpRules()
  } catch (e) {
    ElMessage.error(e.message || '刷新 RDMP 规则失败')
  } finally {
    rdmpRulesRefreshing.value = false
  }
}

async function openRdmpRuleDetail(row) {
  if (!ruleProject.value?.id) return
  try {
    const res = await fetchProjectRdmpRuleDetail(ruleProject.value.id, row.rule_id)
    if (res.code !== 0) throw new Error(res.message || '读取详情失败')
    rdmpRuleDetail.value = res.data
    showRdmpRuleDetail.value = true
  } catch (e) {
    ElMessage.error(e.message || '读取规则详情失败')
  }
}

function openBuilder(row) {
  emit('open-builder', row)
}

function handleProjectAction(command, row) {
  if (command === 'detail') return openDetail(row)
  if (command === 'rules') return openRdmpRules(row)
  if (command === 'reinit') return handleReinit(row)
  if (command === 'delete') return handleDeleteProject(row)
}

async function handleDeleteProject(row) {
  try {
    await ElMessageBox.confirm(
      `确定删除项目「${row.name}」？将同时删除项目目录、DVP 文件及 RDMP 缓存，此操作不可恢复。`,
      '删除项目',
      { type: 'warning', confirmButtonText: '删除', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    return
  }
  try {
    const res = await deleteProject(row.id)
    if (res.code === 0) {
      ElMessage.success('项目已删除')
      if (detailProject.value?.id === row.id) {
        showDetail.value = false
        detailProject.value = null
      }
      stopPolling()
      await loadProjects()
    } else {
      ElMessage.error(res.message || '删除失败')
    }
  } catch (e) {
    ElMessage.error(e.message || '删除失败')
  }
}

async function handleReinit(row) {
  try {
    await ElMessageBox.confirm(
      '将重新下载学习资料并同步 RDMP 数据，项目 dvp/ 目录下的文件不会删除。是否继续？',
      '重新初始化',
      { type: 'warning' },
    )
  } catch {
    return
  }
  try {
    const res = await reinitProject(row.id)
    if (res.code === 0) {
      ElMessage.success(res.message || '已开始重新初始化')
      showDetail.value = false
      await loadProjects()
      startPolling(row.id)
    } else {
      ElMessage.error(res.message || '操作失败')
    }
  } catch (e) {
    ElMessage.error(e.message || '操作失败')
  }
}

onMounted(async () => {
  await loadProjects()
  try {
    await refreshAccountContext()
  } catch (_) { /* ignore */ }
})

onUnmounted(stopPolling)
</script>

<style scoped>
.rdmp-stat-grid {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 12px;
}
.rdmp-stat-item {
  text-align: center;
  padding: 12px 8px;
  background: var(--bg);
  border-radius: 6px;
}
.rdmp-stat-item .num {
  font-size: 22px;
  font-weight: 600;
  color: var(--primary);
}
.rdmp-stat-item .label {
  font-size: 12px;
  color: var(--muted-fg);
  margin-top: 4px;
}
.build-summary-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}
.build-summary-item {
  display: grid;
  gap: 4px;
  padding: 14px 16px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
}
.build-summary-item .label { color: var(--muted-fg); font-size: 12px; }
.build-summary-item strong { color: var(--primary); font-size: 24px; line-height: 1.2; }

.rule-cache-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 14px; }
.rule-cache-meta { color: var(--muted-fg); font-size: 13px; margin-bottom: 4px; }
.rule-detail-json { max-height: calc(100vh - 360px); overflow: auto; margin: 0; padding: 12px; border-radius: 6px; background: var(--bg); color: var(--fg); font-size: 12px; line-height: 1.55; white-space: pre-wrap; word-break: break-word; }
@media (max-width: 768px) {
  .rdmp-stat-grid {
    grid-template-columns: repeat(3, 1fr);
  }
  .build-summary-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .rule-cache-toolbar { align-items: flex-start; flex-direction: column; }
}
</style>
