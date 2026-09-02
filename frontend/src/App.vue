<template>
  <div class="app-root">
    <header class="page-header">
      <h1>
        EDC 项目 DVP 逻辑规则自动构建
        <span class="page-header-subtitle">上传 DVP Excel 文件，自动识别核查类型并生成 EDC 2.0 逻辑核查规则草案</span>
      </h1>
    </header>

    <div class="app-layout">
      <!-- 侧边栏 -->
      <aside class="sidebar" :class="{ collapsed: sidebarCollapsed }">
        <div class="sidebar-hd">
          <span class="sidebar-brand">DVP 工具</span>
        </div>

        <nav class="sidebar-nav">
          <div
            v-for="item in menuItems"
            :key="item.name"
            class="sidebar-item"
            :class="{ active: activeTab === item.name }"
            :data-tip="item.label"
            @click="activeTab = item.name"
          >
            <el-icon class="sidebar-item-icon" :size="18"><component :is="item.icon" /></el-icon>
            <span class="sidebar-item-label">{{ item.label }}</span>
          </div>
        </nav>

        <div class="sidebar-footer">
          <button class="sidebar-item sidebar-collapse-btn" @click="sidebarCollapsed = !sidebarCollapsed" data-tip="收起菜单">
            <svg class="icon-collapse" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 18 9 12 15 6"/></svg>
            <span class="sidebar-item-label">收起菜单</span>
          </button>
        </div>
      </aside>

      <!-- 内容区 -->
      <main class="app-content">
        <ProjectPanel v-show="activeTab === 'projects'" @open-rdmp-rules="openRdmpRuleDetails" />
        <RdmpRuleDetailsPanel v-if="activeTab === 'rdmp-rule-details' && rdmpRuleProject" :project="rdmpRuleProject" @back="activeTab = 'projects'" />
        <RdmpProjectStatsPanel v-show="activeTab === 'stats'" @open-rule-profile="openProjectRuleProfile" />
        <RuleProfilePanel v-show="activeTab === 'rule-profile'" :project-filter="ruleProfileFilter" />
        <KnowledgePanel v-show="activeTab === 'knowledge'" :knowledge="knowledge" :loading="knowledgeLoading" />
        <SettingsPanel v-show="activeTab === 'settings'" />
        <AdminPanel v-show="activeTab === 'admin'" />
        <FeedbackPanel v-show="activeTab === 'feedback'" />
      </main>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref, watch } from 'vue'
import { Folder, DataAnalysis, Reading, Setting, Monitor, ChatDotRound, Histogram } from '@element-plus/icons-vue'
import { fetchKnowledge } from './api'
import ProjectPanel from './components/ProjectPanel.vue'
import RdmpProjectStatsPanel from './components/RdmpProjectStatsPanel.vue'
import RuleProfilePanel from './components/RuleProfilePanel.vue'
import RdmpRuleDetailsPanel from './components/RdmpRuleDetailsPanel.vue'
import KnowledgePanel from './components/KnowledgePanel.vue'
import SettingsPanel from './components/SettingsPanel.vue'
import AdminPanel from './components/AdminPanel.vue'
import FeedbackPanel from './components/FeedbackPanel.vue'

const activeTab = ref(localStorage.getItem('dvp_active_tab') || 'projects')
const sidebarCollapsed = ref(localStorage.getItem('dvp_sidebar_collapsed') === '1')
const knowledge = ref(null)
const knowledgeLoading = ref(false)
const rdmpRuleProject = ref(null)
const ruleProfileFilter = ref({ projectId: null, revision: 0 })

const menuItems = [
  { name: 'projects', label: '规则构建', icon: Folder },
  { name: 'stats', label: '项目概览', icon: DataAnalysis },
  { name: 'rule-profile', label: '规则画像', icon: Histogram },
  { name: 'knowledge', label: '学习总结', icon: Reading },
  { name: 'settings', label: '系统设置', icon: Setting },
  { name: 'admin', label: '超级管理', icon: Monitor },
  { name: 'feedback', label: '问题上报', icon: ChatDotRound },
]

