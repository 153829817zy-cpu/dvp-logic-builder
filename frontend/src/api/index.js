import { request } from './request'

export function fetchKnowledge() {
  return request.get('/knowledge')
}

export function fetchRuleProfile() {
  return request.get('/rule-profile')
}

export function fetchRuleProfileRules(params) {
  return request.get('/rule-profile/rules', { params })
}

export function fetchRuleProfileRuleDetail(projectId, ruleId) {
  return request.get(`/rule-profile/rules/${encodeURIComponent(ruleId)}/detail`, { params: { project_id: projectId } })
}

export function fetchRuleProfileProject(projectId) {
  return request.get(`/rule-profile/projects/${encodeURIComponent(projectId)}`)
}

export function fetchRuleProfileAccountSync() {
  return request.get('/rule-profile/account-sync')
}

export function startRuleProfileAccountSync() {
  return request.post('/rule-profile/account-sync')
}

export function fetchProjectRdmpRules(projectId, params) {
  return request.get(`/projects/${projectId}/rdmp-rules`, { params })
}

export function refreshProjectRdmpRules(projectId) {
  return request.post(`/projects/${projectId}/rdmp-rules/refresh`)
}

export function fetchProjectRdmpRuleDetail(projectId, ruleId) {
  return request.get(`/projects/${projectId}/rdmp-rules/${ruleId}`)
}

export function previewProjectRdmpRuleInverse(projectId, ruleId) {
  return request.post(`/projects/${projectId}/rdmp-rules/${ruleId}/inverse-preview`)
}

export function fetchFsRoots() {
  return request.get('/fs/roots')
}

export function fetchFsList(path, search = '') {
  return request.get('/fs/list', { params: { path, search } })
}

export function validateEmptyPath(path) {
  return request.post('/fs/validate-empty', { path })
}

export function fetchProjects() {
  return request.get('/projects')
}

export function fetchProject(id) {
  return request.get(`/projects/${id}`)
}

export function fetchProjectInitStatus(id) {
  return request.get(`/projects/${id}/init-status`)
}

export function createProject(data) {
  return request.post('/projects', data)
}

export function deleteProject(id) {
  return request.delete(`/projects/${id}`)
}

export function fetchRdmpProjects(baseUrl) {
  return request.get('/rdmp/projects', {
    params: { rdmp_base_url: baseUrl },
  })
}

export async function fetchRdmpProjectStatsStream(baseUrl, onEvent) {
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), 300000)
  let resp
  try {
    resp = await fetch('/api/rdmp/project-stats', {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
      signal: controller.signal,
    })
  } catch (e) {
    clearTimeout(timeoutId)
    throw new Error(e.name === 'AbortError' ? '请求超时，请重试' : (e.message || '网络请求失败'))
  }
  clearTimeout(timeoutId)
  if (!resp.ok) {
    let msg = `请求失败 (${resp.status})`
    try {
      const j = await resp.json()
      if (j.message) msg = j.message
    } catch (_) { /* ignore */ }
    throw new Error(msg)
  }
  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const parts = buffer.split('\n\n')
      buffer = parts.pop() || ''
      for (const part of parts) {
        const line = part.split('\n').find((l) => l.startsWith('data: '))
        if (!line) continue
        try {
          const event = JSON.parse(line.slice(6))
          onEvent?.(event)
        } catch (_) { /* ignore */ }
      }
    }
    // 处理循环结束后 buffer 中残留的最后一个事件
    buffer += decoder.decode()
    if (buffer.trim()) {
      const parts = buffer.split('\n\n')
      for (const part of parts) {
        if (!part.trim()) continue
        const line = part.split('\n').find((l) => l.startsWith('data: '))
        if (!line) continue
        try {
          const event = JSON.parse(line.slice(6))
          onEvent?.(event)
        } catch (_) { /* ignore */ }
      }
    }
    // 响应结束时，最后一个 SSE 事件可能尚未在本轮读取中以空行分隔。
    // 不处理残留 buffer 会丢失最终 done/error 事件，使页面永久停留在解析中。
    buffer += decoder.decode()
    if (buffer.trim()) {
      for (const part of buffer.split('\n\n')) {
        if (!part.trim()) continue
        const line = part.split('\n').find((l) => l.startsWith('data: '))
        if (!line) continue
        try {
          const event = JSON.parse(line.slice(6))
          onEvent?.(event)
        } catch (_) { /* ignore */ }
      }
    }
    // 流结束时最后一个 SSE 事件不一定恰好以空行结尾；必须再处理缓冲区，
    // 否则服务端已经发出的 done 事件会被前端丢弃，界面会永久停在 100%。
    buffer += decoder.decode()
    if (buffer.trim()) {
      for (const part of buffer.split('\n\n')) {
        if (!part.trim()) continue
        const line = part.split('\n').find((l) => l.startsWith('data: '))
        if (!line) continue
        try {
          const event = JSON.parse(line.slice(6))
          onEvent?.(event)
        } catch (_) { /* ignore */ }
      }
    }
  } finally {
    try { reader.releaseLock() } catch (_) { /* ignore */ }
  }
}

