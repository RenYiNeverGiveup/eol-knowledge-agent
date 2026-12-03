/**
 * HTTP 客户端：使用 axios，baseURL="" 通过 Vite proxy / FastAPI 静态托管调用
 */
import axios from 'axios'

const client = axios.create({
  baseURL: '',
  timeout: 60000,
  headers: {
    'Content-Type': 'application/json'
  }
})

// 响应拦截：统一处理错误
client.interceptors.response.use(
  (resp) => resp,
  (err) => {
    if (err.response) {
      console.error('[API] HTTP error', err.response.status, err.response.data)
    } else if (err.request) {
      console.error('[API] network error', err.message)
    }
    return Promise.reject(err)
  }
)

export default client