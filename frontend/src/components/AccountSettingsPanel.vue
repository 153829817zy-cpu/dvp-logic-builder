<template>
  <div>
    <div class="section-card">
      <h3 class="section-title">RDMP 账号设置</h3>
      <el-alert
        type="info"
        :closable="false"
        show-icon
        style="margin-bottom: 16px"
        title="配置 RDMP 登录账号后，可手动填写 Token，或通过验证码模型自动获取，供项目创建与规则推送使用。"
      />
      <el-form v-loading="loading" :model="form" label-width="120px" label-position="left">
        <el-form-item label="RDMP 地址">
          <el-input v-model="form.rdmp_base_url" placeholder="http://dev-rdmp.medinc.cn" />
        </el-form-item>
        <el-form-item label="登录账号">
          <el-input v-model="form.username" placeholder="手机号 / 邮箱 / 用户名" />
        </el-form-item>
        <el-form-item label="登录密码">
          <el-input v-model="form.password" type="password" show-password placeholder="保存后加密存储于本地" />
          <p v-if="account.has_password && !form.password" class="hint">已保存密码，留空表示不修改</p>
        </el-form-item>
        <el-form-item label="验证码模型">
          <el-select
            v-model="form.captcha_llm_config_id"
            clearable
            placeholder="默认使用最新启用的模型"
            style="width: 100%"
            @visible-change="onLlmSelectVisible"
          >
            <el-option
              v-for="m in llmOptions"
              :key="m.id"
              :label="llmOptionLabel(m)"
              :value="m.id"
              :disabled="!m.is_enabled"
            />
          </el-select>
          <p v-if="!llmOptions.length" class="hint">请先在「大模型配置」中添加并启用模型</p>
        </el-form-item>
        <el-form-item label="RDMP Token">
          <el-input
            v-model="form.token"
            type="password"
            show-password
            placeholder="手动粘贴 Token，保存后加密存储于本地"
          />
          <p v-if="account.has_token && !form.token" class="hint">已配置：{{ account.token_masked }}，留空表示不修改</p>
          <p v-if="account.token_fetched_at" class="hint">最近更新：{{ formatBeijingTime(account.token_fetched_at) }}</p>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="saving" @click="saveSettings">保存配置</el-button>
          <el-button type="success" :loading="fetching" @click="fetchToken">自动获取 Token</el-button>
          <el-button :loading="captchaLoading" @click="startManualLogin">手动验证码登录</el-button>
        </el-form-item>
      </el-form>
    </div>

    <div v-if="manualMode" class="section-card">
      <h3 class="section-title">手动验证码登录</h3>
      <el-form label-width="120px" label-position="left">
        <el-form-item label="验证码图片">
          <div class="captcha-manual-box">
            <img
              v-if="captchaData.image"
              :src="captchaSrc(captchaData.image)"
              alt="验证码"
              class="captcha-img"
            />
            <el-button link type="primary" :loading="captchaLoading" @click="refreshCaptcha">
              刷新验证码
            </el-button>
          </div>
        </el-form-item>
        <el-form-item label="输入验证码">
          <el-input
            v-model="captchaInput"
            placeholder="请输入图片中的验证码"
            style="max-width: 240px"
            @keyup.enter="submitManualLogin"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="loginLoading" @click="submitManualLogin">
            提交登录
          </el-button>
          <el-button @click="cancelManualLogin">取消</el-button>
        </el-form-item>
      </el-form>
    </div>

    <div v-if="progressLogs.length" class="section-card">
      <h3 class="section-title">获取进度</h3>
      <el-timeline>
        <el-timeline-item
          v-for="log in progressLogs"
          :key="log.id"
          :type="log.type === 'error' ? 'danger' : log.type === 'done' ? 'success' : 'primary'"
        >
          <div>{{ log.message }}</div>
          <div v-if="log.captchaImage" class="captcha-box">
            <img :src="captchaSrc(log.captchaImage)" alt="验证码" class="captcha-img" />
            <p v-if="log.captchaCode" class="hint">识别结果：{{ log.captchaCode }}</p>
          </div>
        </el-timeline-item>
      </el-timeline>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  fetchAccountSettings,
  saveAccountSettings,
  fetchAccountTokenStream,
  fetchCaptcha,
  manualLogin,
  fetchLlmConfigs,
} from '../api'
import { formatBeijingTime } from '../utils/time.js'
import { HARDCODED_ACCOUNT } from '../localHardcodedDefaults.js'

