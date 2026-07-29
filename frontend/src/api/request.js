import axios from 'axios'
import { extractApiError } from '../utils/apiError'

export const request = axios.create({
  baseURL: '/api',
  timeout: 120000,
})

function normalizeBody(data) {
  if (typeof data === 'string') {
    try {
      return JSON.parse(data)
    } catch {
      return data
    }
  }
  return data
}

function isErrorCode(code) {
  const n = Number(code)
  return !Number.isNaN(n) && n !== 0
}

function wrapApiError(err, fallback = '网络请求失败') {
  const status = err?.response?.status
  const data = normalizeBody(err?.response?.data)
  const wrapped = new Error(extractApiError(data || err, fallback))
  wrapped.apiStatus = status
  wrapped.apiCode = data?.code
  wrapped.raw = data || err
  if (err?.response) wrapped.response = err.response
  return wrapped
}

request.interceptors.response.use(
  (res) => {
    const body = normalizeBody(res.data)
    if (body && typeof body === 'object' && 'code' in body && isErrorCode(body.code)) {
      const wrapped = new Error(extractApiError(body, '请求失败'))
      wrapped.apiStatus = res.status
      wrapped.apiCode = body.code
      wrapped.raw = body
      return Promise.reject(wrapped)
    }
    return body
  },
  (err) => Promise.reject(wrapApiError(err)),
)
