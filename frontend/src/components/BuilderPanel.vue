<template>
  <div class="builder-panel">
    <div ref="dvpUploadCard" class="section-card dvp-upload-card">
      <h3 class="section-title">上传 DVP 文件</h3>
      <el-upload
        class="dvp-uploader"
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
          <p class="hint">在当前项目内依次解析、生成、校验并创建 RDMP 规则。</p>
        </div>
      </div>
      <div class="workflow-source-bar" :class="{ 'workflow-source-bar--ready': activeDvpLabel }">
        <div class="workflow-source-copy">
          <span class="workflow-source-label">DVP 文件</span>
          <strong v-if="activeDvpLabel" class="workflow-source-file" :title="activeDvpLabel">{{ activeDvpLabel }}</strong>
          <strong v-else class="workflow-source-empty">尚未选择</strong>
          <span class="workflow-source-meta">{{ activeDvpSourceStatus }}</span>
        </div>
        <div class="workflow-source-actions">
          <el-button link type="primary" @click="scrollToDvpUpload">{{ activeDvpLabel ? '更换文件' : '上传文件' }}</el-button>
          <el-button link @click="toggleDvpFiles">{{ dvpFilesExpanded ? '收起历史文件' : `历史文件（${dvpFiles.length}）` }}</el-button>
        </div>
      </div>
      <el-tabs v-model="activeStep" class="workflow-tabs" stretch>
        <el-tab-pane v-for="item in ACTION_GUIDES" :key="item.key" :name="item.key">
          <template #label>
            <span class="workflow-tab-label"><b>{{ item.step }}</b><span>{{ item.label }}</span></span>
          </template>
          <div class="workflow-tab-content">
            <h4 class="workflow-step-title">{{ item.label }}</h4>
            <p class="workflow-description">{{ item.desc }}</p>
            <div v-if="['dry_run', 'push'].includes(item.key)" class="workflow-category-scope">
              <label class="workflow-category-label" :for="`check-types-${item.key}`">构建类别</label>
              <el-select
                :id="`check-types-${item.key}`"
                v-model="selectedCheckTypes"
                class="workflow-category-select"
                multiple
                collapse-tags
                collapse-tags-tooltip
                clearable
                placeholder="全部类别"
                :disabled="actionLoading(item.key)"
              >
                <el-option v-for="option in checkTypeOptions" :key="option.value" :label="option.label" :value="option.value" />
              </el-select>
              <span class="workflow-category-meta">{{ selectedCheckTypeScopeLabel }}</span>
            </div>
            <div class="workflow-action-row">
              <el-button
                :type="item.buttonType"
                :loading="actionLoading(item.key)"
                :disabled="isActionBlocked(item.key)"
                @click="runAction(item.key)"
              >
                {{ actionButtonLabel(item.key) }}
              </el-button>
              <span v-if="actionBlockedReason(item.key)" class="workflow-action-hint">{{ actionBlockedReason(item.key) }}</span>
            </div>

            <div v-if="item.key === 'parse' && parsing" class="workflow-progress">
              <el-progress v-if="parseProgress.total > 0" :percentage="parseProgressPercent" />
              <p v-if="parseProgress.total > 0" class="workflow-progress-count">已处理 {{ progressCount(parseProgress) }} 条</p>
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
              <el-progress :percentage="buildProgressPercent" status="success" />
              <p class="workflow-progress-count">已处理 {{ progressCount(buildProgress) }} 条</p>
              <p class="hint workflow-progress-hint">{{ buildPhase === 'save' ? '正在保存构建记录…' : 'AI 正在分批分类（每批 30 条）…' }}</p>
            </div>

            <div v-if="['dry_run', 'push'].includes(item.key) && actionLoading(item.key) && pushProgress.total > 0" class="workflow-progress">
              <el-progress :percentage="pushProgressPercent" status="warning" />
              <p class="workflow-progress-count">已处理 {{ progressCount(pushProgress) }} 条</p>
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

    <div v-if="dvpFilesExpanded" class="section-card dvp-history-card">
      <div class="dvp-history-heading">
        <div>
          <h3 class="section-title" style="margin: 0">历史 DVP 文件</h3>
          <p class="hint">选择已有文件后，将以该文件开始新的构建流程。</p>
        </div>
        <div class="dvp-history-actions">
          <el-button size="small" :loading="dvpFilesLoading" @click="loadDvpFiles">刷新</el-button>
          <el-button size="small" text @click="dvpFilesExpanded = false">收起</el-button>
        </div>
      </div>
      <el-table
        v-if="dvpFiles.length"
        v-loading="dvpFilesLoading"
        :data="dvpFiles"
        border
        stripe
        size="small"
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
      <div v-else-if="!dvpFilesLoading" class="dvp-history-empty">暂无已上传 DVP 文件。上传文件后可在此切换、下载或删除。</div>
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
        v-if="result.success"
        type="success"
        :closable="false"
        show-icon
        :title="result.message"
        style="margin-bottom: 12px"
      />
      <div v-else class="issue-callout issue-callout--error">
        <div class="issue-callout-status">操作未完成</div>
        <div class="issue-callout-title">{{ result.message || '本次操作未能完成' }}</div>
        <p v-if="result.errorDetail" class="issue-callout-description">{{ result.errorDetail }}</p>
        <p class="issue-callout-hint">详细错误已保留，可在下方展开查看；修正后可重新执行当前步骤。</p>
      </div>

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
            <div class="num" style="color: var(--warning)">{{ result.summary.manual_count }}</div>
            <div class="label manual-label">
              需人工完善
              <el-popover
                v-if="result.summary.manual_count > 0"
                placement="top"
                :width="560"
                trigger="hover"
                popper-class="failure-summary-popper"
              >
                <template #reference>
                  <el-icon class="manual-info-icon" aria-label="查看待人工完善原因汇总"><InfoFilled /></el-icon>
                </template>
                <div class="failure-summary-popover">
                  <div class="summary-popover-header">
                    <strong>待人工完善原因汇总</strong>
                    <el-button link type="primary" size="small" @click="copyManualRulesSummary(result)">复制</el-button>
                  </div>
                  <p>共 {{ result.summary.manual_count }} 条，按相同原因归并：</p>
                  <ol>
                    <li v-for="entry in manualSummaryEntries(manualRuleEntries(result.rules))" :key="entry.message">
                      <span class="manual-summary-count">{{ entry.count }} 条</span>
                      <span>{{ entry.message }}</span>
                    </li>
                  </ol>
                </div>
              </el-popover>
            </div>
          </div>
          <div v-for="(count, type) in result.summary.type_stats" :key="type" class="stat-item">
            <div class="num">{{ count }}</div>
            <div class="label">{{ typeLabel(type) }}</div>
          </div>
        </div>
        <p v-if="result.filename" class="result-meta">文件：{{ result.filename }}</p>
        <p v-if="result.recordId" class="result-meta">构建记录 ID：{{ result.recordId }}</p>
        <el-alert
          v-if="result.classificationSource"
          :type="classificationAlertType(result.classificationSource)"
          :closable="false"
          show-icon
          style="margin-top: 12px"
          :title="classificationAlertTitle(result.classificationSource)"
          :description="result.classificationError || '本地模板与 AI 规则库补充分级处理完成'"
        />
        <div v-if="result.summary.manual_count > 0" class="issue-summary issue-summary--warning">
          <div class="issue-summary-header">
            <div>
              <span class="issue-summary-kicker">待人工完善</span>
              <strong>{{ result.summary.manual_count }} 条规则未进入自动构建</strong>
            </div>
            <el-button link type="primary" size="small" @click="copyManualRulesSummary(result)">复制原因</el-button>
          </div>
          <ul class="issue-summary-list">
            <li v-for="entry in manualSummaryEntries(manualRuleEntries(result.rules)).slice(0, 3)" :key="entry.message">
              <span class="issue-summary-count">{{ entry.count }} 条</span>
              <span>{{ entry.message }}</span>
            </li>
          </ul>
          <p v-if="manualSummaryEntries(manualRuleEntries(result.rules)).length > 3" class="issue-summary-more">
            另有 {{ manualSummaryEntries(manualRuleEntries(result.rules)).length - 3 }} 类原因，详见规则列表。
          </p>
        </div>
      </template>

      <RequiredRuleMetrics
        v-if="result.success && result.requiredMetrics?.total > 0"
        :metrics="result.requiredMetrics"
      />

      <el-collapse
        v-if="result.success && result.formMapping && (result.formMapping.matchedForms?.length || result.formMapping.unmatchedForms?.length || result.formMapping.topologyDiagnostics?.length)"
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
        <el-collapse-item
          v-if="result.formMapping.topologyDiagnostics?.length"
          :title="`规则结构诊断（${result.formMapping.topologyDiagnostics.length} 条）`"
          name="topology_diagnostics"
        >
          <el-alert
            type="info"
            :closable="false"
            show-icon
            title="诊断仅解释当前项目的对象结构与绑定证据；存在阻断项的规则不会据此自动生成或推送。"
          />
          <el-table
            :data="result.formMapping.topologyDiagnostics"
            border
            stripe
            size="small"
            style="margin-top: 12px"
          >
            <el-table-column prop="checkId" label="核查 ID" min-width="110" show-overflow-tooltip />
            <el-table-column label="场景" width="120" align="center">
              <template #default="{ row }">{{ topologySceneLabel(row.scene) }}</template>
            </el-table-column>
            <el-table-column label="目标作用域" width="140" align="center">
              <template #default="{ row }">{{ topologyScopeLabel(row.targetScope) }}</template>
            </el-table-column>
            <el-table-column label="表单结构" width="145" align="center">
              <template #default="{ row }">{{ topologyFormScopeLabel(row.formScopeType) }}</template>
            </el-table-column>
            <el-table-column label="访视关系" width="110" align="center">
              <template #default="{ row }">{{ topologyVisitLabel(row.visitRelation) }}</template>
            </el-table-column>
            <el-table-column label="绑定证据" width="120" align="center">
              <template #default="{ row }">
                <el-tag :type="row.automationReady ? 'success' : 'warning'" size="small">
                  {{ topologyEvidenceLabel(row.bindingEvidence) }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="阻断项" min-width="220" show-overflow-tooltip>
              <template #default="{ row }">{{ topologyBlockerLabel(row.blockers) }}</template>
            </el-table-column>
          </el-table>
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
                  <div class="summary-popover-header">
                    <strong>失败原因汇总</strong>
                    <el-button link type="primary" size="small" @click="copyFailureSummary(result)">复制</el-button>
                  </div>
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
                  <div class="summary-popover-header">
                    <strong>待人工完善原因汇总</strong>
                    <el-button link type="primary" size="small" @click="copyManualSummary(result)">复制</el-button>
                  </div>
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
        <div v-if="result.pushSummary.failed > 0" class="issue-summary issue-summary--error">
          <div class="issue-summary-header">
            <div>
              <span class="issue-summary-kicker">试运行异常</span>
              <strong>{{ result.pushSummary.failed }} 条规则未通过</strong>
            </div>
            <el-button link type="primary" size="small" @click="copyFailureSummary(result)">复制原因</el-button>
          </div>
          <ul class="issue-summary-list">
            <li v-for="entry in failureSummaryEntries(result.pushResults).slice(0, 3)" :key="entry.message">
              <span class="issue-summary-count">{{ entry.count }} 条</span>
              <span>{{ entry.message }}</span>
            </li>
          </ul>
          <p v-if="failureSummaryEntries(result.pushResults).length > 3" class="issue-summary-more">
            另有 {{ failureSummaryEntries(result.pushResults).length - 3 }} 类原因，可在下方逐条结果中查看。
          </p>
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
        <el-table-column label="操作" width="140" align="center">
          <template #default="{ row }">
            <el-button link type="primary" @click="loadPushRecord(row.id)">查看</el-button>
            <el-button link type="danger" :loading="deletingPushRecordId === row.id" @click="handleDeletePushRecord(row)">删除</el-button>
          </template>
        </el-table-column>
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
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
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
  deletePushHistory,
} from '../api'
import RuleTable from './RuleTable.vue'
import RequiredRuleMetrics from './RequiredRuleMetrics.vue'
import { formatBeijingTime, formatBeijingTimeNow } from '../utils/time.js'
import { extractApiError, apiErrorDetail, isApiSuccess } from '../utils/apiError.js'
import { copyText } from '../utils/clipboard.js'