export function fetchLatestRdmpProjectStats() {
  return request.get('/rdmp/project-stats/latest')
}

export function fetchRdmpVersions(projectId, baseUrl) {
  return request.get(`/rdmp/projects/${projectId}/versions`, {
    params: { rdmp_base_url: baseUrl },
  })
}

export function fetchRdmpSnapshots(versionId, baseUrl) {
  return request.get(`/rdmp/versions/${versionId}/snapshots`, {
    params: { rdmp_base_url: baseUrl },
  })
}

export function fetchProjectRdmpData(id) {
  return request.get(`/projects/${id}/rdmp-data`)
}

export function reinitProject(id) {
  return request.post(`/projects/${id}/reinit`)
}

export function fetchProjectDvpFiles(id) {
  return request.get(`/projects/${id}/dvp-files`)
}

export function deleteProjectDvpFile(id, filename) {
  return request.delete(`/projects/${id}/dvp-files/${encodeURIComponent(filename)}`)
}

export function downloadProjectDvpFile(id, filename) {
  const url = `/api/projects/${id}/dvp-files/${encodeURIComponent(filename)}/download`
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.rel = 'noopener'
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
}

function appendDvpSource(form, { file, projectId, dvpFilename }) {
  if (projectId) form.append('project_id', projectId)
  if (file) form.append('file', file)
  if (dvpFilename) form.append('dvp_filename', dvpFilename)
  return form
}

export function parseDvpFile({ file, projectId, dvpFilename }) {
  return request.post('/dvp/parse', appendDvpSource(new FormData(), { file, projectId, dvpFilename }), { timeout: 600000 })
}

/**
 * 解析 DVP 的 SSE 流。
 *
 * ``options.controller`` 由调用页面持有，因此可在用户终止时真正中断 fetch；
 * ``waitForResume`` 用于在两条 SSE 事件之间暂停读取，恢复后再继续处理。
 */
export async function parseDvpFileStream({ file, projectId, dvpFilename }, onEvent, options = {}) {
  const formData = new FormData()
  appendDvpSource(formData, { file, projectId, dvpFilename })
  const controller = options.controller || new AbortController()
  let timedOut = false
  const timeoutId = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, 600000)
  let resp
  try {
    resp = await fetch('/api/dvp/parse-stream', {
      method: 'POST',
      body: formData,
      signal: controller.signal,
    })
  } catch (e) {
    clearTimeout(timeoutId)
    throw new Error(e.name === 'AbortError'
      ? (timedOut ? '请求超时，请重试' : '解析已终止')
      : (e.message || '网络请求失败'))
  }
  clearTimeout(timeoutId)
  if (!resp.ok) {
    let msg = `请求失败 (${resp.status})`
    try {
      const j = await resp.json()
      if (j.message) msg = j.message
    } catch (_) { /* ignore */ }
    throw new Error(msg)
  }
  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  async function dispatchPart(part) {
    const line = part.split('\n').find((l) => l.startsWith('data: '))
    if (!line) return
    try {
      const event = JSON.parse(line.slice(6))
      await options.waitForResume?.()
      onEvent?.(event)
    } catch (_) { /* 忽略格式不完整的 SSE 片段 */ }
  }
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const parts = buffer.split('\n\n')
      buffer = parts.pop() || ''
      for (const part of parts) {
        await dispatchPart(part)
      }
    }
    // 服务端最后一个 done/error 事件不一定恰好以空行结束，流关闭后仍需处理。
    buffer += decoder.decode()
    for (const part of buffer.split('\n\n')) {
      if (part.trim()) await dispatchPart(part)
    }
  } finally {
    try { reader.releaseLock() } catch (_) { /* ignore */ }
  }
}

