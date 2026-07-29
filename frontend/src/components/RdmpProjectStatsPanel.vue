<template>
  <div class="stats-panel">
    <div class="section-card">
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px">
        <h3 class="section-title" style="margin: 0">RDMP 项目概览</h3>
        <el-button type="primary" :loading="loading" :disabled="loading" @click="loadStats">刷新统计</el-button>
      </div>

      <el-alert v-if="!hasToken" type="warning" :closable="false" style="margin-bottom: 16px">
        请先在「系统设置」中配置 RDMP Token 后再刷新统计。
      </el-alert>

      <!-- 进度条 -->
      <div v-if="loading || progress.total > 0" style="margin-bottom: 16px">
        <el-progress
          :percentage="progressPercent"
          :status="progressPercent >= 100 ? 'success' : ''"
          :stroke-width="20"
          :text-inside="true"
          :format="(p) => `${progress.completed} / ${progress.total}（${p}%`"
        />
        <p v-if="loading" style="color: #909399; font-size: 13px; margin-top: 8px">
          正在并发获取项目统计数据，请耐心等待…
        </p>
      </div>

      <el-table
        v-loading="loading && statsList.length === 0"
        :data="sortedStatsList"
        border
        stripe
        size="small"
        empty-text="点击「刷新统计」获取项目概览"
      >
        <el-table-column prop="project_name" label="项目名称" min-width="200" show-overflow-tooltip />
        <el-table-column prop="project_id" label="项目ID" width="100" align="center" />
        <el-table-column prop="visit_count" label="访视数" width="90" align="center" />
        <el-table-column prop="form_count" label="表单数" width="90" align="center" />
        <el-table-column prop="form_group_count" label="字段组数" width="100" align="center" />
        <el-table-column prop="rule_count" label="逻辑规则数" width="110" align="center" />
        <el-table-column label="状态" width="140" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.error" type="danger" size="small">{{ row.error }}</el-tag>
            <el-tag v-else type="success" size="small">正常</el-tag>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="statsList.length" class="stat-grid" style="margin-top: 16px">
        <div class="stat-item">
          <div class="num">{{ statsList.length }}</div>
          <div class="label">项目总数</div>
        </div>
        <div class="stat-item">
          <div class="num">{{ totalVisits }}</div>
          <div class="label">访视总数</div>
        </div>
        <div class="stat-item">
          <div class="num">{{ totalForms }}</div>
          <div class="label">表单总数</div>
        </div>
        <div class="stat-item">
          <div class="num">{{ totalFormGroups }}</div>
          <div class="label">字段组总数</div>
        </div>
        <div class="stat-item">
          <div class="num">{{ totalRules }}</div>
          <div class="label">规则总数</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchRdmpProjectStatsStream } from '../api'

const loading = ref(false)
const statsList = ref([])
const hasToken = ref(true)
const progress = ref({ completed: 0, total: 0 })

const progressPercent = computed(() => {
  if (!progress.value.total) return 0
  return Math.round((progress.value.completed / progress.value.total) * 100)
})

const sortedStatsList = computed(() => {
  return [...statsList.value].sort((a, b) => (a.project_name || '').localeCompare(b.project_name || ''))
})

const totalVisits = computed(() => statsList.value.reduce((s, r) => s + (r.visit_count || 0), 0))
const totalForms = computed(() => statsList.value.reduce((s, r) => s + (r.form_count || 0), 0))
const totalFormGroups = computed(() => statsList.value.reduce((s, r) => s + (r.form_group_count || 0), 0))
const totalRules = computed(() => statsList.value.reduce((s, r) => s + (r.rule_count || 0), 0))

async function loadStats() {
  loading.value = true
  statsList.value = []
  progress.value = { completed: 0, total: 0 }
  hasToken.value = true

  try {
    await fetchRdmpProjectStatsStream(null, (event) => {
      if (event.type === 'total') {
        progress.value.total = event.total
      } else if (event.type === 'progress') {
        progress.value.completed = event.completed
        progress.value.total = event.total
        if (event.data) {
          statsList.value.push(event.data)
        }
      } else if (event.type === 'done') {
        progress.value.completed = event.total
        progress.value.total = event.total
      } else if (event.type === 'error') {
        const msg = event.message || '获取失败'
        if (msg.includes('Token') || msg.includes('token')) {
          hasToken.value = false
        }
        ElMessage.error(msg)
      }
    })
    if (progress.value.total > 0 && !hasToken.value === false) {
      ElMessage.success(`已获取 ${statsList.value.length} 个项目统计`)
    }
  } catch (e) {
    const msg = e?.message || '获取项目统计失败'
    if (msg.includes('Token') || msg.includes('token')) {
      hasToken.value = false
    }
    ElMessage.error(msg)
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.stats-panel {
  max-width: 1200px;
  margin: 0 auto;
}

.section-card {
  background: #fff;
  border-radius: 8px;
  padding: 20px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
}

.section-title {
  font-size: 16px;
  font-weight: 600;
  color: #303133;
}

.stat-grid {
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
}

.stat-item {
  flex: 1;
  min-width: 120px;
  text-align: center;
  background: #f5f7fa;
  border-radius: 8px;
  padding: 16px 8px;
}

.stat-item .num {
  font-size: 28px;
  font-weight: 700;
  color: #409eff;
}

.stat-item .label {
  font-size: 13px;
  color: #909399;
  margin-top: 4px;
}
</style>
