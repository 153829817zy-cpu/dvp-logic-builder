<template>
  <div class="app-root">
    <header class="page-header">
      <div class="page-header-title">
        <h1>
          EDC 项目 DVP 逻辑规则自动构建
        </h1>
      </div>
      <div v-if="activeTab === 'project-builder' && builderProject" class="header-project-context">
        <span class="header-project-label">项目</span>
        <el-select
          v-model="selectedBuilderProjectId"
          class="header-project-select"
          filterable
          size="small"
          :loading="builderProjectLoading || builderProjectsLoading"
          :disabled="builderProjectLoading"
          aria-label="切换当前构建项目"
          @visible-change="loadBuilderProjectsWhenNeeded"
        >
          <el-option
            v-for="project in builderProjectOptions"
            :key="project.id"
            :label="projectOptionLabel(project)"
            :value="String(project.id)"
          />
        </el-select>
        <el-button size="small" text class="header-project-back" @click="closeProjectBuilder">项目列表</el-button>
      </div>
    </header>

    <div class="app-layout">
      <!-- 侧边栏 -->
      <aside class="sidebar" :class="{ collapsed: sidebarCollapsed }">
        <div class="sidebar-hd">
          <span class="sidebar-brand">DVP 工具</span>
        </div>

        <nav class="sidebar-nav">
          <button
            v-for="item in primaryMenuItems"
            :key="item.name"
            type="button"
            class="sidebar-item"
            :class="{ active: activeTab === item.name }"
            :data-tip="item.label"
            :aria-label="item.label"
            :aria-current="activeTab === item.name ? 'page' : undefined"
            @click="activeTab = item.name"
          >
            <el-icon class="sidebar-item-icon" :size="18"><component :is="item.icon" /></el-icon>
            <span class="sidebar-item-label">{{ item.label }}</span>
          </button>
          <div class="sidebar-group-label"><span>其他</span></div>
          <button
            v-for="item in otherMenuItems"
            :key="item.name"
            type="button"
            class="sidebar-item"
            :class="{ active: activeTab === item.name }"
            :data-tip="item.label"
            :aria-label="item.label"
            :aria-current="activeTab === item.name ? 'page' : undefined"
            @click="activeTab = item.name"
          >
            <el-icon class="sidebar-item-icon" :size="18"><component :is="item.icon" /></el-icon>
            <span class="sidebar-item-label">{{ item.label }}</span>
          </button>
        </nav>

        <div class="sidebar-footer">
          <button class="sidebar-item sidebar-collapse-btn" :aria-label="sidebarCollapsed ? '展开菜单' : '收起菜单'" @click="sidebarCollapsed = !sidebarCollapsed" data-tip="收起菜单">
            <svg class="icon-collapse" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 18 9 12 15 6"/></svg>
            <span class="sidebar-item-label">收起菜单</span>
          </button>
        </div>
      </aside>

      <!-- 内容区 -->
      <main class="app-content">
        <KeepAlive><ProjectPanel v-if="activeTab === 'projects'" @open-rdmp-rules="openRdmpRuleDetails" @open-builder="openProjectBuilder" @open-project-detail="openProjectDetail" /></KeepAlive>
        <div v-if="activeTab === 'project-builder' && builderProjectLoading" class="builder-loading-surface">
          <PanelLoading message="正在加载项目构建信息…" />
        </div>
        <ProjectBuilderPanel v-else-if="activeTab === 'project-builder' && builderProject" :project="builderProject" @back="closeProjectBuilder" />
        <ProjectDetailsPanel v-if="activeTab === 'project-details' && detailProject" :project="detailProject" @back="activeTab = 'projects'" />
        <RdmpRuleDetailsPanel v-if="activeTab === 'rdmp-rule-details' && rdmpRuleProject" :key="rdmpRuleProject.id" :project="rdmpRuleProject" @back="activeTab = 'projects'" />
        <KeepAlive><RdmpProjectStatsPanel v-if="activeTab === 'stats'" @open-rule-profile="openProjectRuleProfile" /></KeepAlive>
        <KeepAlive><RuleProfilePanel v-if="activeTab === 'rule-profile'" :project-filter="ruleProfileFilter" /></KeepAlive>
        <KeepAlive><KnowledgePanel v-if="activeTab === 'knowledge'" :knowledge="knowledge" :loading="knowledgeLoading" /></KeepAlive>
        <KeepAlive><SettingsPanel v-if="activeTab === 'settings'" /></KeepAlive>
        <KeepAlive><AdminPanel v-if="activeTab === 'admin'" /></KeepAlive>
        <KeepAlive><FeedbackPanel v-if="activeTab === 'feedback'" /></KeepAlive>
      </main>
    </div>
  </div>