function openRdmpRuleDetails(project) {
  rdmpRuleProject.value = project
  activeTab.value = 'rdmp-rule-details'
}

function openProjectRuleProfile(project) {
  ruleProfileFilter.value = { projectId: Number(project.project_id), revision: Date.now() }
  activeTab.value = 'rule-profile'
}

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

watch(activeTab, (val) => localStorage.setItem('dvp_active_tab', val))
watch(sidebarCollapsed, (val) => localStorage.setItem('dvp_sidebar_collapsed', val ? '1' : '0'))
</script>

<style>
/* ── 整体布局 ── */
.app-root {
  display: flex;
  flex-direction: column;
  height: 100vh;
  overflow: hidden;
}

.page-header {
  flex-shrink: 0;
}

.app-layout {
  flex: 1;
  display: flex;
  overflow: hidden;
  min-height: 0;
}

/* ── 侧边栏（参照 EDC 3.0 定稿 .sidebar）── */
.sidebar {
  width: 220px;
  background: var(--sidebar);
  color: var(--sidebar-fg);
  display: flex;
  flex-direction: column;
  flex-shrink: 0;
  transition: width 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  overflow: hidden;
  border-right: 1px solid var(--sidebar-border);
}

.sidebar.collapsed {
  width: 52px;
}

.sidebar-hd {
  height: 48px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 12px;
  border-bottom: 1px solid var(--sidebar-border);
  flex-shrink: 0;
}

.sidebar-brand {
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  opacity: 1;
  transition: opacity 0.12s;
  flex: 1;
}

.sidebar.collapsed .sidebar-brand {
  opacity: 0;
  width: 0;
  pointer-events: none;
}

/* ── 导航 ── */
.sidebar-nav {
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 8px 6px;
}

.sidebar-nav::-webkit-scrollbar {
  width: 3px;
}

.sidebar-nav::-webkit-scrollbar-thumb {
  background: rgba(255, 255, 255, 0.2);
  border-radius: 2px;
}

.sidebar-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 10px;
  margin-bottom: 2px;
  border-radius: 8px;
  cursor: pointer;
  color: rgba(255, 255, 255, 0.72);
  font-size: 13px;
  font-weight: 500;
  white-space: nowrap;
  transition: all 0.15s;
  background: transparent;
  border: none;
  width: 100%;
  font-family: inherit;
}

.sidebar-item:hover {
  background: var(--sidebar-accent);
  color: #fff;
}

.sidebar-item.active {
  background: var(--sidebar-accent);
  color: #fff;
}

.sidebar-item-icon {
  width: 20px;
  height: 20px;
  min-width: 20px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
}

.sidebar-item-label {
  overflow: hidden;
  text-overflow: ellipsis;
  opacity: 1;
  transition: opacity 0.1s 0.05s;
  white-space: nowrap;
}

.sidebar.collapsed .sidebar-item-label {
  opacity: 0;
  width: 0;
  overflow: hidden;
  pointer-events: none;
  transition: opacity 0.08s;
}

.sidebar.collapsed .sidebar-item {
  justify-content: center;
  gap: 0;
  padding: 10px 0;
  position: relative;
}

.sidebar.collapsed .sidebar-item[data-tip]:hover::after {
  content: attr(data-tip);
  position: absolute;
  left: calc(100% + 8px);
  top: 50%;
  transform: translateY(-50%);
  background: rgba(15, 18, 30, 0.92);
  color: #fff;
  font-size: 12px;
  padding: 5px 10px;
  border-radius: 6px;
  white-space: nowrap;
  pointer-events: none;
  z-index: 200;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.25);
}

.sidebar-footer {
  padding: 8px 6px;
  border-top: 1px solid var(--sidebar-border);
  flex-shrink: 0;
}

.sidebar-collapse-btn {
  width: 100%;
}

.icon-collapse {
  transition: transform 0.2s;
}

.sidebar.collapsed .icon-collapse {
  transform: rotate(180deg);
}

/* ── 内容区 ── */
.app-content {
  flex: 1;
  overflow-y: auto;
  padding: 24px;
  background: var(--bg);
}
</style>
