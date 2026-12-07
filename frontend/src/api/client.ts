import axios from 'axios'
import { getSession, setToken } from '../features/auth/session'

// Both Vite and Nginx proxy this relative path to FastAPI.
export const api = axios.create({
  baseURL: '/api',
  timeout: 90_000,
  headers: { Accept: 'application/json' },
})

// Never send a token to the public authentication operations.

api.interceptors.request.use(config => {
  const token = getSession().token
  if (token && config.url !== '/auth/login' && config.url !== '/auth/register') {
    config.headers.set('Authorization', `Bearer ${token}`)
  }
  return config
})

api.interceptors.response.use(response => response, (error: unknown) => {
  if (axios.isAxiosError(error) && error.response?.status === 401) {
    const token = getSession().token
    // A late response from a previous session must not log out a new user.
    if (token && error.config?.headers?.get('Authorization') === `Bearer ${token}`) {
      setToken(null)
    }
  }
  return Promise.reject(error)
})
