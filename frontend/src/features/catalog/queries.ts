import { useQuery } from '@tanstack/react-query'
import { catalogApi, type Characteristic } from '../../api/catalog'
import { useAuth } from '../auth/AuthProvider'

export function useCatalogData(admin = false) {
  const { user } = useAuth()
  const dbms = useQuery({ queryKey: ['catalog', user?.id, 'dbms', admin], queryFn: ({signal}) => catalogApi.dbms(signal, admin ? undefined : true), refetchOnMount: 'always' })
  const criteria = useQuery({ queryKey: ['catalog', user?.id, 'criteria'], queryFn: ({signal}) => catalogApi.criteria(signal), refetchOnMount: 'always' })
  return { dbms, criteria }
}
export function useAllValues(ids: string[], enabled: boolean) {
  const { user } = useAuth()
  return useQuery({ queryKey: ['catalog', user?.id, 'matrix', ids], enabled, queryFn: async ({signal}) => {
    const result: Characteristic[] = []
    // Small batches avoid opening an unbounded number of simultaneous requests.
    for (let i=0; i<ids.length; i+=5) result.push(...(await Promise.all(ids.slice(i,i+5).map(id => catalogApi.values(id,signal)))).flat())
    return result
  }, refetchOnMount: 'always' })
}
