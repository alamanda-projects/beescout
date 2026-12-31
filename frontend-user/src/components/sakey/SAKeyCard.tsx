'use client'

import { useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { createSAKey, getSAKeys, revokeSAKey } from '@/lib/api/auth'
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Key, Plus, Copy, CheckCircle2, AlertCircle } from 'lucide-react'
import { formatDate, getSAKeyStatus, parseUtcTimestamp } from '@/lib/utils'
import { toast } from 'sonner'
import type { SAKey } from '@/types/user'

const ALLOWED_ROLES = ['developer', 'admin', 'root']

const ACCESS_OPTIONS = [
  {
    value: 'contracts',
    label: 'Baca kontrak saja',
    description:
      'Aplikasi lain bisa melihat daftar dan isi kontrak, tetapi tidak bisa mengubah apa pun.',
    scopes: ['contracts:read'],
  },
  {
    value: 'users',
    label: 'Mengenali user saja',
    description:
      'Aplikasi lain bisa menanyakan nama, peran, dan domain user yang login ke BeeScout. Tidak bisa melihat kontrak.',
    scopes: ['users:verify'],
  },
  {
    value: 'both',
    label: 'Baca kontrak dan mengenali user',
    description: 'Gabungan dua pilihan di atas.',
    scopes: ['contracts:read', 'users:verify'],
  },
  {
    value: 'full',
    label: 'Akses penuh',
    description:
      'Bisa melakukan hampir semua hal yang bisa Anda lakukan, termasuk mengubah kontrak. Pilih hanya bila benar-benar perlu.',
    scopes: [] as string[],
  },
] as const

type AccessValue = (typeof ACCESS_OPTIONS)[number]['value']

const SCOPE_LABELS: Record<string, string> = {
  'contracts:read': 'Baca kontrak',
  'users:verify': 'Mengenali user',
}

function normalizeScopes(scopes?: string[] | null): string[] {
  return Array.from(new Set(scopes ?? [])).sort()
}

function sameScopes(a?: string[] | null, b?: string[] | null): boolean {
  const left = normalizeScopes(a)
  const right = normalizeScopes(b)
  return left.length === right.length && left.every((value, index) => value === right[index])
}

function formatAccess(scopes?: string[] | null): string {
  if (!scopes || scopes.length === 0) return 'Akses penuh'
  const unique = Array.from(new Set(scopes))
  if (
    unique.length === 2 &&
    unique.includes('contracts:read') &&
    unique.includes('users:verify')
  ) {
    return 'Baca kontrak, mengenali user'
  }
  return unique.map((scope) => SCOPE_LABELS[scope] ?? scope).join(', ')
}

const STATUS_ORDER: Record<string, number> = {
  Aktif: 0,
  Kedaluwarsa: 1,
  Nonaktif: 2,
}

function generatedTime(key: SAKey): number {
  if (!key.generated_at) return Number.NEGATIVE_INFINITY
  const time = parseUtcTimestamp(key.generated_at).getTime()
  return Number.isNaN(time) ? Number.NEGATIVE_INFINITY : time
}

function sortSAKeys(keys: SAKey[]): SAKey[] {
  return [...keys].sort((a, b) => {
    const statusDiff =
      (STATUS_ORDER[getSAKeyStatus(a).label] ?? 3) - (STATUS_ORDER[getSAKeyStatus(b).label] ?? 3)
    if (statusDiff !== 0) return statusDiff
    const timeA = generatedTime(a)
    const timeB = generatedTime(b)
    if (timeA === timeB) return 0
    if (timeA === Number.NEGATIVE_INFINITY) return 1
    if (timeB === Number.NEGATIVE_INFINITY) return -1
    return timeB - timeA
  })
}

function errorDetail(err: unknown, fallback: string): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail
  if (Array.isArray(detail)) {
    const message = detail
      .map((item) => {
        if (typeof item === 'string') return item
        const entry = item as { msg?: string }
        return entry?.msg ?? JSON.stringify(item)
      })
      .join('; ')
    if (message) return message
  }
  return fallback
}

