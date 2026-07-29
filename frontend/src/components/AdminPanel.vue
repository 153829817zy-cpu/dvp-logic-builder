<template>
  <div>
    <el-row :gutter="20">
      <el-col :span="14">
        <div class="section-card">
          <h3 class="section-title">Cursor Agent 配置</h3>
          <el-form v-loading="loading" :model="form" label-width="130px" label-position="left">
            <el-form-item label="API Key">
              <el-input
                v-model="form.cursor_api_key"
                type="password"
                show-password
                placeholder="Cursor Dashboard → API 密钥"
              />
              <div v-if="config.has_api_key" class="hint">已配置：{{ config.api_key_masked }}</div>
            </el-form-item>
            <el-form-item label="默认模型">
              <el-select v-model="form.default_model" filterable style="width: 100%">
                <el-option v-for="m in modelOptions" :key="m.id" :label="m.name || m.id" :value="m.id" />
              </el-select>
            </el-form-item>
            <el-form-item label="启用模型">
              <el-select v-model="form.enabled_models" multiple filterable style="width: 100%">
                <el-option v-for="m in modelOptions" :key="m.id" :label="m.name || m.id" :value="m.id" />
              </el-select>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="saving" @click="saveConfig">保存配置</el-button>
              <el-button @click="loadModels">刷新模型列表</el-button>
            </el-form-item>
          </el-form>
        </div>

        <div class="section-card">
          <h3 class="section-title">对话测试</h3>
          <p class="hint">使用 Cursor SDK 多轮对话，验证模型配置是否合适。</p>
          <div ref="chatBoxRef" class="chat-box">
            <div v-for="(msg, i) in messages" :key="i" :class="['chat-msg', msg.role]">
              <strong>{{ msg.role === 'user' ? '我' : 'Agent' }}：</strong>{{ msg.content }}
            </div>
            <div v-if="!messages.length" class="chat-empty">发送消息开始测试…</div>
          </div>
          <div class="chat-input-row">
            <el-select v-model="chatModel" placeholder="模型" style="width: 180px">
              <el-option v-for="m in chatModelOptions" :key="m" :label="m" :value="m" />
            </el-select>
            <el-input
              v-model="chatInput"
              placeholder="输入测试消息，Enter 发送"
              @keyup.enter="sendChat"
            />
            <el-button type="primary" :loading="chatting" @click="sendChat">发送</el-button>
            <el-button @click="resetChat">清空</el-button>
          </div>
          <div v-if="lastUsage.estimated_tokens" class="hint">
            本次估算 Token：{{ lastUsage.estimated_tokens }}（输入 {{ lastUsage.prompt_chars }} 字 / 输出 {{ lastUsage.response_chars }} 字）
          </div>
        </div>
      </el-col>

      <el-col :span="10">
        <div class="section-card">
          <h3 class="section-title">Token 用量统计</h3>
          <div class="stat-grid">
            <div class="stat-item">
              <div class="num">{{ stats.total_requests || 0 }}</div>
              <div class="label">总请求数</div>
            </div>
            <div class="stat-item">
              <div class="num">{{ stats.total_estimated_tokens || 0 }}</div>
              <div class="label">估算 Token</div>
            </div>
          </div>
          <p class="hint">{{ stats.note }}</p>

          <h4 style="margin: 16px 0 8px">按模型</h4>
          <el-table :data="modelStatsRows" size="small" border empty-text="暂无数据">
            <el-table-column prop="model" label="模型" />
            <el-table-column prop="count" label="次数" width="70" align="center" />
            <el-table-column prop="tokens" label="Token" width="80" align="center" />
          </el-table>

          <h4 style="margin: 16px 0 8px">按操作</h4>
          <el-table :data="opStatsRows" size="small" border empty-text="暂无数据">
            <el-table-column prop="operation" label="操作" />
            <el-table-column prop="count" label="次数" width="70" align="center" />
            <el-table-column prop="tokens" label="Token" width="80" align="center" />
          </el-table>

          <h4 style="margin: 16px 0 8px">最近记录</h4>
          <el-table :data="stats.recent_logs || []" size="small" border max-height="240">
            <el-table-column prop="operation" label="操作" width="90" />
            <el-table-column prop="model" label="模型" width="110" show-overflow-tooltip />
            <el-table-column prop="estimated_tokens" label="Token" width="70" align="center" />
            <el-table-column prop="status" label="状态" width="70" />
            <el-table-column label="时间" width="150">
              <template #default="{ row }">{{ formatBeijingTime(row.created_at) }}</template>
            </el-table-column>
          </el-table>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  adminChat,
  fetchAdminConfig,
  fetchAdminModels,
  fetchTokenStats,
  saveAdminConfig,
} from '../api'
import { formatBeijingTime } from '../utils/time.js'
import { HARDCODED_CURSOR_API_KEY } from '../localHardcodedDefaults.js'

