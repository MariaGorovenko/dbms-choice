import type { HistoryItem } from '../../api/ecology'

export function percent(part: number | null | undefined, total: number): number | null {
  return part == null || !total ? null : 100 * part / total
}
export function scorePercent(score: number | null, count: number): number | null {
  return !count || score == null ? null : 100 * score
}
export function historyPoints(history: HistoryItem[]) {
  return [...history].sort((a,b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime() || a.id.localeCompare(b.id))
    .map(item => ({
      id: item.id, time: new Date(item.created_at).getTime(), stale_days: item.stale_days,
      ecology: item.total_size_bytes ? scorePercent(item.ecology_score, item.assets_found) : null,
      quality: scorePercent(item.quality_score, item.assets_found),
      volume: item.total_size_bytes, potential: item.potential_optimization_bytes,
    }))
}