const loading = ref(false)
const saving = ref(false)
const fetching = ref(false)
const account = ref({})
const llmOptions = ref([])
const progressLogs = ref([])

// 手动验证码登录
const manualMode = ref(false)
const captchaLoading = ref(false)
const loginLoading = ref(false)
const captchaInput = ref('')
const captchaData = reactive({
  sessionKey: '',
  uid: '',
  image: '',
})

const form = reactive({
  rdmp_base_url: HARDCODED_ACCOUNT.rdmp_base_url || '',
  username: HARDCODED_ACCOUNT.username || '',
  password: HARDCODED_ACCOUNT.password || '',
  token: HARDCODED_ACCOUNT.token || '',
  captcha_llm_config_id: HARDCODED_ACCOUNT.captcha_llm_config_id || '',
})

async function loadLlmOptions() {
  try {
    const llmRes = await fetchLlmConfigs()
    if (llmRes.code === 0) {
      llmOptions.value = llmRes.data || []
    }
  } catch {
    llmOptions.value = []
  }
}

function llmOptionLabel(m) {
  const model = m.model_name ? ` · ${m.model_name}` : ''
  const status = m.is_enabled ? '' : '（已停用）'
  return `${m.name || m.id}${model}${status}`
}

async function loadData() {
  loading.value = true
  try {
    const accRes = await fetchAccountSettings()
    if (accRes.code === 0) {
      account.value = accRes.data
      form.rdmp_base_url = accRes.data.rdmp_base_url || HARDCODED_ACCOUNT.rdmp_base_url || ''
      form.username = accRes.data.username || HARDCODED_ACCOUNT.username || ''
      form.captcha_llm_config_id =
        accRes.data.captcha_llm_config_id || HARDCODED_ACCOUNT.captcha_llm_config_id || ''
      form.password = HARDCODED_ACCOUNT.password || ''
      form.token = HARDCODED_ACCOUNT.token || ''
    } else {
      Object.assign(form, {
        rdmp_base_url: HARDCODED_ACCOUNT.rdmp_base_url || '',
        username: HARDCODED_ACCOUNT.username || '',
        password: HARDCODED_ACCOUNT.password || '',
        token: HARDCODED_ACCOUNT.token || '',
        captcha_llm_config_id: HARDCODED_ACCOUNT.captcha_llm_config_id || '',
      })
    }
    await loadLlmOptions()
  } finally {
    loading.value = false
  }
}

async function onLlmSelectVisible(visible) {
  if (visible) await loadLlmOptions()
}

defineExpose({ refresh: loadData })

async function saveSettings() {
  saving.value = true
  try {
    const payload = {
      rdmp_base_url: form.rdmp_base_url,
      username: form.username,
      captcha_llm_config_id: form.captcha_llm_config_id,
    }
    if (form.password) payload.password = form.password
    if (form.token) payload.token = form.token.trim()
    const res = await saveAccountSettings(payload)
    if (res.code === 0) {
      account.value = res.data
      form.password = HARDCODED_ACCOUNT.password || ''
      form.token = HARDCODED_ACCOUNT.token || ''
      ElMessage.success('配置已保存')
    }
  } catch (e) {
    ElMessage.error(e.message || '保存失败')
  } finally {
    saving.value = false
  }
}

function captchaSrc(image) {
  const src = (image || '').trim()
  if (!src) return ''
  if (src.startsWith('data:')) return src
  return `data:image/png;base64,${src}`
}

function upsertProgress(data) {
  const attempt = data.attempt || 0
  let step = data.step || 'info'
  let type = 'info'

  if (step === 'captcha_retry') {
    step = 'captcha'
  } else if (step === 'login_success') {
    step = 'login'
    type = 'done'
  }

  const id = attempt ? `${step}-${attempt}` : step
  const item = {
    id,
    type,
    message: data.message || '',
    step,
    attempt,
    captchaImage: data.captcha_image || '',
    captchaCode: data.captcha_code || '',
  }

  const idx = progressLogs.value.findIndex((l) => l.id === id)
  if (idx >= 0) {
    const prev = progressLogs.value[idx]
    item.captchaImage = item.captchaImage || prev.captchaImage
    item.captchaCode = item.captchaCode || prev.captchaCode
    if (type === 'info' && prev.type === 'done') item.type = 'done'
    progressLogs.value[idx] = item
  } else {
    progressLogs.value.push(item)
  }
}

