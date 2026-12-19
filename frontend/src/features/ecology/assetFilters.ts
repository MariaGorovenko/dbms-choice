import type { Asset } from '../../api/inventory'

export function matchesMetadata(row: Asset, minimum: number | null, accessBefore: string) {
  if (minimum != null && row.size_bytes < minimum) return false
  if (accessBefore && (!row.accessed_at_source || !(Date.parse(row.accessed_at_source) < Date.parse(accessBefore + 'T00:00:00Z')))) return false
  return true
}
