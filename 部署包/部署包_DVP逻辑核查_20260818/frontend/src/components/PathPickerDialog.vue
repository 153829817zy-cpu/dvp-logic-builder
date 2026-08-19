<template>
  <el-dialog
    v-model="visible"
    title="选择本地目录"
    width="640px"
    destroy-on-close
    @open="onOpen"
  >
    <div class="path-picker">
      <div class="path-toolbar">
        <el-input
          v-model="search"
          placeholder="搜索文件夹名称"
          clearable
          prefix-icon="Search"
          @input="loadCurrent"
        />
        <el-button :disabled="!parentPath" @click="goParent">上级</el-button>
      </div>
      <p class="current-path">{{ currentPath || '加载中…' }}</p>
      <el-scrollbar height="320px">
        <div v-loading="loading" class="dir-list">
          <div
            v-for="dir in directories"
            :key="dir.path"
            class="dir-item"
            :class="{ selected: selectedPath === dir.path }"
            @click="selectDir(dir)"
            @dblclick="enterDir(dir)"
          >
            <el-icon><Folder /></el-icon>
            <span class="dir-name">{{ dir.name }}</span>
            <el-tag v-if="dir.empty" size="small" type="success">空</el-tag>
            <el-tag v-else size="small" type="info">{{ dir.child_count }} 项</el-tag>
          </div>
          <el-empty v-if="!loading && !directories.length" description="无子文件夹" />
        </div>
      </el-scrollbar>
    </div>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :disabled="!selectedPath" @click="confirm">选择此目录</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { ref, watch } from 'vue'
import { Folder } from '@element-plus/icons-vue'
import { fetchFsList, fetchFsRoots } from '../api'

const visible = defineModel({ type: Boolean, default: false })
const emit = defineEmits(['select'])

const loading = ref(false)
const currentPath = ref('')
const parentPath = ref(null)
const directories = ref([])
const search = ref('')
const selectedPath = ref('')

async function onOpen() {
  search.value = ''
  selectedPath.value = ''
  loading.value = true
  try {
    const roots = await fetchFsRoots()
    if (roots.code === 0 && roots.data?.length) {
      currentPath.value = roots.data[0].path
      await loadCurrent()
    }
  } finally {
    loading.value = false
  }
}

async function loadCurrent() {
  if (!currentPath.value) return
  loading.value = true
  try {
    const res = await fetchFsList(currentPath.value, search.value)
    if (res.code === 0) {
      currentPath.value = res.data.current
      parentPath.value = res.data.parent
      directories.value = res.data.directories || []
    }
  } finally {
    loading.value = false
  }
}

function selectDir(dir) {
  selectedPath.value = dir.path
}

function enterDir(dir) {
  currentPath.value = dir.path
  selectedPath.value = dir.path
  search.value = ''
  loadCurrent()
}

function goParent() {
  if (parentPath.value) {
    currentPath.value = parentPath.value
    search.value = ''
    loadCurrent()
  }
}

function confirm() {
  emit('select', selectedPath.value)
  visible.value = false
}
</script>

<style scoped>
.path-toolbar {
  display: flex;
  gap: 8px;
  margin-bottom: 8px;
}
.current-path {
  font-size: 12px;
  color: var(--muted-fg);
  word-break: break-all;
  margin: 0 0 8px;
}
.dir-list {
  min-height: 200px;
}
.dir-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 4px;
  cursor: pointer;
}
.dir-item:hover {
  background: var(--bg);
}
.dir-item.selected {
  background: var(--primary-soft);
}
.dir-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
