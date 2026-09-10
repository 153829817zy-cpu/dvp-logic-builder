<template>
  <section class="required-metrics" aria-labelledby="required-metrics-title">
    <div class="required-metrics__heading">
      <div>
        <h4 id="required-metrics-title">非空规则构建成功率</h4>
        <p>仅统计普通非空与条件非空规则，其他规则类型不进入分母。</p>
      </div>
      <el-popover placement="top" :width="390" trigger="hover">
        <template #reference>
          <el-icon class="required-metrics__info" aria-label="查看统计口径"><InfoFilled /></el-icon>
        </template>
        <strong>统计口径</strong>
        <p class="required-metrics__definition">
          本地构建成功率 = 成功生成 ÷ DVP 全部非空规则；RDMP 试运行成功率 = 校验通过 ÷ 实际送检；
          RDMP 全量覆盖率 = 校验通过 ÷ DVP 全部非空规则。
        </p>
      </el-popover>
    </div>

    <div class="required-metrics__cards">
      <div class="metric-card">
        <span>非空规则总数</span>
        <strong>{{ metrics.total }}</strong>
        <small>普通非空 + 条件非空</small>
      </div>
      <div class="metric-card metric-card--primary">
        <span>本地构建成功率</span>
        <strong>{{ percent(metrics.local?.success_rate) }}</strong>
        <small>{{ metrics.local?.success || 0 }} / {{ metrics.total }} 条</small>
      </div>
      <template v-if="metrics.rdmp">
        <div class="metric-card metric-card--success">
          <span>RDMP 试运行成功率</span>
          <strong>{{ percent(metrics.rdmp.success_rate) }}</strong>
          <small>{{ metrics.rdmp.passed }} / {{ metrics.rdmp.tested }} 条实际送检</small>
        </div>
        <div class="metric-card metric-card--warning">
          <span>RDMP 全量覆盖率</span>
          <strong>{{ percent(metrics.rdmp.coverage_rate) }}</strong>
          <small>{{ metrics.rdmp.passed }} / {{ metrics.total }} 条全部非空</small>
        </div>
      </template>
    </div>

    <el-table :data="metrics.by_type || []" border size="small" class="required-metrics__table">
      <el-table-column prop="label" label="非空类型" min-width="130" />
      <el-table-column prop="total" label="总数" width="80" align="right" />
      <el-table-column label="本地构建" min-width="180">
        <template #default="{ row }">
          <div class="rate-cell">
            <span>{{ row.local_success }} / {{ row.total }}</span>
            <el-progress :percentage="row.local_success_rate" :show-text="false" :stroke-width="7" />
            <strong>{{ percent(row.local_success_rate) }}</strong>
          </div>
        </template>
      </el-table-column>
      <el-table-column v-if="metrics.rdmp" label="RDMP 试运行" min-width="195">
        <template #default="{ row }">
          <div class="rate-cell">
            <span>{{ row.rdmp_passed }} / {{ row.rdmp_tested }}</span>
            <el-progress :percentage="row.rdmp_success_rate" :show-text="false" :stroke-width="7" status="success" />
            <strong>{{ percent(row.rdmp_success_rate) }}</strong>
          </div>
        </template>
      </el-table-column>
      <el-table-column v-if="metrics.rdmp" label="全量覆盖" width="105" align="right">
        <template #default="{ row }">{{ percent(row.rdmp_coverage_rate) }}</template>
      </el-table-column>
      <el-table-column label="待完善" width="85" align="right">
        <template #default="{ row }">
          <span :class="{ 'required-metrics__pending': row.local_pending_manual > 0 }">{{ row.local_pending_manual }}</span>
        </template>
      </el-table-column>
    </el-table>
  </section>
</template>

<script setup>
import { InfoFilled } from '@element-plus/icons-vue'

defineProps({ metrics: { type: Object, required: true } })

function percent(value) {
  const number = Number(value || 0)
  return `${number.toFixed(number % 1 === 0 ? 0 : 2)}%`
}
</script>

<style scoped>
.required-metrics { margin-top: 16px; padding: 16px; border: 1px solid var(--border); border-radius: 8px; background: var(--bg-subtle, #f8fafc); }
.required-metrics__heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.required-metrics__heading h4 { margin: 0; color: var(--fg); }
.required-metrics__heading p { margin: 5px 0 0; color: var(--muted-fg); font-size: 12px; }
.required-metrics__info { flex: none; margin-top: 2px; color: var(--primary); cursor: help; }
.required-metrics__definition { margin: 8px 0 0; line-height: 1.7; color: var(--muted-fg); }
.required-metrics__cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px; margin-top: 14px; }
.metric-card { padding: 13px 14px; border: 1px solid var(--border); border-left: 3px solid var(--muted-fg); border-radius: 6px; background: var(--bg, #fff); }
.metric-card span, .metric-card small { display: block; color: var(--muted-fg); font-size: 12px; }
.metric-card strong { display: block; margin: 5px 0 3px; color: var(--fg); font-size: 24px; line-height: 1.1; }
.metric-card--primary { border-left-color: var(--primary); }
.metric-card--primary strong { color: var(--primary); }
.metric-card--success { border-left-color: var(--success); }
.metric-card--success strong { color: var(--success); }
.metric-card--warning { border-left-color: var(--warning); }
.metric-card--warning strong { color: var(--warning); }
.required-metrics__table { margin-top: 14px; }
.rate-cell { display: grid; grid-template-columns: 54px minmax(54px, 1fr) 56px; align-items: center; gap: 8px; font-size: 12px; }
.rate-cell strong { text-align: right; font-variant-numeric: tabular-nums; }
.required-metrics__pending { color: var(--warning); font-weight: 600; }
@media (max-width: 720px) { .required-metrics { padding: 12px; } .required-metrics__table { overflow-x: auto; } }
</style>
