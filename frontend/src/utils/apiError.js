export function isApiSuccess(res) {
  if (res == null || typeof res !== 'object') return false
  const code = Number(res.code)
  return !Number.isNaN(code) && code === 0
}

/** 从 axios / 后端响应中提取可读错误信息 */
export function extractApiError(err, fallback = '操作失败') {
  if (err == null) return fallback
  if (typeof err === 'string') {
    const text = err.trim()
    return text || fallback
  }

  if (err instanceof Error && typeof err.message === 'string' && err.message.trim()) {
    return err.message.trim()
  }

  if (typeof err === 'object') {
    if (isApiSuccess(err)) return fallback

    const direct = err.message ?? err.msg ?? err.error
    if (typeof direct === 'string' && direct.trim()) return direct.trim()

    const data = err.response?.data ?? err.raw ?? err.data
    if (typeof data === 'string' && data.trim()) {
      return data.trim().slice(0, 800)
    }
    if (data && typeof data === 'object') {
      if (isApiSuccess(data)) return fallback
      const nested = data.message ?? data.msg ?? data.error
      if (typeof nested === 'string' && nested.trim()) return nested.trim()
    }

    const code = Number(err.code ?? err.apiCode ?? data?.code)
    if (!Number.isNaN(code) && code !== 0) {
      const status = err.response?.status ?? err.apiStatus
      if (status) return `${fallback}（HTTP ${status}，code ${code}）`
      return `${fallback}（code ${code}）`
    }
  }

  return fallback
}

/** 失败时附加展示的技术细节（仅 HTTP 状态与后端 message，不 dump 业务 data） */
export function apiErrorDetail(err) {
  if (err == null) return ''
  const parts = []

  const status = err.response?.status ?? err.apiStatus
  const raw = err.raw ?? err.response?.data
  const code = Number(err.code ?? err.apiCode ?? raw?.code)

  if (status) parts.push(`HTTP ${status}`)
  if (!Number.isNaN(code) && code !== 0) parts.push(`业务码 ${code}`)

  const detail = raw?.message ?? raw?.msg ?? raw?.error
  if (typeof detail === 'string' && detail.trim() && detail.trim() !== extractApiError(err, '')) {
    parts.push(detail.trim())
  }

  return parts.join(' · ')
}