const props = defineProps({
  activeProject: { type: Object, required: true },
})

const ACTION_GUIDES = [
  {
    key: 'parse',
    step: 1,
    label: '解析 DVP',
    tagType: 'primary',
    buttonType: 'primary',
    desc: '识别 Excel 条目与核查类型，并回显统计和规则草案；不会写入构建历史或 RDMP。',
  },
  {
    key: 'build',
    step: 2,
    label: '生成规则草案',
    tagType: 'success',
    buttonType: 'success',
    desc: '在本地保存 DVP、生成规则草案并写入构建历史；不会调用 RDMP，不影响线上规则。',
  },
  {
    key: 'dry_run',
    step: 3,
    label: 'RDMP 校验',
    tagType: 'warning',
    buttonType: 'warning',
    desc: '在 RDMP 中解析字段、组装表达式并校验语法；校验通过不会创建规则。',
  },
  {
    key: 'push',
    step: 4,
    label: '推送到 RDMP 创建',
    tagType: 'danger',
    buttonType: 'danger',
    desc: '仅创建已通过 RDMP 校验的规则，并正式写入当前项目映射的版本和快照。',
  },
]

const ACTION_ORDER = ['parse', 'build', 'dry_run', 'push']

const projectId = computed(() => props.activeProject.id)
const resultsStorageKey = computed(() => `dvp_build_results:${String(projectId.value)}`)
let requestGeneration = 0
let isUnmounted = false

