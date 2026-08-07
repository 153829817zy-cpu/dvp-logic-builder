<template>
  <div class="section-card">
    <h3 class="section-title">RDMP 对接配置</h3>
    <el-alert
      type="info"
      :closable="false"
      show-icon
      style="margin-bottom: 16px"
      title="RDMP Token 与登录账号统一在「系统设置 → RDMP 账号」管理。"
    />
    <el-descriptions v-if="account" :column="1" border size="small">
      <el-descriptions-item label="RDMP 地址">{{ account.rdmp_base_url || rdmp.baseUrl }}</el-descriptions-item>
      <el-descriptions-item label="登录账号">{{ account.username || '-' }}</el-descriptions-item>
      <el-descriptions-item label="Token">
        <el-tag v-if="account.has_token" type="success" size="small">{{ account.token_masked }}</el-tag>
        <el-tag v-else type="warning" size="small">未获取</el-tag>
      </el-descriptions-item>
    </el-descriptions>
    <el-form :model="rdmp" label-width="120px" label-position="left" style="margin-top: 16px">
      <el-row :gutter="16">
        <el-col :span="8">
          <el-form-item label="项目 ID">
            <el-input v-model="rdmp.projectId" placeholder="projectId" />
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="版本 ID">
            <el-input v-model="rdmp.versionId" placeholder="crfVersionId" />
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="快照 ID">
            <el-input v-model="rdmp.snapshotId" placeholder="curWorkSnapshotId" />
          </el-form-item>
        </el-col>
      </el-row>
      <p style="color: var(--muted-fg); font-size: 12px; margin: 0 0 12px 120px">
        手动调试时可填写项目/版本/快照 ID；正常使用请选择项目后自动带入。
      </p>
    </el-form>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref, watch } from 'vue'
import { fetchAccountSettings, fetchRdmpConfig } from '../api'

const STORAGE_KEY = 'dvp_rdmp_config'

const account = ref(null)
const rdmp = reactive({
  baseUrl: '',
  token: '',
  projectId: '',
  versionId: '',
  snapshotId: '',
})

function loadLocal() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) Object.assign(rdmp, JSON.parse(raw))
  } catch (_) { /* ignore */ }
}

function saveLocal() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...rdmp }))
}

watch(rdmp, saveLocal, { deep: true })

onMounted(async () => {
  loadLocal()
  try {
    const [cfgRes, accRes] = await Promise.all([fetchRdmpConfig(), fetchAccountSettings()])
    if (cfgRes.code === 0) {
      rdmp.baseUrl = cfgRes.data.base_url || rdmp.baseUrl
      account.value = cfgRes.data.account || null
    }
    if (accRes.code === 0) {
      account.value = accRes.data
      rdmp.baseUrl = accRes.data.rdmp_base_url || rdmp.baseUrl
    }
  } catch (_) { /* ignore */ }
})

function getConfig() {
  return { ...rdmp }
}

function validate() {
  const missing = []
  if (!account.value?.has_token) missing.push('RDMP Token（请至系统设置填写或获取）')
  if (!rdmp.projectId) missing.push('项目 ID')
  if (!rdmp.versionId) missing.push('版本 ID')
  if (!rdmp.snapshotId) missing.push('快照 ID')
  return missing
}

defineExpose({ getConfig, validate })
</script>
