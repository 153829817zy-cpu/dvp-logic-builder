<template>
  <el-table :data="rules" border stripe style="width: 100%">
    <el-table-column type="expand">
      <template #default="{ row }">
        <div style="padding: 12px 24px">
          <el-descriptions :column="2" border size="small">
            <el-descriptions-item label="适用访视">{{ row.visit || '-' }}</el-descriptions-item>
            <el-descriptions-item label="表单">{{ row.form_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="目标字段">{{ row.target_field_label }}</el-descriptions-item>
            <el-descriptions-item v-if="row.condition_field_label" label="条件字段">
              {{ row.condition_field_label }} = {{ row.condition_value }}
            </el-descriptions-item>
            <el-descriptions-item label="核查内容" :span="2">{{ row.rule_desc }}</el-descriptions-item>
            <el-descriptions-item label="可读规则" :span="2">
              <span class="logic-expression">{{ row.readable_rule }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="EDC 表达式" :span="2">
              <span class="logic-expression">{{ row.logic_expression }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="结果表达式">{{ row.result_expression }}</el-descriptions-item>
            <el-descriptions-item label="条件表达式">{{ row.condition_expression || '-' }}</el-descriptions-item>
            <el-descriptions-item label="质疑描述" :span="2">{{ row.query_desc }}</el-descriptions-item>
            <el-descriptions-item v-if="row.needs_manual" label="人工说明" :span="2">
              <el-text type="warning">{{ row.manual_reason }}</el-text>
            </el-descriptions-item>
          </el-descriptions>
        </div>
      </template>
    </el-table-column>
    <el-table-column prop="rule_oid" label="规则 OID" width="120" />
    <el-table-column prop="rule_name" label="规则名称" min-width="200" show-overflow-tooltip />
    <el-table-column prop="source_kind_label" label="来源 Tab" width="100" align="center" />
    <el-table-column label="核查类型" width="130" align="center">
      <template #default="{ row }">
        <el-tag :class="typeTagClass(row.check_type)" size="small">{{ row.check_type_label }}</el-tag>
      </template>
    </el-table-column>
    <el-table-column prop="form_name" label="表单" width="120" show-overflow-tooltip />
    <el-table-column prop="target_field_label" label="目标字段" width="140" show-overflow-tooltip />
    <el-table-column label="状态" width="100" align="center">
      <template #default="{ row }">
        <el-tag v-if="row.needs_manual" type="warning" size="small">需完善</el-tag>
        <el-tag v-else type="success" size="small">可自动</el-tag>
      </template>
    </el-table-column>
    <el-table-column prop="logic_expression" label="逻辑表达式" min-width="280" show-overflow-tooltip />
    <el-table-column label="操作" width="112" fixed="right" align="center">
      <template #default="{ row }">
        <el-button link type="primary" @click="openBuildJson(row)">构建 JSON</el-button>
      </template>
    </el-table-column>
  </el-table>

  <el-drawer v-model="buildJsonVisible" title="规则构建 JSON" direction="rtl" size="50%" append-to-body>
    <div v-if="selectedRule" class="rule-json-meta">
      <strong>{{ selectedRule.rule_oid || '-' }}</strong>
      <span>{{ selectedRule.rule_name || '未命名规则' }}</span>
    </div>
    <pre v-if="selectedRule" class="rule-json-content">{{ selectedRuleJson }}</pre>
  </el-drawer>
</template>

<script setup>
import { computed, ref } from 'vue'

defineProps({
  rules: { type: Array, default: () => [] },
})

const buildJsonVisible = ref(false)
const selectedRule = ref(null)
const selectedRuleJson = computed(() => selectedRule.value ? JSON.stringify(selectedRule.value, null, 2) : '')

function openBuildJson(rule) {
  selectedRule.value = rule
  buildJsonVisible.value = true
}

function typeTagClass(type) {
  const map = {
    REQUIRED: 'type-tag-required',
    CONDITIONAL_REQUIRED: 'type-tag-conditional',
    COMPARISON: 'type-tag-comparison',
    LAB: 'type-tag-lab',
    CUSTOM: 'type-tag-custom',
  }
  return map[type] || ''
}
</script>

<style scoped>
.rule-json-meta {
  display: grid;
  gap: 4px;
  margin-bottom: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border);
}
.rule-json-meta strong { font-size: 14px; color: var(--fg); }
.rule-json-meta span { color: var(--muted-fg); font-size: 13px; }
.rule-json-content {
  max-height: calc(100vh - 170px);
  margin: 0;
  padding: 14px;
  overflow: auto;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--bg);
  color: var(--fg);
  font-family: 'SF Mono', Monaco, Consolas, monospace;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}
@media (max-width: 768px) {
  :deep(.el-drawer) { width: 100% !important; }
}
</style>
