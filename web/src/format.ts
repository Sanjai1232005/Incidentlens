export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return '–'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toISOString().replace('T', ' ').slice(0, 19) + ' UTC'
}

export function fmtCost(usd: number | null | undefined): string {
  if (usd == null) return '–'
  return `$${usd.toFixed(4)}`
}

export function minutesBetween(a?: string, b?: string): number | null {
  if (!a || !b) return null
  return Math.round((new Date(b).getTime() - new Date(a).getTime()) / 60000)
}

export const STATUS_LABELS: Record<string, string> = {
  running: 'Running',
  awaiting_approval: 'Awaiting approval',
  executing: 'Executing',
  completed: 'Completed',
  rejected: 'Rejected',
  failed: 'Failed',
}
