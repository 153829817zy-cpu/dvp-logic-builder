<template>
  <div class="project-builder-page">
    <BuilderPanel :key="project.id" :active-project="project" />
  </div>
</template>

<script setup>
import BuilderPanel from './BuilderPanel.vue'

defineProps({ project: { type: Object, required: true } })
</script>

<style scoped>
.project-builder-page :deep(.section-card) {
  border-radius: 4px;
}
.project-builder-page :deep(.section-card:hover) {
  box-shadow: none;
}
.project-builder-page :deep(.workflow-tabs .el-tabs__header) {
  margin: 0;
  border-bottom: 1px solid var(--border);
}
.project-builder-page :deep(.workflow-tabs .el-tabs__nav-wrap::after) {
  display: none;
}
.project-builder-page :deep(.workflow-tabs .el-tabs__item) {
  height: 42px;
  font-size: 13px;
}
.project-builder-page :deep(.workflow-tab-content) {
  padding-top: 16px;
}
</style>