export function buildDvpRules({ file, projectId, dvpFilename }) {
  return request.post('/dvp/build', appendDvpSource(new FormData(), { file, projectId, dvpFilename }), { timeout: 600000 })
}

export async function buildDvpRulesStream({ file, projectId, dvpFilename }, onEvent, options = {}) {
  const formData = appendDvpSource(new FormData(), { file, projectId, dvpFilename })
  const resp = await fetch('/api/dvp/build-stream', { method: 'POST', body: formData, signal: options.controller?.signal })
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const parts = buffer.split('\n\n')
      buffer = parts.pop() || ''
      for (const part of parts) {
        const line = part.split('\n').find((l) => l.startsWith('data: '))
        if (!line) continue
        try { onEvent?.(JSON.parse(line.slice(6))) } catch (_) { /* ignore */ }
      }
    }
    buffer += decoder.decode()
    if (buffer.trim()) {
      for (const part of buffer.split('\n\n')) {
        if (!part.trim()) continue
        const line = part.split('\n').find((l) => l.startsWith('data: '))
        if (!line) continue
        try { onEvent?.(JSON.parse(line.slice(6))) } catch (_) { /* ignore */ }
      }
    }
  } finally {
    try { reader.releaseLock() } catch (_) { /* ignore */ }
  }
}

export function fetchBuildHistory(projectId) {
  return request.get('/dvp/history', { params: { project_id: projectId } })
}

export function fetchBuildDetail(id, projectId) {
  return request.get(`/dvp/history/${id}`, { params: { project_id: projectId } })
}

export function deleteBuildHistory(id, projectId) {
  return request.delete(`/dvp/history/${id}`, { params: { project_id: projectId } })
}

export function fetchPushHistory(projectId) {
  return request.get('/dvp/push-history', { params: { project_id: projectId } })
}

export function fetchPushHistoryDetail(id, projectId) {
  return request.get(`/dvp/push-history/${id}`, { params: { project_id: projectId } })
}

export function deletePushHistory(id, projectId) {
  return request.delete(`/dvp/push-history/${id}`, { params: { project_id: projectId } })
}

export function fetchRdmpConfig() {
  return request.get('/rdmp/config')
}

export function pushDvpToRdmp({ file, rdmpConfig, dryRun = false, localProjectId = null, dvpFilename = null, checkTypes = [] }) {
  const form = new FormData()
  if (file) form.append('file', file)
  if (dvpFilename) form.append('dvp_filename', dvpFilename)
  if (localProjectId) {
    form.append('local_project_id', localProjectId)
    form.append('project_id', localProjectId)
  } else {
    form.append('rdmp_base_url', rdmpConfig.baseUrl)
    form.append('rdmp_token', rdmpConfig.token)
    form.append('project_id', rdmpConfig.projectId)
    form.append('version_id', rdmpConfig.versionId)
    form.append('snapshot_id', rdmpConfig.snapshotId)
  }
  form.append('dry_run', dryRun ? 'true' : 'false')
  form.append('check_types', JSON.stringify(checkTypes || []))
  return request.post('/dvp/push', form)
}