const loading = ref(false)
const saving = ref(false)
const chatting = ref(false)
const config = ref({})
const modelOptions = ref([{ id: 'composer-2.5', name: 'composer-2.5' }])
const stats = ref({})
const messages = ref([])
const chatInput = ref('')
const chatModel = ref('')
const sessionId = ref('')
const lastUsage = ref({})
const chatBoxRef = ref(null)

const form = reactive({
  cursor_api_key: HARDCODED_CURSOR_API_KEY || '',
  default_model: 'composer-2.5',
  enabled_models: ['composer-2.5'],
})

const chatModelOptions = computed(() => {
  const enabled = form.enabled_models?.length ? form.enabled_models : [form.default_model]
  return enabled.filter(Boolean)
})

const modelStatsRows = computed(() =>
  Object.entries(stats.value.by_model || {}).map(([model, v]) => ({
    model,
    count: v.count,
    tokens: v.tokens,
  })),
)

const opStatsRows = computed(() =>
  Object.entries(stats.value.by_operation || {}).map(([operation, v]) => ({
    operation,
    count: v.count,
    tokens: v.tokens,
  })),
)

async function loadConfig() {
  loading.value = true
  try {
    const res = await fetchAdminConfig()
    if (res.code === 0) {
      config.value = res.data
      form.default_model = res.data.default_model
      form.enabled_models = res.data.enabled_models || []
      chatModel.value = res.data.default_model
      form.cursor_api_key = HARDCODED_CURSOR_API_KEY || ''
    } else {
      form.cursor_api_key = HARDCODED_CURSOR_API_KEY || ''
    }
  } finally {
    loading.value = false
  }
}

async function loadModels() {
  try {
    const res = await fetchAdminModels()
    if (res.code === 0) {
      modelOptions.value = res.data.models || []
      if (res.data.default_model) form.default_model = res.data.default_model
      if (res.data.enabled_models?.length) form.enabled_models = res.data.enabled_models
    }
  } catch (e) {
    ElMessage.warning(e.message || '获取模型列表失败，请检查 API Key')
  }
}

async function saveConfig() {
  saving.value = true
  try {
    const payload = { ...form }
    if (!payload.cursor_api_key) delete payload.cursor_api_key
    const res = await saveAdminConfig(payload)
    if (res.code === 0) {
      config.value = res.data
      form.cursor_api_key = HARDCODED_CURSOR_API_KEY || ''
      ElMessage.success('配置已保存')
      loadModels()
    }
  } catch (e) {
    ElMessage.error(e.message || '保存失败')
  } finally {
    saving.value = false
  }
}

async function loadStats() {
  const res = await fetchTokenStats()
  if (res.code === 0) stats.value = res.data
}

async function sendChat() {
  const text = chatInput.value.trim()
  if (!text) return
  chatting.value = true
  messages.value.push({ role: 'user', content: text })
  chatInput.value = ''
  await scrollChat()

  try {
    const res = await adminChat({
      message: text,
      model: chatModel.value,
      session_id: sessionId.value || undefined,
    })
    if (res.code === 0) {
      messages.value.push({ role: 'assistant', content: res.data.reply })
      sessionId.value = res.data.session_id
      lastUsage.value = res.data.usage || {}
      loadStats()
    } else {
      ElMessage.error(res.message || '对话失败')
    }
  } catch (e) {
    ElMessage.error(e.message || '对话请求失败')
  } finally {
    chatting.value = false
    await scrollChat()
  }
}

function resetChat() {
  messages.value = []
  sessionId.value = ''
  lastUsage.value = {}
}

async function scrollChat() {
  await nextTick()
  if (chatBoxRef.value) chatBoxRef.value.scrollTop = chatBoxRef.value.scrollHeight
}

onMounted(async () => {
  await loadConfig()
  await loadModels()
  await loadStats()
})
</script>

<style scoped>
.hint {
  color: #909399;
  font-size: 12px;
  margin-top: 4px;
}
.chat-box {
  height: 280px;
  overflow-y: auto;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  padding: 12px;
  background: #fafafa;
  margin-bottom: 12px;
}
.chat-msg {
  margin-bottom: 10px;
  line-height: 1.6;
  font-size: 14px;
}
.chat-msg.user {
  color: #303133;
}
.chat-msg.assistant {
  color: #1a6fb5;
}
.chat-empty {
  color: #c0c4cc;
  text-align: center;
  padding: 80px 0;
}
.chat-input-row {
  display: flex;
  gap: 8px;
}
</style>
