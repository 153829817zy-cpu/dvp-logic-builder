<template>
  <div v-loading="loading">
    <div v-if="knowledge" class="section-card">
      <h3 class="section-title">{{ knowledge.title }}</h3>
      <p style="line-height: 1.8; color: var(--muted-fg)">{{ knowledge.overview }}</p>
    </div>

    <div v-if="knowledge" class="section-card">
      <h3 class="section-title">核查类型识别引擎</h3>
      <el-descriptions :column="1" border size="small">
        <el-descriptions-item label="引擎">{{ knowledge.classification_engine?.name }}</el-descriptions-item>
        <el-descriptions-item label="说明">{{ knowledge.classification_engine?.description }}</el-descriptions-item>
        <el-descriptions-item label="文档">
          <a :href="knowledge.classification_engine?.doc" target="_blank">{{ knowledge.classification_engine?.doc }}</a>
        </el-descriptions-item>
      </el-descriptions>
    </div>

    <div v-if="knowledge" class="section-card">
      <h3 class="section-title">DVP Excel 模板字段说明</h3>
      <el-table :data="knowledge.dvp_columns" border stripe size="small">
        <el-table-column prop="name" label="列名" width="200" />
        <el-table-column prop="desc" label="说明" />
      </el-table>
    </div>

    <div v-if="knowledge" class="section-card">
      <h3 class="section-title">核查类型分类（核心）</h3>
      <div v-for="item in knowledge.check_types" :key="item.type" class="check-type-card">
        <h5>
          <el-tag :class="typeTagClass(item.type)" size="small" style="margin-right: 8px">
            {{ item.label }}
          </el-tag>
          {{ item.type }}
        </h5>
        <p style="margin: 8px 0; color: var(--muted-fg)">{{ item.description }}</p>
        <p><strong>识别模式：</strong><span class="pattern">{{ item.pattern }}</span></p>
        <p><strong>DVP 示例：</strong>{{ item.example_dvp }}</p>
        <p><strong>EDC 语法：</strong><span class="logic-expression">{{ item.edc_syntax }}</span></p>
        <p><strong>可读规则：</strong>{{ item.readable_rule }}</p>
        <p style="color: var(--muted-fg); font-size: 13px"><strong>生成逻辑：</strong>{{ item.generation_logic }}</p>
      </div>
    </div>

    <div v-if="knowledge" class="section-card">
      <h3 class="section-title">EDC 逻辑核查语法要点</h3>
      <div class="knowledge-block">
        <h4>基本模板</h4>
        <div class="logic-expression">{{ knowledge.edc_rule_syntax.logic_check_template }}</div>
      </div>
      <div class="knowledge-block">
        <h4>规则类型</h4>
        <el-tag v-for="t in knowledge.edc_rule_syntax.rule_types" :key="t" style="margin-right: 8px">{{ t }}</el-tag>
      </div>
      <div class="knowledge-block">
        <h4>常用函数</h4>
        <el-table :data="knowledge.edc_rule_syntax.key_functions" border stripe size="small">
          <el-table-column prop="name" label="函数" width="220" />
          <el-table-column prop="desc" label="说明" />
        </el-table>
      </div>
      <div class="knowledge-block">
        <h4>路径辅助符号</h4>
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item
            v-for="(desc, sym) in knowledge.edc_rule_syntax.path_symbols"
            :key="sym"
            :label="sym"
          >
            {{ desc }}
          </el-descriptions-item>
        </el-descriptions>
      </div>
    </div>

    <div v-if="knowledge" class="section-card">
      <h3 class="section-title">操作流程</h3>
      <ol>
        <li v-for="(step, i) in knowledge.workflow" :key="i">{{ step }}</li>
      </ol>
    </div>

    <div v-if="knowledge" class="section-card">
      <h3 class="section-title">注意事项</h3>
      <ul>
        <li v-for="(note, i) in knowledge.notes" :key="i">{{ note }}</li>
      </ul>
    </div>
  </div>
</template>

<script setup>
defineProps({
  knowledge: { type: Object, default: null },
  loading: { type: Boolean, default: false },
})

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
