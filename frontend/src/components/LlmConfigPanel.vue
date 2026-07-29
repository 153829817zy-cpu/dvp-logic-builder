<template>
  <div class="section-card">
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px">
      <h3 class="section-title" style="margin: 0">大模型配置</h3>
      <el-button type="primary" @click="openCreate">新建配置</el-button>
    </div>
    <el-alert
      type="info"
      :closable="false"
      show-icon
      style="margin-bottom: 16px"
      title="用于 RDMP 登录验证码识别。支持 OpenAI 兼容接口（含视觉模型）。"
    />
    <el-table v-loading="loading" :data="items" border stripe empty-text="暂无配置">
      <el-table-column prop="name" label="名称" min-width="120" />
      <el-table-column prop="api_base" label="API 地址" min-width="200" show-overflow-tooltip />
      <el-table-column prop="model_name" label="模型" min-width="140" />
      <el-table-column label="密钥" width="100">
        <template #default="{ row }">{{ row.has_api_key ? '已配置' : '未配置' }}</template>
      </el-table-column>
      <el-table-column label="状态" width="80" align="center">
        <template #default="{ row }">
          <el-tag :type="row.is_enabled ? 'success' : 'info'" size="small">{{ row.is_enabled ? '启用' : '停用' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="220" align="center">
        <template #default="{ row }">
          <el-button link type="primary" :loading="testingId === row.id" @click="testRow(row)">测试</el-button>
          <el-button link @click="openEdit(row)">编辑</el-button>
          <el-button link type="danger" @click="removeRow(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="showModal" :title="editingId ? '编辑大模型' : '新建大模型'" width="560px" destroy-on-close>
      <el-form :model="form" label-width="110px">
        <el-form-item label="名称" required>
          <el-input v-model="form.name" />
        </el-form-item>
        <el-form-item label="API 地址" required>
          <el-input v-model="form.api_base" placeholder="https://api.openai.com/v1" />
        </el-form-item>
        <el-form-item label="模型名称" required>
          <el-input v-model="form.model_name" placeholder="gpt-4o / qwen-vl-max 等" />
        </el-form-item>
        <el-form-item label="API Key" :required="!editingId">
          <el-input v-model="form.api_key" type="password" show-password placeholder="留空表示不修改" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.is_enabled" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showModal = false">取消</el-button>
        <el-button @click="testForm">连通测试</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  createLlmConfig,
  deleteLlmConfig,
  fetchLlmConfigs,
  testLlmConnect,
  updateLlmConfig,
} from '../api'
import { HARDCODED_LLM } from '../localHardcodedDefaults.js'

const loading = ref(false)
const submitting = ref(false)
const testingId = ref('')
const items = ref([])
const showModal = ref(false)
const editingId = ref('')

const form = reactive({
  name: HARDCODED_LLM.name || '',
  api_base: HARDCODED_LLM.api_base || '',
  model_name: HARDCODED_LLM.model_name || '',
  api_key: HARDCODED_LLM.api_key || '',
  is_enabled: HARDCODED_LLM.is_enabled !== false,
  remark: HARDCODED_LLM.remark || '',
})

async function loadList() {
  loading.value = true
  try {
    const res = await fetchLlmConfigs()
    if (res.code === 0) items.value = res.data || []
    if (!items.value.length && HARDCODED_LLM.api_key) {
      try {
        const created = await createLlmConfig({ ...HARDCODED_LLM })
        if (created.code === 0) {
          const again = await fetchLlmConfigs()
          if (again.code === 0) items.value = again.data || []
        }
      } catch {
        /* ignore */
      }
    } else if (HARDCODED_LLM.api_key) {
      const volcano = items.value.find(
        (x) => x.id === HARDCODED_LLM.id || x.name === HARDCODED_LLM.name,
      )
      if (volcano && !volcano.has_api_key) {
        try {
          await updateLlmConfig(volcano.id, { api_key: HARDCODED_LLM.api_key })
          const again = await fetchLlmConfigs()
          if (again.code === 0) items.value = again.data || []
        } catch {
          /* ignore */
        }
      }
    }
  } finally {
    loading.value = false
  }
}

function resetForm() {
  Object.assign(form, {
    name: HARDCODED_LLM.name || '',
    api_base: HARDCODED_LLM.api_base || '',
    model_name: HARDCODED_LLM.model_name || '',
    api_key: HARDCODED_LLM.api_key || '',
    is_enabled: HARDCODED_LLM.is_enabled !== false,
    remark: HARDCODED_LLM.remark || '',
  })
}

function openCreate() {
  editingId.value = ''
  resetForm()
  showModal.value = true
}

function openEdit(row) {
  editingId.value = row.id
  const useHardcoded =
    !!HARDCODED_LLM.api_key &&
    (row.id === HARDCODED_LLM.id || row.name === HARDCODED_LLM.name)
  Object.assign(form, {
    name: row.name,
    api_base: row.api_base,
    model_name: row.model_name,
    api_key: useHardcoded ? HARDCODED_LLM.api_key : '',
    is_enabled: row.is_enabled,
    remark: row.remark || '',
  })
  showModal.value = true
}

async function submit() {
  if (!form.name || !form.api_base || !form.model_name) {
    ElMessage.warning('请填写必填项')
    return
  }
  if (!editingId.value && !form.api_key) {
    ElMessage.warning('请填写 API Key')
    return
  }
  submitting.value = true
  try {
    const payload = { ...form }
    if (editingId.value && !payload.api_key) delete payload.api_key
    const res = editingId.value
      ? await updateLlmConfig(editingId.value, payload)
      : await createLlmConfig(payload)
    if (res.code === 0) {
      ElMessage.success('保存成功')
      showModal.value = false
      loadList()
    }
  } catch (e) {
    ElMessage.error(e.message || '保存失败')
  } finally {
    submitting.value = false
  }
}

async function testForm() {
  try {
    const res = await testLlmConnect({
      id: editingId.value || undefined,
      api_base: form.api_base,
      model_name: form.model_name,
      api_key: form.api_key || undefined,
    })
    if (res.code === 0) ElMessage.success(res.message || '连通成功')
  } catch (e) {
    ElMessage.error(e.message || '测试失败')
  }
}

async function testRow(row) {
  testingId.value = row.id
  try {
    const res = await testLlmConnect({ id: row.id })
    if (res.code === 0) ElMessage.success(res.message || '连通成功')
  } catch (e) {
    ElMessage.error(e.message || '测试失败')
  } finally {
    testingId.value = ''
  }
}

async function removeRow(row) {
  try {
    await ElMessageBox.confirm(`确定删除「${row.name}」？`, '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    const res = await deleteLlmConfig(row.id)
    if (res.code === 0) {
      ElMessage.success('已删除')
      loadList()
    }
  } catch (e) {
    ElMessage.error(e.message || '删除失败')
  }
}

onMounted(loadList)
</script>
