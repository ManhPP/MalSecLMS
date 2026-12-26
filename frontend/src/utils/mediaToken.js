// Short-lived scoped media token helper.
// Avoids placing full-privilege 8h JWT access tokens in URL query strings,
// Nginx access logs, browser history, or Referer headers.

const MEDIA_TOKEN_KEY = 'malsec_media_token'
const MEDIA_TOKEN_EXP_KEY = 'malsec_media_token_exp'
let inflightPromise = null

export function clearMediaToken() {
  sessionStorage.removeItem(MEDIA_TOKEN_KEY)
  sessionStorage.removeItem(MEDIA_TOKEN_EXP_KEY)
}

export function getCachedMediaToken(minRemainingMs = 30_000) {
  const token = sessionStorage.getItem(MEDIA_TOKEN_KEY) || ''
  const exp = Number(sessionStorage.getItem(MEDIA_TOKEN_EXP_KEY) || '0')
  if (!token || !exp || Date.now() + minRemainingMs >= exp) {
    return ''
  }
  return token
}

export async function fetchMediaToken(forceRefresh = false) {
  if (!forceRefresh) {
    const cached = getCachedMediaToken(60_000)
    if (cached) return cached
  }
  const authToken = localStorage.getItem('malsec_token')
  if (!authToken) return ''

  if (inflightPromise) return inflightPromise

  inflightPromise = (async () => {
    try {
      const res = await fetch('/api/auth/media-token', {
        method: 'POST',
        headers: { Authorization: `Bearer ${authToken}` },
      })
      if (!res.ok) return ''
      const data = await res.json()
      const token = data.media_token || ''
      const expiresInSec = Number(data.expires_in || 600)
      if (token) {
        sessionStorage.setItem(MEDIA_TOKEN_KEY, token)
        sessionStorage.setItem(MEDIA_TOKEN_EXP_KEY, String(Date.now() + expiresInSec * 1000))
      }
      return token
    } catch {
      return ''
    } finally {
      inflightPromise = null
    }
  })()

  return inflightPromise
}

export function buildMediaFileUrl(filepath, { download = false, token = '' } = {}) {
  const t = token || getCachedMediaToken(0)
  const params = new URLSearchParams({ path: filepath })
  if (download) params.set('download', 'true')
  if (t) params.set('token', t)
  return `/api/submissions/file?${params.toString()}`
}
