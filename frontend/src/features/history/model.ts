export const PAGE_SIZE = 20
export function pageParams(page: number) { return { limit: PAGE_SIZE + 1, offset: Math.max(0, page) * PAGE_SIZE } }
export function pageRows<T>(items: T[]) { return { rows: items.slice(0, PAGE_SIZE), hasNext: items.length > PAGE_SIZE } }
export function formatDate(date: string) {
  const value = new Date(date)
  return Number.isNaN(value.getTime()) ? '—' : value.toLocaleString('ru-RU', { dateStyle: 'medium', timeStyle: 'short' })
}
