import { request } from './request'

// 问题上报 / 反馈 相关接口

// 提交反馈（支持 multipart：包含截图 screenshots 文件列表）
export function submitFeedback(payload) {
  // payload: { title, type, severity, description, steps, environment, contact, source_page, screenshots?: File[] }
  const form = new FormData()
  form.append('title', payload.title || '')
  form.append('type', payload.type || 'bug')
  form.append('severity', payload.severity || 'medium')
  form.append('description', payload.description || '')
  form.append('steps', payload.steps || '')
  form.append('environment', payload.environment || '')
  form.append('contact', payload.contact || '')
  form.append('source_page', payload.source_page || '')
  if (payload.screenshots && payload.screenshots.length) {
    for (const file of payload.screenshots) {
      form.append('screenshots', file)
    }
  }
  return request.post('/feedback', form, { timeout: 120000 })
}

// 列表（type / status / keyword / page / size 过滤）
export function fetchFeedbackList(params = {}) {
  return request.get('/feedback', { params })
}

// 详情
export function fetchFeedbackDetail(id) {
  return request.get(`/feedback/${id}`)
}

// 更新状态 / 处理说明（维护侧）
export function updateFeedback(id, data) {
  return request.put(`/feedback/${id}`, data)
}

// 删除
export function deleteFeedback(id) {
  return request.delete(`/feedback/${id}`)
}
