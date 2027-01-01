import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

// Nilai timestamp tanpa zona (data lama) dianggap UTC.
export function parseUtcTimestamp(value: string): Date {
  const hasZone = /(Z|[+-]\d{2}:?\d{2})$/i.test(value)
  const isDateTime = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(value)
  return new Date(isDateTime && !hasZone ? `${value.replace(' ', 'T')}Z` : value)
}

export function formatDate(dateStr: string | null | undefined): string {
  if (!dateStr) return '-'
  try {
    return new Intl.DateTimeFormat('id-ID', {
      day: '2-digit',
      month: 'long',
      year: 'numeric',
    }).format(parseUtcTimestamp(dateStr))
  } catch {
    return dateStr
  }
}

export function getSAKeyStatus(key: {
  is_active?: boolean | null
  expire_at?: string | null
}): {
  label: 'Aktif' | 'Nonaktif' | 'Kedaluwarsa'
  variant: 'success' | 'secondary' | 'destructive'
} {
  if (!key.is_active) return { label: 'Nonaktif', variant: 'secondary' }
  if (key.expire_at) {
    const expire = parseUtcTimestamp(key.expire_at).getTime()
    if (!Number.isNaN(expire) && expire <= Date.now()) {
      return { label: 'Kedaluwarsa', variant: 'destructive' }
    }
  }
  return { label: 'Aktif', variant: 'success' }
}
