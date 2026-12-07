const STORAGE_KEY = 'dbms-choice.access-token'

function readToken(): string | null {
  try { return sessionStorage.getItem(STORAGE_KEY) || null } catch { return null }
}

type Session = { token: string | null; generation: number }
let session: Session = { token: readToken(), generation: 0 }
const listeners = new Set<() => void>()

export function getSession(): Session { return session }
export function subscribeSession(listener: () => void) {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}
export function setToken(token: string | null) {
  if (session.token === token) return
  session = { token, generation: session.generation + 1 }
  try {
    if (token) sessionStorage.setItem(STORAGE_KEY, token)
    else sessionStorage.removeItem(STORAGE_KEY)
  } catch { /* Memory-only session when storage is unavailable. */ }
  listeners.forEach(listener => listener())
}