</template>

<script setup>
import { computed, defineAsyncComponent, onMounted, ref, watch } from 'vue'
import { Folder, DataAnalysis, Reading, Setting, Monitor, ChatDotRound, Histogram } from '@element-plus/icons-vue'
import { fetchKnowledge, fetchProject, fetchProjects } from './api'
import PanelLoading from './components/PanelLoading.vue'

const lazyPanel = (loader) => defineAsyncComponent({ loader, delay: 120, loadingComponent: PanelLoading })
const ProjectPanel = lazyPanel(() => import('./components/ProjectPanel.vue'))
const ProjectBuilderPanel = lazyPanel(() => import('./components/ProjectBuilderPanel.vue'))
const ProjectDetailsPanel = lazyPanel(() => import('./components/ProjectDetailsPanel.vue'))
const RdmpProjectStatsPanel = lazyPanel(() => import('./components/RdmpProjectStatsPanel.vue'))
const RuleProfilePanel = lazyPanel(() => import('./components/RuleProfilePanel.vue'))
const RdmpRuleDetailsPanel = lazyPanel(() => import('./components/RdmpRuleDetailsPanel.vue'))
const KnowledgePanel = lazyPanel(() => import('./components/KnowledgePanel.vue'))
const SettingsPanel = lazyPanel(() => import('./components/SettingsPanel.vue'))
const AdminPanel = lazyPanel(() => import('./components/AdminPanel.vue'))
const FeedbackPanel = lazyPanel(() => import('./components/FeedbackPanel.vue'))

const requestedBuilderProjectId = new URLSearchParams(window.location.search).get('project_id')
const activeTab = ref(requestedBuilderProjectId ? 'project-builder' : (localStorage.getItem('dvp_active_tab') || 'projects'))
const sidebarCollapsed = ref(localStorage.getItem('dvp_sidebar_collapsed') === '1')
const knowledge = ref(null)
const knowledgeLoading = ref(false)
const rdmpRuleProject = ref(null)
const builderProject = ref(null)
const builderProjects = ref([])
const builderProjectsLoading = ref(false)
const builderProjectLoading = ref(Boolean(requestedBuilderProjectId))
let builderProjectLoadToken = 0
const detailProject = ref(null)
const ruleProfileFilter = ref({ projectId: null, revision: 0 })

const menuItems = [
  { name: 'projects', label: '规则构建', icon: Folder },
  { name: 'stats', label: '项目概览', icon: DataAnalysis },
  { name: 'rule-profile', label: '规则画像', icon: Histogram },
  { name: 'settings', label: '系统设置', icon: Setting },
  { name: 'knowledge', label: '学习总结', icon: Reading, group: 'other' },
  { name: 'admin', label: '超级管理', icon: Monitor, group: 'other' },
  { name: 'feedback', label: '问题上报', icon: ChatDotRound, group: 'other' },
]
const primaryMenuItems = menuItems.filter((item) => item.group !== 'other')
const otherMenuItems = menuItems.filter((item) => item.group === 'other')
const selectedBuilderProjectId = computed({
  get: () => String(builderProject.value?.id || ''),
  set: (projectId) => switchBuilderProject(projectId),
})
const builderProjectOptions = computed(() => {
  const current = builderProject.value
  const options = builderProjects.value || []
  if (!current || options.some((item) => String(item.id) === String(current.id))) return options
  return [current, ...options]
})

function projectOptionLabel(project) {
  const protocolCode = projectProtocolCode(project)
  const name = project.name || '未命名项目'
  return protocolCode ? `${protocolCode} · ${name}` : name
}

function projectProtocolCode(project) {
  const explicitCode = String(
    project?.rdmp_project_code || project?.rdmpProjectCode || project?.project_code || '',
  ).trim()
  if (explicitCode) return explicitCode
  // 本地项目索引早期未保存 projectCode 时，从 RDMP 项目名称中只提取明确格式的
  // 方案编号；无法确认格式则留空，绝不显示本地随机 ID 作为业务编号。
  const name = String(project?.rdmp_project_name || project?.rdmpProjectName || '')
  return name.match(/\b[A-Z]{2,12}-\d{4,}\b/)?.[0] || ''
}

