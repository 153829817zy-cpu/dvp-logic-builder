const BEIJING_FORMATTED = /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/

function parseDate(value) {
  if (value instanceof Date) return value
  if (typeof value === 'number') return new Date(value)
  const text = String(value).trim()
  if (!text) return null
  if (BEIJING_FORMATTED.test(text)) return null
  if (/^\d{4}-\d{2}-\d{2}T/.test(text) && !/[zZ+]/.test(text.slice(10))) {
    return new Date(`${text}Z`)
  }
  return new Date(text)
}

/**
 * 格式化为北京时间：2026-06-12 09:58
 */
export function formatBeijingTime(value) {
  if (!value) return ''
  const text = String(value).trim()
  if (BEIJING_FORMATTED.test(text)) return text
  const date = parseDate(value)
  if (!date || Number.isNaN(date.getTime())) return text
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('en-CA', {
      timeZone: 'Asia/Shanghai',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    })
      .formatToParts(date)
      .map((part) => [part.type, part.value]),
  )
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`
}

/** 当前北京时间 */
export function formatBeijingTimeNow() {
  return formatBeijingTime(new Date())
}
