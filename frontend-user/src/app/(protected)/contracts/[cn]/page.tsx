'use client'

import { useParams, useRouter } from 'next/navigation'
import { contractNumberFromParam, contractPath } from '@/lib/contract-url'
import { useQuery } from '@tanstack/react-query'
import { getContractByNumber, exportContractOdcs } from '@/lib/api/contracts'
import { getMe } from '@/lib/api/auth'
import { ImportYamlButton } from '@/components/quality/ImportYamlModal'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Separator } from '@/components/ui/separator'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { ArrowLeft, CheckCircle2, XCircle, Pencil, Download } from 'lucide-react'
import { toast } from 'sonner'
import Link from 'next/link'
import { formatDate } from '@/lib/utils'
import { canEditContract } from '@/lib/permissions'
import type { ModelColumn, Stakeholder, Consumer, ColumnSemantic } from '@/types/contract'
import { getStakeholderRoleLabel } from '@/types/contract'
import * as jsYaml from 'js-yaml'

function BoolCell({ value }: { value?: boolean }) {
  return value ? (
    <CheckCircle2 size={15} className="text-emerald-500" />
  ) : (
    <XCircle size={15} className="text-slate-300" />
  )
}

/**
 * Makna bisnis kolom (#162 / ADR-0009). `entity` + `concept` ditampilkan
 * sebagai satu identitas (Customer.Identifier) karena itulah bentuk yang
 * dipakai untuk mencocokkan kolom lintas kontrak.
 */
function SemanticCell({ semantic }: { semantic?: ColumnSemantic }) {
  const identity = [semantic?.entity, semantic?.concept].filter(Boolean).join('.')
  if (!identity && !semantic?.classification) {
    return <span className="text-xs text-muted-foreground">-</span>
  }
  return (
    <div className="space-y-1">
      {identity && (
        <div className="flex items-center gap-1">
          <code className="text-xs font-mono text-slate-700">{identity}</code>
          {semantic?.canonical && (
            <Badge variant="secondary" className="text-[10px] font-normal">acuan</Badge>
          )}
        </div>
      )}
      {semantic?.classification && (
        <Badge variant="outline" className="text-[10px] font-normal">{semantic.classification}</Badge>
      )}
      {semantic?.glossary && (
        <p className="text-[10px] text-muted-foreground font-mono">{semantic.glossary}</p>
      )}
    </div>
  )
}

function InfoRow({ label, value }: { label: string; value?: string | null }) {
  return (
    <div className="flex gap-3">
      <span className="text-sm text-muted-foreground w-36 shrink-0">{label}</span>
      <span className="text-sm text-slate-900 flex-1">{value ?? '-'}</span>
    </div>
  )
}

