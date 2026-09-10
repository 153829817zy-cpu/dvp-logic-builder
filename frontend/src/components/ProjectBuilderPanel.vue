<template>
  <div class="project-builder-page">
    <section class="section-card builder-hero">
      <div>
        <h3 class="section-title">规则构建 · {{ activeProject.name }}</h3>
        <p>在当前项目中完成 DVP 解析、草案构建、RDMP 试运行及规则创建。</p>
      </div>
      <div class="builder-hero-actions">
        <el-select
          v-model="selectedProjectId"
          class="builder-project-select"
          size="default"
          filterable
          :loading="projectsLoading"
          :disabled="projectsLoading"
          placeholder="切换项目"
          aria-label="切换规则构建项目"
          @change="switchProject"
        >
          <el-option
            v-for="item in projects"
            :key="item.id"
            :label="projectOptionLabel(item)"
            :value="String(item.id)"
          />
        </el-select>
        <el-button @click="$emit('back')">返回项目列表</el-button>
      </div>
    </section>
    <BuilderPanel :key="activeProject.id" :active-project="activeProject" />
  </div>
</template>

<script setup>
import { onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchProjects } from '../api'
import BuilderPanel from './BuilderPanel.vue'

const props = defineProps({ project: { type: Object, required: true } })
defineEmits(['back'])

const activeProject = ref(props.project)
const selectedProjectId = ref(String(props.project.id))
const projects = ref([])
const projectsLoading = ref(false)

function projectOptionLabel(item) {
  return `${item.id} · ${item.name || '未命名项目'}`
}

function switchProject(projectId) {
  const nextProject = projects.value.find((item) => String(item.id) === String(projectId))
  if (!nextProject || String(nextProject.id) === String(activeProject.value.id)) return
  activeProject.value = nextProject
}

async function loadProjects() {
  projectsLoading.value = true
  try {
    const res = await fetchProjects()
    if (res.code !== 0) throw new Error(res.message || '项目列表加载失败')
    projects.value = res.data || []
    const current = projects.value.find((item) => String(item.id) === String(activeProject.value.id))
    if (current) activeProject.value = current
  } catch (error) {
    ElMessage.error(error.message || '项目列表加载失败')
  } finally {
    projectsLoading.value = false
  }
}

watch(() => props.project, (project) => {
  activeProject.value = project
  selectedProjectId.value = String(project.id)
}, { deep: true })

watch(activeProject, (project) => {
  selectedProjectId.value = String(project.id)
})

onMounted(loadProjects)
</script>

<style scoped>
.builder-hero {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}
.builder-hero .section-title {
  margin: 0;
}
.builder-hero p {
  margin: 8px 0 0;
  color: var(--muted-fg);
  font-size: 13px;
}
.builder-hero-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.builder-project-select {
  width: min(320px, 42vw);
}
@media (max-width: 640px) {
  .builder-hero { flex-direction: column; }
  .builder-hero-actions { width: 100%; }
  .builder-project-select { flex: 1; width: auto; }
}
</style>
