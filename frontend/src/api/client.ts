import axios from 'axios'

// Both Vite and Nginx proxy this relative path to FastAPI.
export const api = axios.create({
  baseURL: '/api',
  timeout: 90_000,
  headers: { Accept: 'application/json' },
})
