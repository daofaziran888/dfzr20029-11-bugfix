/** 统一请求封装：拼后端地址、抛网络错误、给页脚留一句可读的说明。 */
const API_BASE = import.meta.env.VITE_API_BASE ?? ''

export function request(path: string, init?: RequestInit): Promise<Response> {
  const url = path.startsWith('http') ? path : `${API_BASE}${path}`
  // 合并默认 JSON 头与调用方自定义头（如幂等令牌），避免 init.headers 整体覆盖。
  const headers = new Headers({ 'Content-Type': 'application/json' })
  new Headers(init?.headers).forEach((value, key) => headers.set(key, value))
  return fetch(url, {
    ...init,
    headers,
  }).catch((error: unknown) => {
    const detail = error instanceof Error ? error.message : '请求未送达'
    // 断网、请求被拦截、响应在途中丢失都会走到这里；上层据此进入恢复核对。
    throw new Error(`接口请求失败：${detail}`)
  })
}

export async function fetchJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) {
    throw new Error(`接口返回 ${response.status}，数据未更新`)
  }
  return (await response.json()) as T
}
