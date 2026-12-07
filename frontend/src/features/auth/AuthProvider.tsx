import { createContext, useContext, useEffect, useSyncExternalStore, type ReactNode } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { getMe, login, type Credentials, type User } from '../../api/auth'
import { getSession, setToken, subscribeSession } from './session'

type AuthState = {
  status: 'guest' | 'loading' | 'authenticated' | 'error'
  user: User | null
  signIn: (data: Credentials) => Promise<void>
  signOut: () => void
  retry: () => void
}
const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const session = useSyncExternalStore(subscribeSession, getSession, getSession)
  const queryClient = useQueryClient()
  const me = useQuery({
    queryKey: ['auth', 'me', session.generation],
    queryFn: ({ signal }) => getMe(signal),
    enabled: !!session.token,
    retry: false,
    staleTime: 0,
  })

  useEffect(() => {
    // Discard private data of the previous account, but retain public health data.
    queryClient.removeQueries({ predicate: query => query.queryKey[0] !== 'health' &&
      !(query.queryKey[0] === 'auth' && query.queryKey[2] === session.generation) })
  }, [session.generation, queryClient])

  const status: AuthState['status'] = !session.token ? 'guest' : me.isError ? 'error' : me.data ? 'authenticated' : 'loading'
  return <AuthContext.Provider value={{
    status, user: status === 'authenticated' ? me.data ?? null : null,
    signIn: async data => { setToken(await login(data)) },
    signOut: () => setToken(null), retry: () => { void me.refetch() },
  }}>{children}</AuthContext.Provider>
}
export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) throw new Error('AuthProvider is missing')
  return context
}