export default function ContractDetailPage() {
  const params = useParams<{ cn: string }>()
  const cn = contractNumberFromParam(params.cn)
  const router = useRouter()

  const { data: user } = useQuery({ queryKey: ['me'], queryFn: getMe })
  const { data: contract, isLoading, isError } = useQuery({
    queryKey: ['contract', cn],
    queryFn: () => getContractByNumber(cn),
    enabled: !!cn,
  })

  if (isLoading) {
    return (
      <div className="space-y-5 max-w-4xl">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    )
  }

  if (isError || !contract) {
    return (
      <div className="text-center py-16 text-muted-foreground">
        <p className="text-lg font-medium text-slate-700">Kontrak tidak ditemukan</p>
        <p className="text-sm mt-1">Nomor kontrak: <code>{cn}</code></p>
        <Button variant="outline" className="mt-4" onClick={() => router.back()}>
          Kembali
        </Button>
      </div>
    )
  }

  const { metadata, model, ports, examples } = contract

  return (
    <div className="space-y-5 max-w-4xl">
      {/* Back + Title */}
      <div>
        <Button variant="ghost" size="sm" onClick={() => router.back()} className="mb-2 -ml-2 text-muted-foreground">
          <ArrowLeft size={15} className="mr-1" /> Kembali
        </Button>
        <div className="flex items-start justify-between gap-4 flex-wrap">
          <div>
            <h2 className="text-xl font-semibold text-slate-900">{metadata?.name}</h2>
            <p className="text-sm text-muted-foreground mt-1">
              <code className="bg-slate-100 px-1.5 py-0.5 rounded text-xs">{contract.contract_number}</code>
              {' · '}Versi {metadata?.version}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Badge variant="secondary" className="capitalize text-sm px-3 py-1">{metadata?.type ?? '-'}</Badge>
            <ImportYamlButton context="detail" contractNumber={cn} userRole={user?.group_access as any} />
            {canEditContract(user, contract) && (
              <Button asChild size="sm" variant="outline">
                <Link href={contractPath(cn, '/edit')}><Pencil size={14} className="mr-1.5" />Edit</Link>
              </Button>
            )}
          </div>
        </div>
      </div>

      <Tabs defaultValue="metadata">
        <TabsList className="w-full sm:w-auto">
          <TabsTrigger value="metadata">Informasi</TabsTrigger>
          <TabsTrigger value="model">Struktur Data ({model?.length ?? 0})</TabsTrigger>
          <TabsTrigger value="ports">Koneksi ({ports?.length ?? 0})</TabsTrigger>
          <TabsTrigger value="examples">Contoh Data</TabsTrigger>
          <TabsTrigger value="raw">YAML</TabsTrigger>
        </TabsList>

        {/* ── Metadata tab ─────────────────────────────────────────── */}
        <TabsContent value="metadata">
          <div className="space-y-4">
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base">Informasi Dasar</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <InfoRow label="Nama Kontrak" value={metadata?.name} />
                <InfoRow label="Pemilik" value={metadata?.owner} />
                <InfoRow label="Tipe" value={metadata?.type} />
                <InfoRow label="Versi" value={metadata?.version} />
                <InfoRow label="Standar Versi" value={contract.standard_version} />
                <InfoRow label="Mode Konsumsi" value={metadata?.consumption_mode} />
                <InfoRow label="Tanggal Mulai Berlaku" value={(metadata as any)?.effective_date ?? (metadata?.sla as any)?.effective_date} />
                <InfoRow label="Tanggal Berakhir" value={(metadata as any)?.expiry_date ?? (metadata?.sla as any)?.end_of_contract} />
                {metadata?.description?.purpose && (
                  <>
                    <Separator />
                    <div>
                      <p className="text-sm text-muted-foreground mb-1">Tujuan</p>
                      <p className="text-sm text-slate-900">{metadata.description.purpose}</p>
                    </div>
                  </>
                )}
                {metadata?.description?.usage && (
                  <div>
                    <p className="text-sm text-muted-foreground mb-1">Cara Penggunaan</p>
                    <p className="text-sm text-slate-900">{metadata.description.usage}</p>
                  </div>
                )}
              </CardContent>
            </Card>

            {/* SLA */}
            {metadata?.sla && (
              <Card>
                <CardHeader className="pb-3">
                  <CardTitle className="text-base">SLA (Tingkat Layanan)</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  {metadata.sla.availability_start != null && metadata.sla.availability_end != null
                    ? <InfoRow label="Ketersediaan" value={`${metadata.sla.availability_start}–${metadata.sla.availability_end} ${metadata.sla.availability_unit === 'h' ? 'jam' : metadata.sla.availability_unit === 'd' ? 'hari' : (metadata.sla.availability_unit ?? '')}`} />
                    : metadata.sla.availability != null ? <InfoRow label="Ketersediaan" value={metadata.sla.availability} /> : null
                  }
                  {metadata.sla.frequency != null
                    ? <InfoRow label="Frekuensi Update" value={`${metadata.sla.frequency} ${metadata.sla.frequency_unit === 'm' ? 'menit' : metadata.sla.frequency_unit === 'h' ? 'jam' : metadata.sla.frequency_unit === 'd' ? 'hari' : (metadata.sla.frequency_unit ?? '')}`} />
                    : null
                  }
                  {metadata.sla.retention != null && <InfoRow label="Retensi Data" value={`${metadata.sla.retention}${metadata.sla.retention_unit ? ' ' + metadata.sla.retention_unit : ''}`} />}
                  {(metadata.sla.frequency_cron ?? metadata.sla.cron) && <InfoRow label="Jadwal (Cron)" value={metadata.sla.frequency_cron ?? metadata.sla.cron} />}
                </CardContent>
              </Card>
            )}

            {/* Stakeholders */}
            {metadata?.stakeholders && metadata.stakeholders.length > 0 && (
              <Card>
                <CardHeader className="pb-3">
                  <CardTitle className="text-base">Pemangku Kepentingan</CardTitle>
                </CardHeader>
                <CardContent>
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Nama</TableHead>
                        <TableHead>Peran</TableHead>
                        <TableHead>Email</TableHead>
                        <TableHead>Mulai</TableHead>
                        <TableHead>Berakhir</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {metadata.stakeholders.map((s: Stakeholder, i: number) => (
                        <TableRow key={i}>
                          <TableCell className="font-medium">{s.name}</TableCell>
                          <TableCell>{getStakeholderRoleLabel(s.role)}</TableCell>
                          <TableCell className="text-muted-foreground">{s.email ?? '-'}</TableCell>
                          <TableCell className="text-muted-foreground">{formatDate(s.date_in)}</TableCell>
                          <TableCell className="text-muted-foreground">{s.date_out ? formatDate(s.date_out) : <span className="text-emerald-600 text-xs">aktif</span>}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </CardContent>
              </Card>
            )}

            {/* Consumer — documentary (ADR-0007) */}
            {metadata?.consumer && metadata.consumer.length > 0 && (
              <Card>
                <CardHeader className="pb-3">
                  <CardTitle className="text-base">Konsumen (Dokumentasi)</CardTitle>
                </CardHeader>
                <CardContent>
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Nama</TableHead>
                        <TableHead>Kegunaan</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {metadata.consumer.map((c: Consumer, i: number) => (
                        <TableRow key={i}>
                          <TableCell className="font-medium">{c.name}</TableCell>
                          <TableCell className="text-muted-foreground">{c.use_case ?? '-'}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </CardContent>
              </Card>
            )}

            {/* Quality */}
            {metadata?.quality && metadata.quality.length > 0 && (
              <Card>
                <CardHeader className="pb-3">
                  <CardTitle className="text-base">Aturan Kualitas Data</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  {metadata.quality.map((q, i) => (
                    <div key={i} className="p-3 bg-slate-50 rounded-lg">
                      <div className="flex items-center gap-2 mb-1">
                        <Badge variant="outline" className="text-xs font-mono">{q.code}</Badge>
                        {q.dimension && <Badge variant="info" className="text-xs">{q.dimension}</Badge>}
                      </div>
                      {q.description && <p className="text-sm text-slate-700">{q.description}</p>}
                      {q.impact && <p className="text-xs text-muted-foreground mt-1">Dampak: {q.impact}</p>}
                    </div>
                  ))}
                </CardContent>
              </Card>
            )}
          </div>
        </TabsContent>

        {/* ── Model tab ─────────────────────────────────────────────── */}
        <TabsContent value="model">
          <Card>
            <CardContent className="pt-4">
              {!model || model.length === 0 ? (
                <p className="text-sm text-muted-foreground py-8 text-center">Tidak ada definisi kolom.</p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Nama Kolom</TableHead>
                      <TableHead>Nama Bisnis</TableHead>
                      <TableHead>Makna Bisnis</TableHead>
                      <TableHead>Tipe Data</TableHead>
                      <TableHead className="text-center">PK</TableHead>
                      <TableHead className="text-center">Nullable</TableHead>
                      <TableHead className="text-center">Partisi</TableHead>
                      <TableHead className="text-center">Cluster</TableHead>
                      <TableHead className="text-center">PII</TableHead>
                      <TableHead className="text-center">Audit</TableHead>
                      <TableHead className="text-center">Wajib</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {model.map((col: ModelColumn) => (
                      <TableRow key={col.column}>
                        <TableCell>
                          <div>
                            <code className="text-xs font-mono text-slate-800">{col.column}</code>
                            {col.description && (
                              <p className="text-xs text-muted-foreground mt-0.5 max-w-xs">{col.description}</p>
                            )}
                          </div>
                        </TableCell>
                        <TableCell className="text-sm">{col.business_name ?? '-'}</TableCell>
                        {/* #162 / ADR-0009 — kontrak lama tanpa blok semantic tampil '-'. */}
                        <TableCell><SemanticCell semantic={col.semantic} /></TableCell>
                        <TableCell>
                          <Badge variant="outline" className="text-xs font-mono">
                            {col.logical_type ?? col.physical_type ?? '-'}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-center"><BoolCell value={col.is_primary} /></TableCell>
                        <TableCell className="text-center"><BoolCell value={col.is_nullable} /></TableCell>
                        <TableCell className="text-center"><BoolCell value={col.is_partition} /></TableCell>
                        <TableCell className="text-center"><BoolCell value={col.is_clustered} /></TableCell>
                        <TableCell className="text-center"><BoolCell value={col.is_pii} /></TableCell>
                        <TableCell className="text-center"><BoolCell value={col.is_audit} /></TableCell>
                        <TableCell className="text-center"><BoolCell value={col.is_mandatory} /></TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* ── Ports tab ─────────────────────────────────────────────── */}
        <TabsContent value="ports">
          <div className="space-y-3">
            {!ports || ports.length === 0 ? (
              <Card>
                <CardContent className="py-8 text-center text-muted-foreground text-sm">
                  Tidak ada informasi koneksi.
                </CardContent>
              </Card>
            ) : (
              ports.map((port, i) => (
                <Card key={i}>
                  <CardHeader className="pb-3">
                    <CardTitle className="text-sm font-semibold text-slate-900">{port.object}</CardTitle>
                  </CardHeader>
                  {port.properties && port.properties.length > 0 && (
                    <CardContent className="pt-0 space-y-2">
                      {port.properties.map((prop, j) => (
                        <InfoRow key={j} label={prop.name} value={prop.value} />
                      ))}
                    </CardContent>
                  )}
                </Card>
              ))
            )}
          </div>
        </TabsContent>

        {/* ── Examples tab ──────────────────────────────────────────── */}
        <TabsContent value="examples">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">Contoh Data</CardTitle>
            </CardHeader>
            <CardContent>
              {!examples || (!examples.data && !examples.type) ? (
                <p className="text-sm text-muted-foreground py-4 text-center">Tidak ada contoh data.</p>
              ) : (
                <div>
                  {examples.type && (
                    <p className="text-xs text-muted-foreground mb-3">Format: {examples.type}</p>
                  )}
                  <pre className="text-xs bg-slate-50 border rounded-lg p-4 overflow-auto max-h-96 text-slate-700">
                    {JSON.stringify(examples.data, null, 2)}
                  </pre>
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* ── YAML tab ──────────────────────────────────────────────── */}
        <TabsContent value="raw">
          <Card>
            <CardHeader className="pb-3 flex flex-row items-center justify-between">
              <CardTitle className="text-base">YAML</CardTitle>
              <Button type="button" size="sm" variant="outline"
                onClick={async () => {
                  try {
                    await exportContractOdcs(contract.contract_number)
                  } catch {
                    toast.error('Gagal export ODCS.')
                  }
                }}>
                <Download size={14} className="mr-1" />Export ODCS
              </Button>
            </CardHeader>
            <CardContent>
              <pre className="text-xs bg-slate-50 border rounded-lg p-4 overflow-auto max-h-[600px] text-slate-700">
                {(() => {
                  // Buang field internal MongoDB sebelum di-dump ke YAML kanonik.
                  const { _id, __v, ...contractYaml } = contract as unknown as Record<string, unknown>
                  return jsYaml.dump(contractYaml, { lineWidth: -1, noRefs: true })
                })()}
              </pre>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  )
}