export async function pushDvpToRdmpStream({ file, rdmpConfig, dryRun = false, localProjectId = null, dvpFilename = null, checkTypes = [] }, onEvent, options = {}) {
  const form = new FormData()
  if (file) form.append('file', file)
  if (dvpFilename) form.append('dvp_filename', dvpFilename)
  if (localProjectId) {
    form.append('local_project_id', localProjectId)
    form.append('project_id', localProjectId)
  } else {
    form.append('rdmp_base_url', rdmpConfig.baseUrl)
    form.append('rdmp_token', rdmpConfig.token)
    form.append('project_id', rdmpConfig.projectId)
    form.append('version_id', rdmpConfig.versionId)
    form.append('snapshot_id', rdmpConfig.snapshotId)
  }
  form.append('dry_run', dryRun ? 'true' : 'false')
  form.append('check_types', JSON.stringify(checkTypes || []))
  const resp = await fetch('/api/dvp/push-stream', { method: 'POST', body: form, signal: options.controller?.signal })
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const parts = buffer.split('\n\n')
      buffer = parts.pop() || ''
      for (const part of parts) {
        const line = part.split('\n').find((l) => l.startsWith('data: '))
        if (!line) continue
        try { onEvent?.(JSON.parse(line.slice(6))) } catch (_) { /* ignore */ }
      }
    }
    buffer += decoder.decode()
    if (buffer.trim()) {
      for (const part of buffer.split('\n\n')) {
        if (!part.trim()) continue
        const line = part.split('\n').find((l) => l.startsWith('data: '))
        if (!line) continue
        try { onEvent?.(JSON.parse(line.slice(6))) } catch (_) { /* ignore */ }
      }
    }
  } finally {
    try { reader.releaseLock() } catch (_) { /* ignore */ }
  }
}

export function fetchAdminConfig() {
  return request.get('/admin/agent-config')
}

export function saveAdminConfig(data) {
  return request.put('/admin/agent-config', data)
}

export function fetchAdminModels() {
  return request.get('/admin/models')
}

export function adminChat(data) {
  return request.post('/admin/chat', data)
}

export function fetchTokenStats() {
  return request.get('/admin/token-stats')
}

export function fetchAccountSettings() {
  return request.get('/settings/account')
}

export function saveAccountSettings(data) {
  return request.put('/settings/account', data)
}

export function fetchAccountToken(data) {
  return request.post('/settings/account/fetch-token', data)
}

export function fetchCaptcha(data) {
  return request.post('/settings/account/fetch-captcha', data)
}

export function manualLogin(data) {
  return request.post('/settings/account/manual-login', data)
}

export async function fetchAccountTokenStream(data, onEvent) {
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), 120000)
  let resp
  try {
    resp = await fetch('/api/settings/account/fetch-token-stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data || {}),
      signal: controller.signal,
    })
  } catch (e) {
    clearTimeout(timeoutId)
    throw new Error(e.name === 'AbortError' ? '请求超时，请重试' : (e.message || '网络请求失败'))
  }
  clearTimeout(timeoutId)
  if (!resp.ok) {
    let msg = `请求失败 (${resp.status})`
    try {
      const j = await resp.json()
      if (j.message) msg = j.message
    } catch (_) { /* ignore */ }
    throw new Error(msg)
  }
  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const parts = buffer.split('\n\n')
      buffer = parts.pop() || ''
      for (const part of parts) {
        const line = part.split('\n').find((l) => l.startsWith('data: '))
        if (!line) continue
        try {
          const event = JSON.parse(line.slice(6))
          onEvent?.(event)
        } catch (_) { /* ignore */ }
      }
    }
  } finally {
    try { reader.releaseLock() } catch (_) { /* ignore */ }
  }
}

export function fetchLlmConfigs() {
  return request.get('/settings/llm-configs')
}

export function createLlmConfig(data) {
  return request.post('/settings/llm-configs', data)
}

export function updateLlmConfig(id, data) {
  return request.put(`/settings/llm-configs/${id}`, data)
}

export function deleteLlmConfig(id) {
  return request.delete(`/settings/llm-configs/${id}`)
}

export function testLlmConnect(data) {
  return request.post('/settings/llm-configs/test-connect', data)
}
