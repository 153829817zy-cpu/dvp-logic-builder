<template>
  <section class="section-card profile-chart-card">
    <header class="chart-heading">
      <div>
        <h3 class="section-title">{{ title }}</h3>
        <p v-if="subtitle" class="chart-subtitle">{{ subtitle }}</p>
      </div>
      <div class="chart-heading-extra">
        <slot name="extra">
          <span v-if="total" class="chart-total">{{ total }}</span>
        </slot>
      </div>
    </header>
    <v-chart
      v-if="option && hasData"
      class="profile-chart"
      :style="{ height: `${height}px` }"
      :option="option"
      :autoresize="true"
      @click="$emit('chart-click', $event)"
    />
    <div v-else class="chart-empty" :style="{ height: `${height}px` }">暂无可展示数据</div>
    <slot />
  </section>
</template>

<script setup>
import { use } from 'echarts/core'
import { BarChart, PieChart, TreemapChart } from 'echarts/charts'
import { GridComponent, GraphicComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import VChart from 'vue-echarts'

// 只注册规则画像实际使用的图表与组件，避免把完整 ECharts 打入图片画像页。
use([BarChart, PieChart, TreemapChart, GridComponent, GraphicComponent, LegendComponent, TooltipComponent, CanvasRenderer])

defineProps({
  title: { type: String, required: true },
  subtitle: { type: String, default: '' },
  total: { type: String, default: '' },
  option: { type: Object, default: null },
  height: { type: Number, default: 300 },
  hasData: { type: Boolean, default: true },
})

defineEmits(['chart-click'])
</script>

<style scoped>
.profile-chart-card { min-width: 0; margin-bottom: 0; }
.chart-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.chart-subtitle { margin: 3px 0 0; color: var(--muted-fg); font-size: 12px; }
.chart-heading-extra { flex: none; }
.chart-total { color: var(--muted-fg); font-size: 12px; white-space: nowrap; }
.profile-chart { width: 100%; margin-top: 8px; }
.chart-empty { display: grid; place-items: center; margin-top: 8px; color: var(--muted-fg); font-size: 13px; }
</style>