async function fetchToken() {
  if (!form.rdmp_base_url) {
    ElMessage.warning('请先填写 RDMP 地址')
    return
  }
  if (!form.username) {
    ElMessage.warning('请先填写登录账号')
    return
  }
  if (!form.password && !account.value.has_password) {
    ElMessage.warning('请先填写登录密码')
    return
  }
  if (!llmOptions.value.some((x) => x.is_enabled)) {
    ElMessage.warning('请先在大模型配置中添加并启用模型')
    return
  }

  fetching.value = true
  progressLogs.value = [{ id: 'start', type: 'info', message: '开始获取 Token…', step: 'start' }]
  try {
    await fetchAccountTokenStream(
      {
        rdmp_base_url: form.rdmp_base_url,
        username: form.username,
        password: form.password || undefined,
        captcha_llm_config_id: form.captcha_llm_config_id || undefined,
      },
      (event) => {
        if (event.type === 'progress') {
          upsertProgress(event.data || {})
        } else if (event.type === 'done') {
          progressLogs.value.push({
            id: 'done',
            type: 'done',
            message: event.message || 'Token 获取成功',
            step: 'done',
          })
          ElMessage.success('Token 获取成功')
          loadData()
        } else if (event.type === 'error') {
          progressLogs.value.push({
            id: `error-${Date.now()}`,
            type: 'error',
            message: event.message,
            step: 'error',
          })
          ElMessage.error(event.message || '获取失败')
        }
      },
    )
  } catch (e) {
    progressLogs.value.push({
      id: `error-${Date.now()}`,
      type: 'error',
      message: e.message || '获取失败',
      step: 'error',
    })
    ElMessage.error(e.message || '获取失败')
  } finally {
    fetching.value = false
  }
}

async function startManualLogin() {
  if (!form.rdmp_base_url) {
    ElMessage.warning('请先填写 RDMP 地址')
    return
  }
  if (!form.username) {
    ElMessage.warning('请先填写登录账号')
    return
  }
  if (!form.password && !account.value.has_password) {
    ElMessage.warning('请先填写登录密码')
    return
  }
  manualMode.value = true
  captchaInput.value = ''
  await refreshCaptcha()
}

async function refreshCaptcha() {
  captchaLoading.value = true
  try {
    const res = await fetchCaptcha({ rdmp_base_url: form.rdmp_base_url })
    if (res.code === 0) {
      captchaData.sessionKey = res.data.session_key
      captchaData.uid = res.data.uid
      captchaData.image = res.data.captcha_image
      captchaInput.value = ''
    } else {
      ElMessage.error(res.message || '获取验证码失败')
    }
  } catch (e) {
    ElMessage.error(e.message || '获取验证码失败')
  } finally {
    captchaLoading.value = false
  }
}

async function submitManualLogin() {
  if (!captchaInput.value) {
    ElMessage.warning('请输入验证码')
    return
  }
  loginLoading.value = true
  try {
    const res = await manualLogin({
      rdmp_base_url: form.rdmp_base_url,
      username: form.username,
      password: form.password || undefined,
      session_key: captchaData.sessionKey,
      uid: captchaData.uid,
      captcha: captchaInput.value.trim(),
    })
    if (res.code === 0) {
      ElMessage.success('Token 获取成功')
      manualMode.value = false
      captchaInput.value = ''
      captchaData.image = ''
      loadData()
    } else {
      ElMessage.error(res.message || '登录失败')
      // 验证码错误时自动刷新
      if ((res.message || '').includes('验证码')) {
        await refreshCaptcha()
      }
    }
  } catch (e) {
    ElMessage.error(e.message || '登录失败')
    if ((e.message || '').includes('验证码')) {
      await refreshCaptcha()
    }
  } finally {
    loginLoading.value = false
  }
}

function cancelManualLogin() {
  manualMode.value = false
  captchaInput.value = ''
  captchaData.image = ''
}

onMounted(loadData)
</script>

<style scoped>
.hint {
  color: #909399;
  font-size: 12px;
  margin: 4px 0 0;
}
.captcha-box {
  margin-top: 8px;
}
.captcha-img {
  display: block;
  max-width: 160px;
  border: 1px solid #dcdfe6;
  border-radius: 4px;
  background: #fff;
}
.captcha-manual-box {
  display: flex;
  align-items: center;
  gap: 12px;
}
.captcha-manual-box .captcha-img {
  max-width: 200px;
  height: 60px;
}
</style>