export function SAKeyCard({ role }: { role?: string }) {
  const canManage = ALLOWED_ROLES.includes(role ?? '')
  const isAdminRole = role === 'admin' || role === 'root'

  const [newKey, setNewKey] = useState<{
    client_id: string
    private_key: string
    mismatch?: boolean
  } | null>(null)
  const [isGenerating, setIsGenerating] = useState(false)
  const [copied, setCopied] = useState(false)
  const [showPanel, setShowPanel] = useState(false)
  const [access, setAccess] = useState<AccessValue>('contracts')
  const [confirmingId, setConfirmingId] = useState<string | null>(null)
  const [revokingId, setRevokingId] = useState<string | null>(null)
  const generatingRef = useRef(false)
  const revokingRef = useRef(false)

  const { data: saData, refetch: refetchKeys } = useQuery({
    queryKey: ['sakeys'],
    queryFn: getSAKeys,
    enabled: canManage,
  })

  if (!canManage) return null

  const sortedKeys = saData?.sakeys ? sortSAKeys(saData.sakeys) : []

  const resetPanel = () => {
    setShowPanel(false)
    setAccess('contracts')
  }

  const handleCreate = async () => {
    if (generatingRef.current || newKey) return
    generatingRef.current = true
    setIsGenerating(true)
    const option = ACCESS_OPTIONS.find((item) => item.value === access) ?? ACCESS_OPTIONS[0]
    const requested = [...option.scopes]
    try {
      const created = await createSAKey(requested)
      const mismatch = !sameScopes(created?.scopes, requested)
      setNewKey({
        client_id: created.client_id,
        private_key: created.private_key,
        mismatch,
      })
      resetPanel()
      refetchKeys()
      toast.success('Service account key berhasil dibuat!')
      if (mismatch) {
        toast.warning(
          'Akses key tidak sesuai dengan yang diminta. Sebaiknya cabut key ini lalu buat ulang.'
        )
      }
    } catch {
      toast.error('Gagal membuat service account key.')
    } finally {
      generatingRef.current = false
      setIsGenerating(false)
    }
  }

  const handleRevoke = async (key: SAKey) => {
    if (revokingRef.current) return
    revokingRef.current = true
    setRevokingId(key.client_id)
    try {
      await revokeSAKey(key.client_id)
      toast.success('Key dicabut.')
      if (newKey?.client_id === key.client_id) setNewKey(null)
      setConfirmingId(null)
      await refetchKeys()
    } catch (err) {
      toast.error(
        errorDetail(err, 'Gagal mencabut key. Key masih aktif, coba lagi.')
      )
    } finally {
      revokingRef.current = false
      setRevokingId(null)
    }
  }

  const copyToClipboard = async (text: string) => {
    try {
      if (!navigator.clipboard?.writeText) throw new Error('clipboard unavailable')
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
      toast.success('Disalin ke clipboard')
    } catch {
      toast.error('Tidak bisa menyalin otomatis. Pilih teksnya lalu salin manual.')
    }
  }

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="text-base flex items-center gap-2">
              <Key size={16} />
              Service Account Key
            </CardTitle>
            <CardDescription className="mt-1">
              Digunakan untuk akses otomatis antar sistem (machine-to-machine)
            </CardDescription>
          </div>
          {!showPanel && (
            <Button
              type="button"
              size="sm"
              onClick={() => setShowPanel(true)}
              disabled={isGenerating || !!newKey}
            >
              <Plus size={15} className="mr-1" />
              {isGenerating ? 'Membuat...' : 'Buat Key Baru'}
            </Button>
          )}
        </div>
      </CardHeader>
      <CardContent className="pt-0 space-y-4">
        {showPanel && (
          <div className="rounded-lg border p-4 space-y-3">
            <h4 className="text-sm font-medium">Key ini boleh dipakai untuk apa?</h4>
            <div className="space-y-2">
              {ACCESS_OPTIONS.map((option) => {
                const inputId = `sakey-access-${option.value}`
                const selected = access === option.value
                return (
                  <label
                    key={option.value}
                    htmlFor={inputId}
                    className={`flex cursor-pointer items-start gap-3 rounded-md border p-3 ${
                      selected ? 'border-indigo-500 bg-indigo-50' : 'bg-white'
                    }`}
                  >
                    <input
                      type="radio"
                      id={inputId}
                      name="sakey-access"
                      value={option.value}
                      checked={selected}
                      onChange={() => setAccess(option.value)}
                      className="mt-1 h-4 w-4 shrink-0 cursor-pointer accent-indigo-600"
                    />
                    <span className="min-w-0">
                      <span className="block text-sm font-medium">{option.label}</span>
                      <span className="mt-0.5 block text-xs text-muted-foreground">
                        {option.description}
                      </span>
                    </span>
                  </label>
                )
              })}
            </div>
            <p className="text-xs text-muted-foreground">
              {isAdminRole
                ? 'Key buatan Anda bisa menjangkau semua kontrak.'
                : 'Key buatan Anda hanya menjangkau kontrak Anda dan tim Anda.'}
            </p>
            <div className="flex flex-wrap justify-end gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={resetPanel}
                disabled={isGenerating}
              >
                Batal
              </Button>
              <Button type="button" size="sm" onClick={handleCreate} disabled={isGenerating}>
                {isGenerating ? 'Membuat...' : 'Buat Key'}
              </Button>
            </div>
          </div>
        )}

        {newKey && (
          <div className="p-4 bg-amber-50 border border-amber-200 rounded-lg">
            <div className="flex items-start gap-2 mb-3">
              <AlertCircle size={16} className="text-amber-600 shrink-0 mt-0.5" />
              <p className="text-sm text-amber-800 font-medium">
                Simpan private key ini sekarang — tidak akan ditampilkan lagi!
              </p>
            </div>
            {newKey.mismatch && (
              <div className="mb-3 rounded border border-red-200 bg-red-50 p-3 text-sm text-red-700">
                Akses key tidak sesuai dengan yang diminta. Sebaiknya cabut key ini lalu buat
                ulang.
              </div>
            )}
            <div className="space-y-2 text-sm">
              <div className="flex items-center justify-between bg-white rounded border px-3 py-2">
                <div>
                  <span className="text-xs text-muted-foreground block">Client ID</span>
                  <code className="text-slate-800">{newKey.client_id}</code>
                </div>
              </div>
              <div className="flex items-center justify-between bg-white rounded border px-3 py-2">
                <div className="flex-1 min-w-0 mr-2">
                  <span className="text-xs text-muted-foreground block">Private Key</span>
                  <code className="text-slate-800 text-xs break-all">{newKey.private_key}</code>
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="shrink-0 h-8 w-8"
                  onClick={() => copyToClipboard(newKey.private_key)}
                >
                  {copied ? (
                    <CheckCircle2 size={15} className="text-emerald-500" />
                  ) : (
                    <Copy size={15} />
                  )}
                </Button>
              </div>
            </div>
            <div className="mt-3 flex justify-end">
              <Button type="button" size="sm" variant="outline" onClick={() => setNewKey(null)}>
                Sudah saya simpan
              </Button>
            </div>
          </div>
        )}

        {sortedKeys.length > 0 ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Client ID</TableHead>
                <TableHead>Dibuat</TableHead>
                <TableHead>Kedaluwarsa</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Akses</TableHead>
                <TableHead>Aksi</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {sortedKeys.map((key: SAKey) => {
                const status = getSAKeyStatus(key)
                if (confirmingId === key.client_id) {
                  return (
                    <TableRow key={key.client_id}>
                      <TableCell colSpan={6} className="p-0 whitespace-normal">
                        <div className="sticky left-0 max-w-[80vw] p-4 space-y-3">
                          <p className="text-sm">
                            Cabut key{' '}
                            <code className="text-xs bg-slate-100 px-1.5 py-0.5 rounded">
                              {key.client_id}
                            </code>
                            ? Aplikasi yang memakainya langsung berhenti, dan tidak bisa
                            dibatalkan.
                          </p>
                          <div className="flex flex-wrap gap-2">
                            <Button
                              type="button"
                              size="sm"
                              variant="destructive"
                              onClick={() => handleRevoke(key)}
                              disabled={revokingId === key.client_id}
                            >
                              {revokingId === key.client_id ? 'Mencabut...' : 'Ya, cabut'}
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              onClick={() => setConfirmingId(null)}
                              disabled={revokingId === key.client_id}
                            >
                              Batal
                            </Button>
                          </div>
                        </div>
                      </TableCell>
                    </TableRow>
                  )
                }
                return (
                  <TableRow key={key.client_id}>
                    <TableCell>
                      <code className="text-xs bg-slate-100 px-1.5 py-0.5 rounded">
                        {key.client_id}
                      </code>
                    </TableCell>
                    <TableCell className="text-sm text-muted-foreground whitespace-nowrap">
                      {formatDate(key.generated_at)}
                    </TableCell>
                    <TableCell className="text-sm text-muted-foreground whitespace-nowrap">
                      {formatDate(key.expire_at)}
                    </TableCell>
                    <TableCell>
                      <Badge variant={status.variant}>{status.label}</Badge>
                    </TableCell>
                    <TableCell className="text-sm text-muted-foreground">
                      {formatAccess(key.scopes)}
                    </TableCell>
                    <TableCell>
                      {status.label === 'Aktif' && (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => setConfirmingId(key.client_id)}
                          disabled={revokingId !== null}
                        >
                          Cabut
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        ) : (
          <p className="text-sm text-muted-foreground text-center py-4">
            Belum ada service account key.
          </p>
        )}
      </CardContent>
    </Card>
  )
}