function createRequestGuard() {
  const generation = requestGeneration
  const id = String(projectId.value)
  return () => !isUnmounted && generation === requestGeneration && String(projectId.value) === id
}

const activeStep = ref('parse')
const fileList = ref([])
const selectedFile = ref(null)
const selectedDvpName = ref('')
const dvpUploadCard = ref(null)
const dvpFilesExpanded = ref(false)
const parsing = ref(false)
const parseProgress = ref({ completed: 0, total: 0 })
const parsePhase = ref('')
const parsePaused = ref(false)
const parseTerminating = ref(false)
const parseAbortController = ref(null)
let resolveParseResume = null
const building = ref(false)
const buildAbortController = ref(null)
const buildProgress = ref({ completed: 0, total: 0 })
const buildPhase = ref('')
const pushing = ref(false)
const pushingDry = ref(false)
const pushAbortController = ref(null)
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
const deletingPushRecordId = ref('')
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
    sessionStorage.setItem(resultsStorageKey.value, JSON.stringify(slim))
  } catch { /* quota exceeded, ignore */ }
}

function _restoreResults() {
  try {
    const raw = sessionStorage.getItem(resultsStorageKey.value)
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
  VERIFIED_REBIND: '已验证规则重绑定',
  CUSTOM: '自定义',
}
const checkTypeOptions = Object.entries(TYPE_LABELS).map(([value, label]) => ({ value, label }))
const selectedCheckTypes = ref([])
const selectedCheckTypeScopeLabel = computed(() => {
  if (!selectedCheckTypes.value.length) return '未筛选，处理全部可自动构建规则'
  return `已选择 ${selectedCheckTypes.value.length} 类：${selectedCheckTypes.value.map((type) => TYPE_LABELS[type] || type).join('、')}`
})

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
const dryRunCheckTypes = computed(() => dryRunResult.value?.checkTypes || [])
const canCreate = computed(() => (
  dryRunChecked.value
  && dryRunFailureCount.value === 0
  && sameCheckTypeScope(dryRunCheckTypes.value, selectedCheckTypes.value)
))

const activeDvpLabel = computed(() => {
  if (selectedFile.value) return selectedFile.value.name
  if (selectedDvpName.value) return `${selectedDvpName.value}（已上传）`
  return ''
})
const activeDvpSourceStatus = computed(() => {
  if (selectedFile.value) return '本次上传文件'
  if (selectedDvpName.value) return '已上传文件'
  return '选择后即可开始解析'
})

function actionTitle(action) {
  const map = {
    parse: '解析 DVP · 结果',
    build: '生成规则草案 · 结果',
    dry_run: 'RDMP 校验 · 结果',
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
    if (!parsing.value) return '开始解析'
    return parsePhase.value === 'ai_enrich'
      ? '规则解析完成，正在由 AI 补充复杂规则…'
      : '正在解析（本地规则模板识别中）…'
  }
  if (action === 'build') return building.value ? '正在生成…' : '生成规则草案'
  if (action === 'dry_run') return pushingDry.value ? '校验中…' : '开始 RDMP 校验'
  return pushing.value ? '推送中…' : '推送到 RDMP 创建'
}

function isActionBlocked(action) {
  return !canOperate.value || (action === 'push' && !canCreate.value)
}

function sameCheckTypeScope(left, right) {
  const normalize = (types) => [...new Set(types || [])].sort()
  const a = normalize(left)
  const b = normalize(right)
  return a.length === b.length && a.every((type, index) => type === b[index])
}

function actionBlockedReason(action) {
  if (!canOperate.value) return '请先上传或选择一个 DVP 文件。'
  if (action !== 'push') return ''
  if (!dryRunChecked.value) return '请先完成 RDMP 校验，再创建规则。'
  if (dryRunFailureCount.value > 0) return `RDMP 校验仍有 ${dryRunFailureCount.value} 条失败规则，请处理后重新校验。`
  if (!sameCheckTypeScope(dryRunCheckTypes.value, selectedCheckTypes.value)) return '当前构建类别与最近一次 RDMP 校验不一致，请先重新校验。'
  return ''
}

function scrollToDvpUpload() {
  dvpUploadCard.value?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

function toggleDvpFiles() {
  dvpFilesExpanded.value = !dvpFilesExpanded.value
}

function progressCount(progress) {
  return `${progress.completed} / ${progress.total}`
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
    topologyDiagnostics: (fm.topology_diagnostics || []).map((item) => ({
      checkId: item.check_id || '-',
      scene: item.scene || '',
      targetScope: item.target_scope || '',
      formScopeType: item.form?.scope_type || '',
      visitRelation: item.visit_relation || '',
      bindingEvidence: item.binding_evidence || '',
      blockers: item.blockers || [],
      automationReady: Boolean(item.automation_ready),
    })),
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

function classificationAlertType(source) {
  if (source === 'local+llm' || source === 'cursor_sdk') return 'success'
  if (source === 'local') return 'info'
  return 'warning'
}

function classificationAlertTitle(source) {
  if (source === 'local+llm') return '本地模板完成解析，AI 已参考规则库补充复杂规则'
  if (source === 'local') return '本地规则模板完成解析'
  if (source === 'cursor_sdk') return '核查类型由 AI 识别'
  return '核查分类结果需人工确认'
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

function topologySceneLabel(scene) {
  return {
    LOGIC_CHECK: '逻辑核查',
    INTABLE_ACTIVATION: '表内激活',
    DYNAMIC_ACTIVATION: '动态激活',
    DERIVED_CALCULATE: '衍生计算',
  }[scene] || scene || '-'
}

function topologyScopeLabel(scope) {
  return {
    SINGLE: '单对象',
    CURRENT_REPEAT_CANDIDATE: '当前重复记录候选',
    ALL_REPEAT: '全部重复记录',
    UNKNOWN: '重复结构未确认',
  }[scope] || scope || '-'
}

function topologyFormScopeLabel(scope) {
  return {
    NORMAL_SINGLE_VISIT: '固定单次表单',
    NORMAL_MULTI_VISIT: '跨访视复用表单',
    LOG_REPEATABLE: '重复记录（Log）',
    COMMON_UNASSIGNED: '未关联访视表单',
    UNKNOWN: '结构待确认',
  }[scope] || scope || '-'
}

function topologyVisitLabel(relation) {
  return {
    SAME_VISIT: '同访视',
    CROSS_VISIT: '跨访视',
    DYNAMIC_VISIT: '动态访视',
  }[relation] || relation || '-'
}

function topologyEvidenceLabel(evidence) {
  return {
    PUBLISHED_RULE: '线上已发布规则',
    FORM_OID: '表单 OID',
    UNIQUE_FORM_NAME: '唯一表单名称',
    UNRESOLVED: '未绑定',
  }[evidence] || evidence || '-'
}

function topologyBlockerLabel(blockers) {
  if (!blockers?.length) return '无'
  const labels = {
    FORM_OID_MISSING: '缺少表单 OID',
    REPEATABILITY_UNKNOWN: '重复结构未确认',
    DYNAMIC_TRIGGER_SOURCE_MISSING: '缺少动态触发源字段',
    DYNAMIC_TRIGGER_VALUE_MISSING: '缺少动态触发条件值',
  }
  return blockers.map((item) => labels[item] || item).join('；')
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

function buildFailureSummaryText(result) {
  const lines = [`失败原因汇总（共 ${result.pushSummary.failed} 条失败）`, '按相同原因归并：']
  for (const entry of failureSummaryEntries(result.pushResults)) {
    lines.push(`- ${entry.count} 条：${entry.message}`)
  }
  const failed = (result.pushResults || []).filter((r) => r.status === 'failed')
  if (failed.length) {
    lines.push('', '逐条失败明细：')
    failed.forEach((r, i) => {
      const name = [r.rule_oid, r.rule_name].filter(Boolean).join(' ') || '-'
      lines.push(`${i + 1}. ${name} —— ${r.message || '未知失败'}`)
    })
  }
  return lines.join('\n')
}

function buildManualSummaryText(result) {
  const rules = result.pushSummary?.excluded_manual_rules || []
  const lines = [`待人工完善原因汇总（共 ${result.excludedManualCount} 条）`, '按相同原因归并：']
  for (const entry of manualSummaryEntries(rules)) {
    lines.push(`- ${entry.count} 条：${entry.message}`)
  }
  if (rules.length) {
    lines.push('', '逐条明细：')
    rules.forEach((r, i) => {
      const label = [r.check_type_label || r.check_type, r.target_field].filter(Boolean)
      const head = label.length ? label.join('（') + (label.length > 1 ? '）' : '') : '-'
      const seq = r.seq != null ? `#${r.seq} ` : ''
      lines.push(`${i + 1}. ${seq}${head} —— ${r.manual_reason || '需人工完善'}`)
    })
  }
  return lines.join('\n')
}

async function copySummaryText(text) {
  try {
    await copyText(text)
    ElMessage.success('已复制到剪贴板')
  } catch {
    ElMessage.error('复制失败，请手动选择复制')
  }
}

function copyFailureSummary(result) {
  copySummaryText(buildFailureSummaryText(result))
}

function copyManualSummary(result) {
  copySummaryText(buildManualSummaryText(result))
}

function manualRuleEntries(rules) {
  return (rules || []).filter((rule) => rule.needs_manual)
}

function buildManualRulesSummaryText(result) {
  const rules = manualRuleEntries(result.rules)
  const lines = [`待人工完善原因汇总（共 ${result.summary.manual_count} 条）`, '按相同原因归并：']
  for (const entry of manualSummaryEntries(rules)) {
    lines.push(`- ${entry.count} 条：${entry.message}`)
  }
  if (rules.length) {
    lines.push('', '逐条明细：')
    rules.forEach((r, i) => {
      const name = [r.rule_oid, r.rule_name].filter(Boolean).join(' ') || '-'
      lines.push(`${i + 1}. ${name} —— ${r.manual_reason || '需人工完善'}`)
    })
  }
  return lines.join('\n')
}

function copyManualRulesSummary(result) {
  copySummaryText(buildManualRulesSummaryText(result))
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

function cancelActiveOperations() {
  parseTerminating.value = true
  parsePaused.value = false
  resolveParseResume?.()
  resolveParseResume = null
  parseAbortController.value?.abort()
  buildAbortController.value?.abort()
  pushAbortController.value?.abort()
  parseAbortController.value = null
  buildAbortController.value = null
  pushAbortController.value = null
  parsing.value = false
  building.value = false
  pushing.value = false
  pushingDry.value = false
}

function invalidateProjectState({ reset = true } = {}) {
  requestGeneration += 1
  cancelActiveOperations()
  history.value = []
  pushHistory.value = []
  dvpFiles.value = []
  historyLoading.value = false
  pushHistoryLoading.value = false
  dvpFilesLoading.value = false
  if (reset) resetBuildState()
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
  dvpFilesExpanded.value = false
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
  const isCurrent = createRequestGuard()
  dvpFilesLoading.value = true
  try {
    const res = await fetchProjectDvpFiles(projectId.value)
    if (!isCurrent()) return
    if (res.code === 0) {
      dvpFiles.value = res.data || []
      if (!selectedFile.value && !selectedDvpName.value && dvpFiles.value.length === 1) {
        selectedDvpName.value = dvpFiles.value[0].name
      }
    }
  } finally {
    if (isCurrent()) dvpFilesLoading.value = false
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
  const isCurrent = createRequestGuard()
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
      if (!isCurrent()) return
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
    if (!isCurrent()) return
    if (parseTerminating.value) {
      ElMessage.info('已终止本次解析')
    } else {
      recordFailure('parse', e, '解析失败')
    }
  } finally {
    if (!isCurrent()) return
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
  const isCurrent = createRequestGuard()
  clearActionResult('build')
  building.value = true
  buildProgress.value = { completed: 0, total: 0 }
  buildPhase.value = ''
  const controller = new AbortController()
  buildAbortController.value = controller
  try {
    await buildDvpRulesStream(payload, (event) => {
      if (!isCurrent()) return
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
    }, { controller })
  } catch (e) {
    if (!isCurrent()) return
    recordFailure('build', e, '构建失败')
  } finally {
    if (!isCurrent()) return
    if (buildAbortController.value === controller) buildAbortController.value = null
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
  const checkTypes = [...selectedCheckTypes.value]
  const isCurrent = createRequestGuard()

  if (!dryRun && !canCreate.value) {
    ElMessage.warning(
      !dryRunChecked.value
        ? '请先完成 RDMP 校验'
        : dryRunFailureCount.value > 0
          ? `试运行仍有 ${dryRunFailureCount.value} 条失败规则，请先处理后再创建`
          : '当前构建类别与最近一次 RDMP 校验不一致，请先重新校验',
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
    if (!isCurrent()) return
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
  const controller = new AbortController()
  pushAbortController.value = controller

  try {
    await pushDvpToRdmpStream({
      ...payload,
      rdmpConfig: null,
      dryRun,
      localProjectId: projectId.value,
      checkTypes,
    }, (event) => {
      if (!isCurrent()) return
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
          checkTypes: d.selected_check_types || checkTypes,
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
    }, { controller })
  } catch (e) {
    if (!isCurrent()) return
    recordFailure(action, e, dryRun ? '试运行失败' : '推送失败')
  } finally {
    if (!isCurrent()) return
    if (pushAbortController.value === controller) pushAbortController.value = null
    pushingDry.value = false
    pushing.value = false
  }
}

async function loadHistoryList() {
  const isCurrent = createRequestGuard()
  historyLoading.value = true
  try {
    const res = await fetchBuildHistory(projectId.value)
    if (!isCurrent()) return
    if (res.code === 0) {
      history.value = res.data
    }
  } catch (e) {
    if (!isCurrent()) return
    ElMessage.error(e.message || '加载历史记录失败')
  } finally {
    if (isCurrent()) historyLoading.value = false
  }
}

async function loadPushHistory() {
  const isCurrent = createRequestGuard()
  pushHistoryLoading.value = true
  try {
    const res = await fetchPushHistory(projectId.value)
    if (!isCurrent()) return
    if (res.code === 0) pushHistory.value = res.data || []
  } catch (e) {
    if (!isCurrent()) return
    ElMessage.error(e.message || '加载推送记录失败')
  } finally {
    if (isCurrent()) pushHistoryLoading.value = false
  }
}

async function loadPushRecord(id) {
  const isCurrent = createRequestGuard()
  try {
    const res = await fetchPushHistoryDetail(id, projectId.value)
    if (!isCurrent()) return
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
    if (!isCurrent()) return
    ElMessage.error(e.message || '加载推送记录失败')
  }
}

async function handleDeletePushRecord(record) {
  try {
    await ElMessageBox.confirm(
      `删除“${record.filename || '未命名 DVP 文件'}”的${record.dry_run ? '试运行' : '正式创建'}记录？此操作不会删除 RDMP 中已创建的规则。`,
      '删除执行记录',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }

  deletingPushRecordId.value = record.id
  try {
    const res = await deletePushHistory(record.id, projectId.value)
    if (res.code !== 0) throw new Error(res.message || '删除记录失败')
    const action = record.dry_run ? 'dry_run' : 'push'
    if (resultsByAction.value[action]?.pushRecordId === record.id) clearActionResult(action)
    await loadPushHistory()
    ElMessage.success('执行记录已删除')
  } catch (error) {
    ElMessage.error(error.message || '删除记录失败')
  } finally {
    deletingPushRecordId.value = ''
  }
}

async function loadHistory(id) {
  const isCurrent = createRequestGuard()
  try {
    const res = await fetchBuildDetail(id, projectId.value)
    if (!isCurrent()) return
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
    if (!isCurrent()) return
    ElMessage.error('加载历史失败')
  }
}

async function handleDeleteHistory(row) {
  const isCurrent = createRequestGuard()
  try {
    await ElMessageBox.confirm(
      `确定删除构建记录「${row.filename}」？此操作不可恢复。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    return
  }
  if (!isCurrent()) return
  try {
    const res = await deleteBuildHistory(row.id, projectId.value)
    if (!isCurrent()) return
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
    if (!isCurrent()) return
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
  invalidateProjectState()
  _restoreResults()
  loadHistoryList()
  loadDvpFiles()
  loadPushHistory()
})

onUnmounted(() => {
  isUnmounted = true
  invalidateProjectState({ reset: false })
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
.dvp-upload-card {
  padding: 16px 20px;
}
.dvp-upload-card .section-title {
  margin-bottom: 10px;
}
.dvp-uploader :deep(.el-upload),
.dvp-uploader :deep(.el-upload-dragger) {
  width: 100%;
}
.dvp-uploader :deep(.el-upload-dragger) {
  min-height: 112px;
  padding: 14px 16px;
  border-radius: 4px;
}
.dvp-uploader :deep(.el-icon) {
  margin-bottom: 4px !important;
  font-size: 32px !important;
}
.dvp-uploader :deep(.el-upload__text) {
  margin-top: 0;
  font-size: 13px;
}
.dvp-uploader :deep(.el-upload__tip) {
  margin-top: 6px;
  font-size: 12px;
}
.workflow-heading .hint {
  margin: 6px 0 0;
}
.workflow-source-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  min-height: 46px;
  margin-bottom: 14px;
  padding: 9px 12px;
  border: 1px solid var(--border);
  border-left: 3px solid var(--muted-fg);
  border-radius: 4px;
  background: var(--bg);
}
.workflow-source-bar--ready { border-left-color: var(--success); }
.workflow-source-copy,
.workflow-source-actions,
.workflow-action-row,
.dvp-history-heading,
.dvp-history-actions {
  display: flex;
  align-items: center;
}
.workflow-source-copy { min-width: 0; gap: 8px; }
.workflow-source-label {
  flex: 0 0 auto;
  color: var(--muted-fg);
  font-size: 12px;
}
.workflow-source-file,
.workflow-source-empty {
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.workflow-source-file { color: var(--fg); }
.workflow-source-empty { color: var(--warning); }
.workflow-source-meta {
  flex: 0 0 auto;
  color: var(--muted-fg);
  font-size: 12px;
}
.workflow-source-actions { flex: 0 0 auto; gap: 8px; }
.workflow-tabs :deep(.el-tabs__header) {
  margin-bottom: 0;
}
.workflow-tabs :deep(.el-tabs__item) {
  font-weight: 600;
}
.workflow-tab-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.workflow-tab-label b {
  display: inline-grid;
  width: 18px;
  height: 18px;
  place-items: center;
  border: 1px solid currentColor;
  border-radius: 50%;
  font-size: 11px;
  line-height: 1;
}
.workflow-tab-content {
  padding: 16px 4px 4px;
}
.workflow-step-title {
  margin: 0;
  color: var(--fg);
  font-size: 15px;
  font-weight: 600;
  line-height: 1.5;
}
.workflow-description {
  margin: 6px 0 12px;
  max-width: 760px;
  color: var(--muted-fg);
  font-size: 13px;
  line-height: 1.6;
}
.workflow-category-scope {
  display: flex;
  align-items: center;
  gap: 10px;
  max-width: 760px;
  margin: 12px 0;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--bg);
}
.workflow-category-label {
  flex: 0 0 auto;
  color: var(--fg);
  font-size: 13px;
  font-weight: 600;
}
.workflow-category-select { width: min(340px, 46%); }
.workflow-category-meta {
  min-width: 0;
  overflow: hidden;
  color: var(--muted-fg);
  font-size: 12px;
  line-height: 1.5;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.workflow-action-row { gap: 10px; min-height: 32px; }
.workflow-action-hint {
  color: var(--muted-fg);
  font-size: 12px;
  line-height: 1.5;
}
.workflow-progress {
  margin-top: 16px;
  max-width: 760px;
}
.workflow-progress :deep(.el-progress-bar__outer) {
  border-radius: 4px;
  background: var(--muted);
}
.workflow-progress :deep(.el-progress-bar__inner) {
  border-radius: 4px;
}
.workflow-progress-count {
  margin: 7px 0 0;
  color: var(--muted-fg);
  font-size: 12px;
  line-height: 1.5;
}
.dvp-history-card { padding: 18px 20px; }
.dvp-history-heading {
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 12px;
}
.dvp-history-heading .hint { margin: 5px 0 0; }
.dvp-history-actions { flex: 0 0 auto; gap: 8px; }
.dvp-history-empty {
  padding: 18px 12px;
  border: 1px dashed var(--border);
  border-radius: 4px;
  color: var(--muted-fg);
  font-size: 13px;
  text-align: center;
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
.builder-panel :deep(.el-button:not(.is-link):not(.is-text)) {
  border-radius: 6px;
}
.builder-panel :deep(.el-table) {
  overflow: hidden;
  border-radius: 6px;
}
.builder-panel :deep(.el-table--border) {
  border: 1px solid var(--border);
}
.issue-callout,
.issue-summary {
  margin-top: 12px;
  border: 1px solid var(--border);
  border-left-width: 3px;
  border-radius: 4px;
  background: var(--surface);
}
.issue-callout {
  margin-bottom: 12px;
  padding: 14px 16px;
}
.issue-callout--error,
.issue-summary--error { border-left-color: var(--destructive); }
.issue-summary--warning { border-left-color: var(--warning); }
.issue-callout-status,
.issue-summary-kicker {
  display: block;
  margin-bottom: 4px;
  color: var(--muted-fg);
  font-size: 12px;
  font-weight: 500;
}
.issue-callout-title {
  color: var(--fg);
  font-size: 14px;
  font-weight: 600;
  line-height: 1.5;
}
.issue-callout-description,
.issue-callout-hint,
.issue-summary-more {
  margin: 6px 0 0;
  color: var(--muted-fg);
  font-size: 12px;
  line-height: 1.65;
}
.issue-callout-description { color: var(--fg); }
.issue-summary {
  padding: 12px 14px;
}
.issue-summary-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}
.issue-summary-header strong {
  color: var(--fg);
  font-size: 14px;
  font-weight: 600;
}
.issue-summary-list {
  display: grid;
  gap: 6px;
  margin: 10px 0 0;
  padding: 0;
  list-style: none;
}
.issue-summary-list li {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  color: var(--fg);
  font-size: 13px;
  line-height: 1.55;
}
.issue-summary-count {
  display: inline-flex;
  min-width: 40px;
  flex: 0 0 auto;
  justify-content: center;
  padding: 1px 5px;
  border: 1px solid var(--border);
  border-radius: 3px;
  color: var(--muted-fg);
  font-size: 11px;
  line-height: 18px;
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
.summary-popover-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 4px;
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
  .workflow-source-bar,
  .dvp-history-heading {
    align-items: flex-start;
    flex-direction: column;
  }
  .workflow-source-copy { flex-wrap: wrap; }
  .workflow-source-actions { margin-left: -6px; }
  .workflow-action-row { align-items: flex-start; flex-direction: column; }
  .workflow-category-scope { align-items: stretch; flex-direction: column; gap: 6px; }
  .workflow-category-select { width: 100%; }
  .workflow-category-meta { white-space: normal; }
  .workflow-tabs :deep(.el-tabs__item) {
    padding: 0 8px;
    font-size: 12px;
  }
}
</style>