function writeBuilderProjectToUrl(projectId, { replace = false } = {}) {
  const url = new URL(window.location.href)
  if (projectId) url.searchParams.set('project_id', String(projectId))
  else url.searchParams.delete('project_id')
  window.history[replace ? 'replaceState' : 'pushState']({}, '', url)
}

async function loadBuilderProject(projectId, { replaceUrl = false } = {}) {
  if (!projectId) return
  const token = ++builderProjectLoadToken
  builderProjectLoading.value = true
  activeTab.value = 'project-builder'
  try {
    const res = await fetchProject(projectId)
    if (res.code !== 0) throw new Error(res.message || '项目不存在')
    if (token !== builderProjectLoadToken) return
    builderProject.value = res.data
    writeBuilderProjectToUrl(res.data.id, { replace: replaceUrl })
  } catch (error) {
    if (token !== builderProjectLoadToken) return
    console.error('加载构建项目失败', error)
    writeBuilderProjectToUrl('', { replace: true })
    if (!builderProject.value) activeTab.value = 'projects'
  } finally {
    if (token === builderProjectLoadToken) builderProjectLoading.value = false
  }
}

async function loadBuilderProjectsWhenNeeded(visible) {
  if (!visible || builderProjects.value.length || builderProjectsLoading.value) return
  builderProjectsLoading.value = true
  try {
    const res = await fetchProjects()
    if (res.code === 0) builderProjects.value = res.data || []
  } catch (error) {
    console.error('加载项目切换列表失败', error)
  } finally {
    builderProjectsLoading.value = false
  }
}

async function switchBuilderProject(projectId) {
  if (!projectId || String(projectId) === String(builderProject.value?.id || '')) return
  await loadBuilderProject(projectId)
}

function openRdmpRuleDetails(project) {
  rdmpRuleProject.value = project
  activeTab.value = 'rdmp-rule-details'
}

function openProjectBuilder(project) {
  builderProject.value = project
  activeTab.value = 'project-builder'
  writeBuilderProjectToUrl(project.id)
}

function closeProjectBuilder() {
  activeTab.value = 'projects'
  writeBuilderProjectToUrl('', { replace: true })
}

function openProjectDetail(project) {
  detailProject.value = project
  activeTab.value = 'project-details'
}

function openProjectRuleProfile(project) {
  ruleProfileFilter.value = { projectId: Number(project.project_id), revision: Date.now() }
  activeTab.value = 'rule-profile'
}

onMounted(async () => {
  if (requestedBuilderProjectId) loadBuilderProject(requestedBuilderProjectId, { replaceUrl: true })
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

watch(activeTab, (val) => {
  const isMenuTab = menuItems.some((item) => item.name === val)
  localStorage.setItem('dvp_active_tab', isMenuTab ? val : 'projects')
  if (val !== 'project-builder' && new URLSearchParams(window.location.search).has('project_id')) {
    writeBuilderProjectToUrl('', { replace: true })
  }
})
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
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.page-header-title { min-width: 0; }
.header-project-context {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: min(360px, 40vw);
}
.header-project-label {
  color: color-mix(in srgb, var(--sidebar-fg) 78%, transparent);
  font-size: 12px;
  white-space: nowrap;
}
.header-project-select { flex: 1; min-width: 0; }
.header-project-back { color: var(--sidebar-fg); }
.header-project-select :deep(.el-select__wrapper) {
  min-height: 30px;
  background: color-mix(in srgb, #fff 94%, transparent);
  box-shadow: none;
}
.builder-loading-surface {
  min-height: 360px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: var(--surface);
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

.sidebar-item:focus-visible {
  outline: 2px solid #fff;
  outline-offset: -2px;
}

.sidebar-group-label {
  margin: 14px 10px 6px;
  color: rgba(255, 255, 255, 0.42);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}
.sidebar.collapsed .sidebar-group-label {
  height: 1px;
  margin: 12px 8px 8px;
  background: rgba(255, 255, 255, 0.18);
  overflow: hidden;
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

@media (max-width: 768px) {
  .sidebar { width: 56px; }
  .sidebar-hd { height: 40px; padding: 0; justify-content: center; }
  .sidebar-brand, .sidebar-group-label, .sidebar-item-label { display: none; }
  .sidebar-item { justify-content: center; gap: 0; padding: 10px 0; }
  .sidebar-footer { display: none; }
  .app-content { padding: 12px; }
  .page-header { gap: 8px; }
  .header-project-label { display: none; }
  .header-project-context { min-width: 170px; }
}
</style>
