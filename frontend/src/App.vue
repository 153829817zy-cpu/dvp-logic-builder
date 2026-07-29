<template>
  <div class="app-root">
    <header class="page-header">
      <h1>EDC 项目 DVP 逻辑规则自动构建</h1>
      <p>上传 DVP Excel 文件，自动识别核查类型并生成 EDC 2.0 逻辑核查规则草案</p>
    </header>

    <main class="page-body">
      <el-tabs v-model="activeTab" type="border-card">
        <el-tab-pane label="项目管理" name="projects">
          <ProjectPanel />
        </el-tab-pane>
        <el-tab-pane label="项目概览" name="stats">
          <RdmpProjectStatsPanel />
        </el-tab-pane>
        <el-tab-pane label="学习总结" name="knowledge">
          <KnowledgePanel :knowledge="knowledge" :loading="knowledgeLoading" />
        </el-tab-pane>
        <el-tab-pane label="系统设置" name="settings">
          <SettingsPanel />
        </el-tab-pane>
        <el-tab-pane label="超级管理" name="admin">
          <AdminPanel />
        </el-tab-pane>
        <el-tab-pane label="问题上报" name="feedback">
          <FeedbackPanel />
        </el-tab-pane>
      </el-tabs>
    </main>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { fetchKnowledge } from './api'
import ProjectPanel from './components/ProjectPanel.vue'
import RdmpProjectStatsPanel from './components/RdmpProjectStatsPanel.vue'
import KnowledgePanel from './components/KnowledgePanel.vue'
import SettingsPanel from './components/SettingsPanel.vue'
import AdminPanel from './components/AdminPanel.vue'
import FeedbackPanel from './components/FeedbackPanel.vue'

const activeTab = ref('projects')
const knowledge = ref(null)
const knowledgeLoading = ref(false)

onMounted(async () => {
  knowledgeLoading.value = true
  try {
    const res = await fetchKnowledge()
    if (res.code === 0) {
      knowledge.value = res.data
    }
  } catch (e) {
    console.error('加载知识库失败', e)
  } finally {
    knowledgeLoading.value = false
  }
})
</script>
