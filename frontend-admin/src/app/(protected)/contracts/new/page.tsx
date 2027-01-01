'use client'

import { useState, useEffect } from 'react'
import { useForm, useFieldArray, Controller } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { requiredEmailField, requiredString, requiredInt, cronField, enumField } from '@/lib/zod-helpers'
import { useRouter } from 'next/navigation'
import { contractPath } from '@/lib/contract-url'
import { addContract, generateContractNumber, getUsersBasic, getDomainsBasic } from '@/lib/api/admin'
import { getMe } from '@/lib/api/auth'
import { useQuery } from '@tanstack/react-query'
import { ImportYamlButton } from '@/components/quality/ImportYamlModal'
import QualityRulesEditor from '@/components/quality/QualityRulesEditor'
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Checkbox } from '@/components/ui/checkbox'
import { Separator } from '@/components/ui/separator'
import { Badge } from '@/components/ui/badge'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { toast } from 'sonner'
import { Plus, Trash2, Loader2, RefreshCw, ChevronRight, ChevronLeft, Check, Info } from 'lucide-react'
import { cn } from '@/lib/utils'
import { CONTRACT_TYPES, CONSUMPTION_MODES, STAKEHOLDER_ROLE_GROUPS, STAKEHOLDER_ROLE_VALUES, LEGACY_STAKEHOLDER_ROLES, RETENTION_UNITS, QUALITY_DIMENSIONS, CONTRACT_TYPE_LABELS, STANDARD_VERSION, withCurrentValue } from '@/types/contract'
import { isBusinessUser } from '@/types/user'
import { COLUMN_FLAG_HELP, DATA_TYPE_HELP, SEMANTIC_HELP, SEMANTIC_CLASSIFICATIONS } from '@/lib/field-help'
import { normalizeSemantic } from '@/lib/semantic'

// ─── Schema ───────────────────────────────────────────────────────────────────
const schema = z.object({
  standard_version: z.string().min(1, 'Wajib diisi'),
  contract_number: z.string().min(1, 'Wajib diisi'),
  metadata: z.object({
    version: z.string().min(1, 'Wajib diisi'),
    type: z.string().min(1, 'Pilih tipe kontrak'),
    name: z.string().min(1, 'Wajib diisi'),
    owner: z.string().min(1, 'Wajib diisi'),
    consumption_mode: z.string().optional(),
    // Lifecycle kontrak (#103, standard_version 0.5.0) — top-level metadata,
    // bukan di sla. Format ISO (YYYY-MM-DD dari <input type="date">).
    effective_date: z.string().min(1, 'Tanggal mulai wajib diisi'),
    expiry_date: z.string().min(1, 'Tanggal berakhir wajib diisi'),
    // #102 PR-B: spec-YES → wajib (purpose: alasan dataset ada; usage: cara
    // pakai). Enforcement berlapis (FE zod + write-time check di main.py).
    description: z.object({
      purpose: requiredString('Tujuan wajib diisi'),
      usage: requiredString('Cara penggunaan wajib diisi'),
    }),
    // #102 PR-B slice 5: SLA spec-YES → wajib. Pydantic tetap Optional
    // (read-path lenient), enforcement berlapis di FE zod + write-path backend.
    sla: z.object({
      availability_start: requiredInt('Jam mulai wajib diisi', 0, 23),
      availability_end: requiredInt('Jam selesai wajib diisi', 0, 23),
      availability_unit: z.enum(['h', 'd'], { error: 'Unit wajib dipilih' }),
      frequency: requiredInt('Interval frekuensi wajib diisi', 0),
      frequency_unit: z.enum(['m', 'h', 'd'], { error: 'Unit wajib dipilih' }),
      frequency_cron: cronField(),
      retention: z.string().min(1, 'Retensi data wajib diisi'),
    }),
    // ADR-0007: minimal 1 stakeholder dengan role consumer/producer wajib
    // agar kontrak tidak yatim. Enforcement juga di backend (POST /add &
    // PUT /update).
    stakeholders: z.array(z.object({
      name: z.string().min(1, 'Nama wajib diisi'),
      role: enumField(STAKEHOLDER_ROLE_VALUES, { legacy: LEGACY_STAKEHOLDER_ROLES, emptyMsg: 'Peran wajib diisi', invalidMsg: 'Peran tidak valid' }),
      email: requiredEmailField(),
      // ADR-0004: link ke dgrusr.username — wajib bila stakeholder ini
      // ingin menjadi approver Producer/Consumer.
      username: z.string().optional(),
      // Spec BeeScout (data-contract/docs/README.md): date_in YES required,
      // date_out NO (untuk track kapan keluar). #114 T1.3.
      date_in: z.string().min(1, 'Tanggal mulai wajib diisi'),
      date_out: z.string().optional(),
    }).refine(
      // #114: tanggal berakhir stakeholder tidak boleh sebelum tanggal mulai.
      // #230: `when` menjaga aturan tetap jalan saat isian lain belum sah (zod
      // melewati check objek bila ada isu aborting di objek itu).
      (s) => !s.date_out || s.date_out >= s.date_in,
      {
        message: 'Tanggal berakhir harus sama atau setelah tanggal mulai',
        path: ['date_out'],
        when: ({ value }) => {
          const s = value as { date_in?: unknown; date_out?: unknown } | null
          return typeof s?.date_in === 'string' && typeof s?.date_out === 'string'
        },
      },
    ))
      .min(1, 'Minimal 1 pemangku kepentingan wajib ditambahkan')
      .refine(
        (arr) => arr.some((s) => s.role === 'consumer' || s.role === 'producer'),
        { message: 'Minimal 1 pemangku kepentingan harus berperan sebagai consumer atau producer agar tim terkait dapat melihat kontrak' }
      ),
    // ADR-0007 (#94): `consumer[]` field documentary (use_case) — siapa pakai
    // data untuk apa. BUKAN access-control; visibilitas kontrak derive dari
    // stakeholders[role=consumer/producer] di backend (derive_team_scope).
    consumer: z.array(z.object({
      name: requiredString('Nama konsumen wajib diisi'),
      use_case: z.string().optional(),
    })).optional(),
    quality: z.array(z.object({
      code: z.string().min(1, 'Kode wajib diisi'),
      dimension: z.string().optional(),
      description: z.string().optional(),
      impact: z.string().optional(),
      severity: z.string().optional(),
      on_failure: z.string().optional(), // #151
      custom_properties: z.array(z.object({
        property: z.string(),
        value: z.string(),
      })).optional(),
    })).optional(),
  }).refine(
    // #114: tanggal berakhir tidak boleh sebelum tanggal mulai (ISO → bandingkan string).
    // #230: `when` menjaga aturan tetap jalan saat isian lain belum sah (zod
    // melewati check objek bila ada isu aborting di objek itu).
    (m) => !m.effective_date || !m.expiry_date || m.expiry_date >= m.effective_date,
    {
      message: 'Tanggal berakhir harus sama atau setelah tanggal mulai',
      path: ['expiry_date'],
      when: ({ value }) => {
        const m = value as { effective_date?: unknown; expiry_date?: unknown } | null
        return typeof m?.effective_date === 'string' && typeof m?.expiry_date === 'string'
      },
    },
  ),
  model: z.array(z.object({
    column: z.string().min(1, 'Nama kolom wajib diisi'),
    business_name: z.string().optional(),
    logical_type: requiredString('Tipe Data Bisnis wajib diisi'),
    physical_type: requiredString('Tipe Data Teknis wajib diisi'),
    description: requiredString('Deskripsi kolom wajib diisi'),
    is_primary: z.boolean().optional(),
    is_nullable: z.boolean().optional(),
    is_partition: z.boolean().optional(),
    is_clustered: z.boolean().optional(),
    is_pii: z.boolean().optional(),
    is_audit: z.boolean().optional(),
    is_mandatory: z.boolean().optional(),
    // #170: tidak diedit di form, tapi wajib ada di skema supaya tidak terbuang.
    tags: z.array(z.string()).nullish(),
    sample_value: z.array(z.string()).nullish(),
    // #162 / ADR-0009 — blok semantic opsional. Wajib ada di skema zod:
    // field yang tidak terdaftar di sini akan dibuang diam-diam saat submit.
    semantic: z.object({
      entity: z.string().optional(),
      concept: z.string().optional(),
      canonical: z.boolean().optional(),
      glossary: z.string().optional(),
      classification: z.string().optional(),
    }).optional(),
    quality: z.array(z.object({
      code: z.string().min(1, 'Wajib diisi'),
      dimension: z.string().optional(),
      description: z.string().optional(),
      impact: z.string().optional(),
      severity: z.string().optional(),
      on_failure: z.string().optional(), // #151
      custom_properties: z.array(z.object({
        property: z.string(),
        value: z.string(),
      })).optional(),
    })).optional(),
  })).optional(),
  // Koneksi opsional — field lenient supaya port/properti kosong tidak
  // memblokir submit; baris kosong dibuang di onSubmit.
  ports: z.array(z.object({
    object: z.string().optional(),
    properties: z.array(z.object({
      name: z.string().optional(),
      value: z.string().optional(),
    })).optional(),
  })).optional(),
})

type FormData = z.infer<typeof schema>

// ─── Step indicator ───────────────────────────────────────────────────────────
const STEPS = ['Informasi Dasar', 'SLA', 'Pemangku', 'Struktur Data', 'Koneksi', 'Tinjauan']

function StepIndicator({ current }: { current: number }) {
  return (
    <div className="flex items-center gap-0 mb-8">
      {STEPS.map((label, i) => (
        <div key={i} className="flex items-center flex-1 last:flex-none">
          <div className="flex flex-col items-center gap-1">
            <div className={cn(
              'w-8 h-8 rounded-full flex items-center justify-center text-sm font-semibold transition-colors',
              i < current ? 'bg-emerald-500 text-white' :
              i === current ? 'bg-indigo-600 text-white' :
              'bg-slate-100 text-slate-400'
            )}>
              {i < current ? <Check size={14} /> : i + 1}
            </div>
            <span className={cn('text-xs whitespace-nowrap hidden sm:block', i === current ? 'text-slate-900 font-medium' : 'text-slate-400')}>
              {label}
            </span>
          </div>
          {i < STEPS.length - 1 && (
            <div className={cn('flex-1 h-px mx-2', i < current ? 'bg-emerald-400' : 'bg-slate-200')} />
          )}
        </div>
      ))}
    </div>
  )
}

// ─── Review (Tinjauan) ────────────────────────────────────────────────────────
function ReviewRow({ label, value }: { label: string; value?: React.ReactNode }) {
  const empty = value === undefined || value === null || value === '' ||
    (Array.isArray(value) && value.length === 0)
  return (
    <div className="flex gap-3">
      <span className="text-sm text-muted-foreground w-40 shrink-0">{label}</span>
      <span className="text-sm font-medium">
        {empty ? <span className="text-muted-foreground italic font-normal">—</span> : value}
      </span>
    </div>
  )
}

function ReviewSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1.5">
      <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500 border-b pb-1">{title}</h4>
      <div className="space-y-1 pt-0.5">{children}</div>
    </div>
  )
}

// Render seluruh isi kontrak — dipakai di step Tinjauan agar maintainer
// melihat data utuh sebelum menyimpan.
const AVAIL_UNIT_LABEL: Record<string, string> = { h: 'jam', d: 'hari' }
const FREQ_UNIT_LABEL: Record<string, string> = { m: 'menit', h: 'jam', d: 'hari' }

function ContractReview({ data, retentionValue, retentionUnit }: {
  data: z.input<typeof schema>
  retentionValue: string
  retentionUnit: string
}) {
  const stakeholders = data.metadata?.stakeholders ?? []
  const consumers = data.metadata?.consumer ?? []
  const model = data.model ?? []
  const ports = data.ports ?? []
  const dsQuality = data.metadata?.quality ?? []

  return (
    <div className="space-y-5">
      <ReviewSection title="Informasi Dasar">
        <ReviewRow label="Nama Kontrak" value={data.metadata?.name} />
        <ReviewRow label="Pemilik" value={data.metadata?.owner} />
        <ReviewRow label="Nomor Kontrak" value={data.contract_number} />
        <ReviewRow label="Tipe" value={data.metadata?.type} />
        <ReviewRow label="Versi" value={data.metadata?.version} />
        <ReviewRow label="Standar" value={data.standard_version} />
        <ReviewRow label="Mode Konsumsi" value={data.metadata?.consumption_mode} />
        <ReviewRow label="Tanggal Mulai Berlaku" value={data.metadata?.effective_date} />
        <ReviewRow label="Tanggal Berakhir" value={data.metadata?.expiry_date} />
        <ReviewRow label="Tujuan" value={data.metadata?.description?.purpose} />
        <ReviewRow label="Cara Penggunaan" value={data.metadata?.description?.usage} />
      </ReviewSection>

      <ReviewSection title="SLA">
        {(() => {
          const s = data.metadata?.sla as any
          const avStart = s?.availability_start
          const avEnd = s?.availability_end
          const avUnit = s?.availability_unit
          const freq = s?.frequency
          const freqUnit = s?.frequency_unit
          return (
            <>
              <ReviewRow label="Ketersediaan" value={avStart != null && avEnd != null ? `${avStart}–${avEnd} ${AVAIL_UNIT_LABEL[avUnit] ?? avUnit}` : ''} />
              <ReviewRow label="Frekuensi Update" value={freq != null ? `${freq} ${FREQ_UNIT_LABEL[freqUnit] ?? freqUnit}` : ''} />
              <ReviewRow label="Retensi Data" value={retentionValue ? `${retentionValue} ${retentionUnit}` : ''} />
              <ReviewRow label="Jadwal Cron" value={s?.frequency_cron} />
            </>
          )
        })()}
      </ReviewSection>

      <ReviewSection title={`Pemangku Kepentingan (${stakeholders.length})`}>
        {stakeholders.length === 0 ? (
          <p className="text-sm text-muted-foreground italic">Belum ada pemangku kepentingan.</p>
        ) : stakeholders.map((s, i) => (
          <div key={i} className="text-sm">
            <span className="font-medium">{s.name || '—'}</span>
            {s.role && <span className="text-muted-foreground"> · {s.role}</span>}
            {s.email && <span className="text-muted-foreground"> · {s.email}</span>}
            {s.username && <span className="text-indigo-600"> · @{s.username}</span>}
          </div>
        ))}
      </ReviewSection>

      <ReviewSection title={`Konsumen (${consumers.filter(c => c.name?.trim()).length})`}>
        {consumers.filter(c => c.name?.trim()).length === 0 ? (
          <p className="text-sm text-muted-foreground italic">Belum ada konsumen terdokumentasi.</p>
        ) : consumers.filter(c => c.name?.trim()).map((c, i) => (
          <div key={i} className="text-sm">
            <span className="font-medium">{c.name}</span>
            {c.use_case && <span className="text-muted-foreground"> · {c.use_case}</span>}
          </div>
        ))}
      </ReviewSection>

      <ReviewSection title={`Struktur Data — Kolom (${model.length})`}>
        {model.length === 0 ? (
          <p className="text-sm text-muted-foreground italic">Belum ada kolom.</p>
        ) : model.map((c, i) => {
          const flags = [
            c.is_primary && 'PK', c.is_nullable && 'nullable',
            c.is_partition && 'partition', c.is_clustered && 'clustered',
            c.is_pii && 'PII', c.is_audit && 'audit', c.is_mandatory && 'wajib',
          ].filter(Boolean) as string[]
          const qn = (c.quality ?? []).length
          return (
            <div key={i} className="text-sm">
              <span className="font-medium font-mono">{c.column || '—'}</span>
              {(c.logical_type || c.physical_type) && (
                <span className="text-muted-foreground"> · {[c.logical_type, c.physical_type].filter(Boolean).join(' / ')}</span>
              )}
              {flags.length > 0 && <span className="text-muted-foreground"> · {flags.join(', ')}</span>}
              {qn > 0 && <span className="text-muted-foreground"> · {qn} aturan kualitas</span>}
            </div>
          )
        })}
      </ReviewSection>

      {dsQuality.length > 0 && (
        <ReviewSection title={`Aturan Kualitas Dataset (${dsQuality.length})`}>
          {dsQuality.map((q, i) => (
            <div key={i} className="text-sm">
              <span className="font-medium">{q.code}</span>
              {q.dimension && <span className="text-muted-foreground"> · {q.dimension}</span>}
            </div>
          ))}
        </ReviewSection>
      )}

      <ReviewSection title={`Koneksi (${ports.length})`}>
        {ports.length === 0 ? (
          <p className="text-sm text-muted-foreground italic">Tidak ada koneksi.</p>
        ) : ports.map((p, i) => {
          const props = (p.properties ?? []).filter(pr => pr.name)
          return (
            <div key={i} className="text-sm">
              <span className="font-medium font-mono">{p.object || '—'}</span>
              {props.length > 0 && (
                <span className="text-muted-foreground"> · {props.map(pr => `${pr.name}=${pr.value}`).join(', ')}</span>
              )}
            </div>
          )
        })}
      </ReviewSection>
    </div>
  )
}

// ─── Main Component ───────────────────────────────────────────────────────────
export default function NewContractPage() {
  const router = useRouter()
  const [step, setStep] = useState(0)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [isGenCN, setIsGenCN] = useState(false)
  const { data: user } = useQuery({ queryKey: ['me'], queryFn: getMe })
  const userRole = user?.group_access ?? 'business_user'
  // Direktori user untuk dropdown stakeholder (ADR-0004).
  const { data: userOptions = [] } = useQuery({ queryKey: ['users-basic'], queryFn: getUsersBasic })
  // Katalog domain untuk dropdown Pemilik (#73).
  const { data: domainOptions = [] } = useQuery({ queryKey: ['domains-basic'], queryFn: getDomainsBasic })

  const form = useForm<z.input<typeof schema>, unknown, FormData>({
    resolver: zodResolver(schema),
    defaultValues: {
      standard_version: STANDARD_VERSION,
      contract_number: '',
      metadata: {
        version: '1.0.0',
        type: '',
        name: '',
        owner: '',
        consumption_mode: '',
        effective_date: '',
        expiry_date: '',
        description: { purpose: '', usage: '' },
        sla: { availability_start: undefined as any, availability_end: undefined as any, availability_unit: 'h' as 'h' | 'd', frequency: undefined as any, frequency_unit: 'h' as 'm' | 'h' | 'd', frequency_cron: '', retention: '' },
        stakeholders: [],
        consumer: [],
        quality: [],
      },
      model: [],
      ports: [],
    },
  })

  const { watch, register, formState: { errors }, setValue } = form

  const { fields: stakeholders, append: addStakeholder, remove: removeStakeholder } = useFieldArray({ control: form.control, name: 'metadata.stakeholders' })
  const { fields: consumers, append: addConsumer, remove: removeConsumer } = useFieldArray({ control: form.control, name: 'metadata.consumer' })
  const { fields: columns, append: addColumn, remove: removeColumn } = useFieldArray({ control: form.control, name: 'model' })
  const { fields: ports, append: addPort, remove: removePort } = useFieldArray({ control: form.control, name: 'ports' })

  const [retentionValue, setRetentionValue] = useState('')
  const [retentionUnit, setRetentionUnit] = useState<string>('tahun')

  useEffect(() => {
    setValue('metadata.sla.retention', retentionValue ? `${retentionValue} ${retentionUnit}` : '', { shouldValidate: form.formState.isSubmitted })
  }, [retentionValue, retentionUnit])

  const generateCN = async () => {
    setIsGenCN(true)
    try {
      const cn = await generateContractNumber()
      form.setValue('contract_number', cn)
    } catch { toast.error('Gagal generate nomor kontrak') }
    finally { setIsGenCN(false) }
  }

  useEffect(() => { generateCN() }, [])

  const nextStep = async () => {
    // Index = step. Hanya step 0 (Informasi Dasar) punya field wajib;
    // SLA/Pemangku/Struktur Data/Koneksi semuanya opsional.
    // #230: di langkah Pemangku, periksa tanggal berakhir tiap stakeholder
    // (tanggal terbalik) tanpa menambah pemeriksaan isian lain di langkah itu.
    const stakeholderDateOutFields = (form.getValues('metadata.stakeholders') ?? [])
      .map((_, i) => `metadata.stakeholders.${i}.date_out`)
    const fieldsPerStep: (keyof FormData | string)[][] = [
      ['standard_version', 'contract_number', 'metadata.version', 'metadata.type', 'metadata.name', 'metadata.owner', 'metadata.effective_date', 'metadata.expiry_date', 'metadata.description.purpose', 'metadata.description.usage'],
      // #102 PR-B slice 5: SLA spec-YES wajib — validasi di step ini sebelum lanjut.
      ['metadata.sla.availability_start', 'metadata.sla.availability_end', 'metadata.sla.availability_unit', 'metadata.sla.frequency', 'metadata.sla.frequency_unit', 'metadata.sla.retention', 'metadata.sla.frequency_cron'],
      stakeholderDateOutFields, [], [],
    ]
    const valid = await form.trigger((fieldsPerStep[step] ?? []) as any)
    if (valid) setStep(s => Math.min(s + 1, STEPS.length - 1))
  }

  const onSubmit = async (data: FormData) => {
    // Safety net: form hanya boleh disubmit dari step terakhir (Tinjauan).
    // Root cause sudah diperbaiki di tombol navigasi (key + preventDefault),
    // guard ini tetap dipertahankan sebagai lapisan terakhir.
    if (step !== STEPS.length - 1) return
    setIsSubmitting(true)
    try {
      // Build SLA — semua spec fields dikirim as-is; retention via local state.
      const sla = data.metadata.sla ?? {}
      const slaPayload = {
        availability_start: (sla as any).availability_start,
        availability_end: (sla as any).availability_end,
        availability_unit: (sla as any).availability_unit,
        frequency: (sla as any).frequency,
        frequency_unit: (sla as any).frequency_unit,
        ...((sla as any).frequency_cron ? { frequency_cron: (sla as any).frequency_cron } : {}),
        ...(retentionValue ? { retention: parseInt(retentionValue, 10), retention_unit: retentionUnit } : {}),
      }

      const payload = {
        ...data,
        metadata: {
          ...data.metadata,
          stakeholders: data.metadata.stakeholders?.filter(s => s.name) ?? [],
          consumer: (data.metadata.consumer ?? []).filter(c => c.name?.trim()),
          quality: (data.metadata.quality ?? [])
            .filter(q => q.code)
            .map(q => ({ ...q, custom_properties: (q.custom_properties ?? []).filter(p => p.property) })),
          description: {
            purpose: data.metadata.description?.purpose || undefined,
            usage: data.metadata.description?.usage || undefined,
          },
          sla: slaPayload,
        },
        model: (data.model ?? [])
          .filter(c => c.column)
          .map(c => ({
            ...c,
            semantic: normalizeSemantic((c as any).semantic),  // #162
            quality: ((c as any).quality ?? [])
              .filter((q: any) => q.code)
              .map((q: any) => ({ ...q, custom_properties: (q.custom_properties ?? []).filter((p: any) => p.property) })),
          })),
        // Backend (PortsProperties) memakai field `property`, bukan `name`.
        ports: (data.ports ?? [])
          .filter(p => p.object)
          .map(p => ({
            object: p.object,
            properties: (p.properties ?? [])
              .filter(pr => pr.name)
              .map(pr => ({ property: pr.name, value: pr.value })),
          })),
        examples: { type: null, data: null },
      }
      await addContract(payload)
      const cn = watch('contract_number')
      toast.success('Data contract berhasil disimpan!')
      router.push(cn ? contractPath(cn) : '/contracts')
    } catch (err: unknown) {
      const detail = (err as any)?.response?.data?.detail
      let msg = 'Gagal menyimpan kontrak.'
      if (typeof detail === 'string') msg = detail
      else if (Array.isArray(detail)) msg = detail.map((e: any) => e.msg || JSON.stringify(e)).join('; ')
      toast.error(msg)
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="max-w-3xl space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h2 className="text-xl font-semibold text-slate-900">Tambah Data Contract</h2>
          <p className="text-sm text-muted-foreground mt-1">Isi formulir berikut untuk mendaftarkan kontrak data baru</p>
        </div>
        <ImportYamlButton
          context="new"
          userRole={userRole as any}
          onPrefill={(data) => {
            form.reset(data as any)
            toast.success('Form berhasil diisi dari YAML')
          }}
        />
      </div>

      <StepIndicator current={step} />

      <form
        onSubmit={form.handleSubmit(onSubmit, (errs) => {
          const sErr = (errs as any)?.metadata?.stakeholders
          const sMsg = sErr?.message ?? sErr?.root?.message
          toast.error(sMsg ?? 'Ada field yang belum valid. Periksa kembali tiap langkah form (mis. format email).')
        })}
        onKeyDown={(e) => { if (e.key === 'Enter' && (e.target as HTMLElement).tagName !== 'TEXTAREA') e.preventDefault() }}
      >

        {/* ── Step 0: Informasi Dasar ─────────────────────────────── */}
        {step === 0 && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Informasi Dasar</CardTitle>
              <CardDescription>Field dengan tanda * wajib diisi</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <Label>Standar Versi *</Label>
                  <Input placeholder={STANDARD_VERSION} {...register('standard_version')} />
                  {errors.standard_version && <p className="text-xs text-destructive">{errors.standard_version.message}</p>}
                </div>
                <div className="space-y-1.5">
                  <Label>Nomor Kontrak *</Label>
                  <div className="flex gap-2">
                    <Input placeholder="Auto-generate" {...register('contract_number')} />
                    <Button type="button" variant="outline" size="icon" onClick={generateCN} disabled={isGenCN} title="Generate ulang">
                      <RefreshCw size={14} className={isGenCN ? 'animate-spin' : ''} />
                    </Button>
                  </div>
                  {errors.contract_number && <p className="text-xs text-destructive">{errors.contract_number.message}</p>}
                </div>
              </div>

              <Separator />

              <div className="grid grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <Label>Nama Kontrak *</Label>
                  <Input placeholder="Contoh: Data Penjualan Harian" {...register('metadata.name')} />
                  {errors.metadata?.name && <p className="text-xs text-destructive">{errors.metadata.name.message}</p>}
                </div>
                <div className="space-y-1.5">
                  <Label>Pemilik *</Label>
                  <Controller
                    control={form.control}
                    name="metadata.owner"
                    render={({ field }) => {
                      const inCatalog = !field.value || domainOptions.some(d => d.name === field.value)
                      return (
                        <Select value={field.value || ''} onValueChange={(v) => { if (v) field.onChange(v) }}>
                          <SelectTrigger>
                            <SelectValue placeholder={domainOptions.length === 0 ? 'Belum ada domain di katalog' : 'Pilih domain pemilik'} />
                          </SelectTrigger>
                          <SelectContent>
                            {!inCatalog && (
                              <SelectItem value={field.value as string} className="italic text-muted-foreground">
                                {field.value} (di luar katalog)
                              </SelectItem>
                            )}
                            {domainOptions.map(d => (
                              <SelectItem key={d.name} value={d.name}>{d.label || d.name}</SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      )
                    }}
                  />
                  {errors.metadata?.owner && <p className="text-xs text-destructive">{errors.metadata.owner.message}</p>}
                </div>
              </div>

              <div className="grid grid-cols-3 gap-4">
                <div className="space-y-1.5">
                  <Label>Tipe Kontrak *</Label>
                  <Controller
                    control={form.control}
                    name="metadata.type"
                    render={({ field }) => (
                      <Select value={field.value || ''} onValueChange={(v) => { if (v) field.onChange(v) }}>
                        <SelectTrigger><SelectValue placeholder="Pilih tipe" /></SelectTrigger>
                        <SelectContent>
                          {withCurrentValue(CONTRACT_TYPES, field.value).map(t => <SelectItem key={t} value={t}>{CONTRACT_TYPE_LABELS[t] ?? t}</SelectItem>)}
                        </SelectContent>
                      </Select>
                    )}
                  />
                  {errors.metadata?.type && <p className="text-xs text-destructive">{errors.metadata.type.message}</p>}
                </div>
                <div className="space-y-1.5">
                  <Label>Versi *</Label>
                  <Input placeholder="1.0.0" {...register('metadata.version')} />
                  {errors.metadata?.version && <p className="text-xs text-destructive">{errors.metadata.version.message}</p>}
                </div>
                <div className="space-y-1.5">
                  <Label>Mode Konsumsi</Label>
                  <Controller
                    control={form.control}
                    name="metadata.consumption_mode"
                    render={({ field }) => (
                      <Select value={field.value || ''} onValueChange={(v) => { if (v) field.onChange(v) }}>
                        <SelectTrigger><SelectValue placeholder="Pilih mode" /></SelectTrigger>
                        <SelectContent>
                          {withCurrentValue(CONSUMPTION_MODES, field.value).map(m => <SelectItem key={m} value={m}>{m}</SelectItem>)}
                        </SelectContent>
                      </Select>
                    )}
                  />
                </div>
              </div>

              <Separator />

              <div className="grid grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <Label>Tanggal Mulai Berlaku *</Label>
                  <Input type="date" {...register('metadata.effective_date')} />
                  {errors.metadata?.effective_date && <p className="text-xs text-destructive">{errors.metadata.effective_date.message}</p>}
                </div>
                <div className="space-y-1.5">
                  <Label>Tanggal Berakhir *</Label>
                  <Input type="date" {...register('metadata.expiry_date')} />
                  {errors.metadata?.expiry_date && <p className="text-xs text-destructive">{errors.metadata.expiry_date.message}</p>}
                </div>
              </div>

              <Separator />

              <div className="space-y-1.5">
                <Label>Tujuan *</Label>
                <Textarea placeholder="Jelaskan tujuan penggunaan data contract ini..." rows={3}
                  {...register('metadata.description.purpose')} />
                {errors.metadata?.description?.purpose && <p className="text-xs text-destructive">{errors.metadata.description.purpose.message}</p>}
              </div>
              <div className="space-y-1.5">
                <Label>Cara Penggunaan *</Label>
                <Textarea placeholder="Bagaimana cara menggunakan data ini?" rows={3}
                  {...register('metadata.description.usage')} />
                {errors.metadata?.description?.usage && <p className="text-xs text-destructive">{errors.metadata.description.usage.message}</p>}
              </div>
            </CardContent>
          </Card>
        )}

        {/* ── Step 1: SLA ──────────────────────────────────────────── */}
        {step === 1 && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">SLA (Tingkat Layanan)</CardTitle>
                <CardDescription>Ketersediaan, frekuensi, dan retensi data wajib diisi</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                {/* Ketersediaan */}
                <div className="space-y-1.5">
                  <Label>Ketersediaan *</Label>
                  <div className="flex gap-2 items-center flex-wrap">
                    <span className="text-sm text-slate-500 whitespace-nowrap">Jam mulai</span>
                    <Input type="number" min={0} max={23} className="w-20" placeholder="0–23"
                      {...register('metadata.sla.availability_start')} />
                    <span className="text-sm text-slate-500 whitespace-nowrap">Jam selesai</span>
                    <Input type="number" min={0} max={23} className="w-20" placeholder="0–23"
                      {...register('metadata.sla.availability_end')} />
                    <Controller name="metadata.sla.availability_unit" control={form.control}
                      render={({ field }) => (
                        <Select value={field.value} onValueChange={field.onChange}>
                          <SelectTrigger className="w-24"><SelectValue placeholder="Unit" /></SelectTrigger>
                          <SelectContent>
                            <SelectItem value="h">Jam</SelectItem>
                            <SelectItem value="d">Hari</SelectItem>
                          </SelectContent>
                        </Select>
                      )} />
                  </div>
                  {errors.metadata?.sla?.availability_start && <p className="text-xs text-destructive">{errors.metadata.sla.availability_start.message}</p>}
                  {errors.metadata?.sla?.availability_end && <p className="text-xs text-destructive">{errors.metadata.sla.availability_end.message}</p>}
                </div>
                <div className="grid grid-cols-2 gap-4">
                  {/* Frekuensi */}
                  <div className="space-y-1.5">
                    <Label>Frekuensi Update *</Label>
                    <div className="flex gap-2">
                      <Input type="number" min={0} className="w-24" placeholder="Interval"
                        {...register('metadata.sla.frequency')} />
                      <Controller name="metadata.sla.frequency_unit" control={form.control}
                        render={({ field }) => (
                          <Select value={field.value} onValueChange={field.onChange}>
                            <SelectTrigger className="flex-1"><SelectValue placeholder="Unit" /></SelectTrigger>
                            <SelectContent>
                              <SelectItem value="m">Menit</SelectItem>
                              <SelectItem value="h">Jam</SelectItem>
                              <SelectItem value="d">Hari</SelectItem>
                            </SelectContent>
                          </Select>
                        )} />
                    </div>
                    {errors.metadata?.sla?.frequency && <p className="text-xs text-destructive">{errors.metadata.sla.frequency.message}</p>}
                  </div>
                  {/* Retensi */}
                  <div className="space-y-1.5">
                    <Label>Retensi Data *</Label>
                    <div className="flex gap-2">
                      <Input type="number" min="1" placeholder="Jumlah" className="w-24"
                        value={retentionValue} onChange={(e) => setRetentionValue(e.target.value)} />
                      <Select value={retentionUnit} onValueChange={setRetentionUnit}>
                        <SelectTrigger className="flex-1"><SelectValue /></SelectTrigger>
                        <SelectContent>
                          {withCurrentValue(RETENTION_UNITS, retentionUnit).map(u => <SelectItem key={u} value={u} className="capitalize">{u}</SelectItem>)}
                        </SelectContent>
                      </Select>
                    </div>
                    {errors.metadata?.sla?.retention && <p className="text-xs text-destructive">{errors.metadata.sla.retention.message}</p>}
                  </div>
                </div>
                {/* Cron opsional */}
                <div className="space-y-1.5">
                  <Label>Jadwal Cron <span className="text-slate-400 text-xs">(opsional)</span></Label>
                  <Input placeholder="Contoh: 0 6 * * *" {...register('metadata.sla.frequency_cron')} />
                  {errors.metadata?.sla?.frequency_cron && <p className="text-xs text-destructive">{errors.metadata.sla.frequency_cron.message}</p>}
                </div>
              </CardContent>
            </Card>
        )}

        {/* ── Step 2: Pemangku Kepentingan ─────────────────────────── */}
        {step === 2 && (
          <div className="space-y-4">
            <Card>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="text-base">Pemangku Kepentingan</CardTitle>
                    <CardDescription>Orang-orang yang terlibat dalam kontrak ini</CardDescription>
                  </div>
                  <Button type="button" variant="outline" size="sm"
                    onClick={() => addStakeholder({ name: '', role: '', email: '', username: undefined, date_in: new Date().toISOString().slice(0, 10), date_out: '' })}>
                    <Plus size={14} className="mr-1" />Tambah
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="p-3 bg-amber-50 border border-amber-200 rounded-lg">
                  <p className="text-sm text-amber-800">
                    <strong>Wajib:</strong> minimal 1 pemangku kepentingan dengan peran <strong>Consumer</strong> atau <strong>Producer</strong> agar tim terkait dapat melihat kontrak.
                  </p>
                </div>
                {stakeholders.length === 0 && (
                  <p className="text-sm text-muted-foreground text-center py-4">Belum ada pemangku kepentingan. Klik &quot;Tambah&quot; untuk menambah.</p>
                )}
                {stakeholders.map((field, i) => {
                  const usernameVal = watch(`metadata.stakeholders.${i}.username`) ?? ''
                  const role = watch(`metadata.stakeholders.${i}.role`) ?? ''
                  const needsUsername = role === 'owner' || role === 'producer' || role === 'consumer'
                  return (
                  <div key={field.id} className="space-y-2 p-3 bg-slate-50 rounded-lg relative">
                    <div className="grid grid-cols-3 gap-3">
                    <div className="space-y-1">
                      <Label className="text-xs">Nama *</Label>
                      <Input placeholder="Nama lengkap" className="h-8 text-xs" {...register(`metadata.stakeholders.${i}.name`)} />
                    </div>
                    <div className="space-y-1">
                      <Label className="text-xs">Peran *</Label>
                      <Select
                        value={role}
                        onValueChange={(v) => {
                          setValue(`metadata.stakeholders.${i}.role`, v)
                        }}
                      >
                        <SelectTrigger className="h-8 text-xs"><SelectValue placeholder="Pilih peran" /></SelectTrigger>
                        <SelectContent>
                          {STAKEHOLDER_ROLE_GROUPS.map(g => (
                            <SelectGroup key={g.group}>
                              <SelectLabel className="text-xs">{g.group}</SelectLabel>
                              {g.items.map(r => (
                                <SelectItem key={r.value} value={r.value} className="text-xs">{r.label}</SelectItem>
                              ))}
                            </SelectGroup>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div className="space-y-1">
                      <Label className="text-xs">Email *</Label>
                      <div className="flex gap-1">
                        <Input placeholder="email@domain.com" className="h-8 text-xs" {...register(`metadata.stakeholders.${i}.email`)} />
                        <Button type="button" variant="ghost" size="icon" className="h-8 w-8 text-red-400 hover:text-red-600 hover:bg-red-50 shrink-0"
                          onClick={() => removeStakeholder(i)}>
                          <Trash2 size={13} />
                        </Button>
                      </div>
                      {errors.metadata?.stakeholders?.[i]?.email && <p className="text-xs text-destructive mt-1">{errors.metadata.stakeholders[i]?.email?.message}</p>}
                    </div>
                    </div>
                    <div className="space-y-1">
                      <Label className="text-xs flex items-center gap-1.5">
                        Akun User
                        {needsUsername
                          ? <span className="text-[10px] uppercase font-medium text-amber-600 bg-amber-50 border border-amber-200 px-1 py-0.5 rounded">wajib untuk approver</span>
                          : <span className="text-[10px] text-muted-foreground">opsional</span>}
                      </Label>
                      <Select
                        value={usernameVal || '__none__'}
                        onValueChange={(v) => {
                          const newUsername = v === '__none__' ? undefined : v
                          setValue(`metadata.stakeholders.${i}.username`, newUsername)
                        }}
                      >
                        <SelectTrigger className="h-8 text-xs"><SelectValue placeholder="Pilih akun" /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="__none__" className="text-xs italic text-muted-foreground">— Tidak terkait akun —</SelectItem>
                          {userOptions.map(u => (
                            <SelectItem key={u.username} value={u.username} className="text-xs">
                              {u.name} <span className="text-muted-foreground">@{u.username}</span>
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                      {needsUsername && !usernameVal && (
                        <p className="text-[11px] text-amber-700">Tanpa akun, stakeholder ini tidak dihitung sebagai approver Owner/Producer/Consumer.</p>
                      )}
                    </div>
                    {/* #114 T1.3 — Tanggal in/out */}
                    <div className="grid grid-cols-2 gap-3">
                      <div className="space-y-1">
                        <Label className="text-xs">Tanggal Mulai *</Label>
                        <Input type="date" className="h-8 text-xs" {...register(`metadata.stakeholders.${i}.date_in`)} />
                      </div>
                      <div className="space-y-1">
                        <Label className="text-xs">Tanggal Berakhir <span className="text-muted-foreground font-normal">(opsional)</span></Label>
                        <Input type="date" className="h-8 text-xs" {...register(`metadata.stakeholders.${i}.date_out`)} />
                        {errors.metadata?.stakeholders?.[i]?.date_out && <p className="text-xs text-destructive">{errors.metadata.stakeholders[i]?.date_out?.message}</p>}
                      </div>
                    </div>
                  </div>
                  )
                })}
              </CardContent>
            </Card>

            {/* Konsumen — documentary (ADR-0007): catatan siapa memakai data &
                untuk apa. BUKAN access-control (itu dari stakeholders). */}
            <Card>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="text-base">Konsumen (Dokumentasi)</CardTitle>
                    <CardDescription>Catatan siapa memakai data ini &amp; untuk apa — opsional, tidak memengaruhi akses kontrak.</CardDescription>
                  </div>
                  <Button type="button" variant="outline" size="sm"
                    onClick={() => addConsumer({ name: '', use_case: '' })}>
                    <Plus size={14} className="mr-1" />Tambah
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                {consumers.length === 0 && (
                  <p className="text-sm text-muted-foreground text-center py-4">Belum ada konsumen terdokumentasi. Opsional — klik &quot;Tambah&quot; untuk mencatat pemakai data.</p>
                )}
                {consumers.map((field, i) => (
                  <div key={field.id} className="border rounded-lg p-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-medium text-muted-foreground">Konsumen #{i + 1}</span>
                      <Button type="button" variant="ghost" size="sm" className="h-7 px-2"
                        onClick={() => removeConsumer(i)}>
                        <Trash2 size={13} />
                      </Button>
                    </div>
                    <div className="space-y-1">
                      <Label className="text-xs">Nama Konsumen *</Label>
                      <Input className="h-8 text-xs" placeholder="mis. Tim Analitik"
                        {...register(`metadata.consumer.${i}.name`)} />
                      {errors.metadata?.consumer?.[i]?.name && <p className="text-xs text-destructive">{errors.metadata.consumer[i]?.name?.message}</p>}
                    </div>
                    <div className="space-y-1">
                      <Label className="text-xs">Kegunaan <span className="text-muted-foreground font-normal">(opsional)</span></Label>
                      <Textarea className="text-xs" rows={2} placeholder="mis. menggabungkan dataset dengan data transaksi untuk analisis riwayat pembelian"
                        {...register(`metadata.consumer.${i}.use_case`)} />
                    </div>
                  </div>
                ))}
              </CardContent>
            </Card>
          </div>
        )}

        {/* ── Step 3: Model / Struktur Data ────────────────────────── */}
        {step === 3 && (
          <div className="space-y-4">
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle className="text-base">Struktur Data (Model)</CardTitle>
                  <CardDescription>Definisikan kolom-kolom dalam data contract ini</CardDescription>
                </div>
                <Button type="button" variant="outline" size="sm"
                  onClick={() => addColumn({ column: '', business_name: '', logical_type: '', physical_type: '', description: '', is_primary: false, is_nullable: true, is_partition: false, is_clustered: false, is_pii: false, is_audit: false, is_mandatory: false, quality: [] })}>
                  <Plus size={14} className="mr-1" />Tambah Kolom
                </Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {columns.length === 0 && (
                <p className="text-sm text-muted-foreground text-center py-6">Belum ada kolom. Klik &quot;Tambah Kolom&quot; untuk menambah.</p>
              )}
              {columns.map((field, i) => (
                <div key={field.id} className="p-4 border rounded-lg space-y-3 bg-slate-50">
                  <div className="flex items-center justify-between">
                    <Badge variant="outline" className="font-mono text-xs">Kolom {i + 1}</Badge>
                    <Button type="button" variant="ghost" size="icon" className="h-7 w-7 text-red-400 hover:text-red-600 hover:bg-red-50"
                      onClick={() => removeColumn(i)}>
                      <Trash2 size={13} />
                    </Button>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div className="space-y-1">
                      <Label className="text-xs">Nama Kolom *</Label>
                      <Input placeholder="column_name" className="h-8 text-xs font-mono" {...register(`model.${i}.column`)} />
                      {errors.model?.[i]?.column && <p className="text-xs text-destructive">{errors.model[i]?.column?.message}</p>}
                    </div>
                    <div className="space-y-1">
                      <Label className="text-xs">Nama Bisnis</Label>
                      <Input placeholder="Nama ramah pengguna" className="h-8 text-xs" {...register(`model.${i}.business_name`)} />
                    </div>
                  </div>
                  <TooltipProvider delayDuration={150}>
                    <div className="grid grid-cols-2 gap-3">
                      <div className="space-y-1">
                        <div className="flex items-center gap-1.5">
                          <Label className="text-xs">Tipe Data Bisnis *</Label>
                          <Tooltip>
                            <TooltipTrigger asChild>
                              <button type="button" aria-label="Penjelasan Tipe Data Bisnis"
                                className="text-slate-400 hover:text-slate-700 focus:outline-none focus:ring-2 focus:ring-slate-300 rounded">
                                <Info className="h-3.5 w-3.5" />
                              </button>
                            </TooltipTrigger>
                            <TooltipContent side="top" className="max-w-xs">{DATA_TYPE_HELP.logical.tooltip}</TooltipContent>
                          </Tooltip>
                        </div>
                        <Input placeholder="Contoh: Tanggal, Nama, Nilai..." className="h-8 text-xs" {...register(`model.${i}.logical_type`)} />
                        {errors.model?.[i]?.logical_type && <p className="text-[10px] text-destructive">{errors.model[i]?.logical_type?.message}</p>}
                        <p className="text-[10px] text-muted-foreground">{DATA_TYPE_HELP.logical.examples}</p>
                      </div>
                      <div className="space-y-1">
                        <div className="flex items-center gap-1.5">
                          <Label className="text-xs">Tipe Data Teknis *</Label>
                          <Tooltip>
                            <TooltipTrigger asChild>
                              <button type="button" aria-label="Penjelasan Tipe Data Teknis"
                                className="text-slate-400 hover:text-slate-700 focus:outline-none focus:ring-2 focus:ring-slate-300 rounded">
                                <Info className="h-3.5 w-3.5" />
                              </button>
                            </TooltipTrigger>
                            <TooltipContent side="top" className="max-w-xs">{DATA_TYPE_HELP.physical.tooltip}</TooltipContent>
                          </Tooltip>
                        </div>
                        <Input placeholder="Contoh: VARCHAR(255), INT, DATE..." className="h-8 text-xs font-mono" {...register(`model.${i}.physical_type`)} />
                        {errors.model?.[i]?.physical_type && <p className="text-[10px] text-destructive">{errors.model[i]?.physical_type?.message}</p>}
                        <p className="text-[10px] text-muted-foreground">{DATA_TYPE_HELP.physical.examples}</p>
                      </div>
                    </div>
                  </TooltipProvider>
                  <div className="space-y-1">
                    <Label className="text-xs">Deskripsi *</Label>
                    <Input placeholder="Penjelasan singkat kolom ini" className="h-8 text-xs" {...register(`model.${i}.description`)} />
                    {errors.model?.[i]?.description && <p className="text-[10px] text-destructive">{errors.model[i]?.description?.message}</p>}
                  </div>
                  <TooltipProvider delayDuration={150}>
                    <div className="flex gap-6 flex-wrap">
                      {([
                        { key: 'is_primary', label: 'Primary Key' },
                        { key: 'is_nullable', label: 'Nullable' },
                        { key: 'is_partition', label: 'Partisi' },
                        { key: 'is_clustered', label: 'Cluster' },
                        { key: 'is_pii', label: 'Data PII' },
                        { key: 'is_audit', label: 'Audit' },
                        { key: 'is_mandatory', label: 'Wajib' },
                      ] as const).map(({ key, label }) => (
                        <div key={key} className="flex items-center gap-2">
                          <Checkbox
                            id={`${field.id}-${key}`}
                            checked={!!watch(`model.${i}.${key}`)}
                            onCheckedChange={(v) => setValue(`model.${i}.${key}`, !!v)}
                          />
                          <Label htmlFor={`${field.id}-${key}`} className="text-xs font-normal cursor-pointer">{label}</Label>
                          <Tooltip>
                            <TooltipTrigger asChild>
                              <button
                                type="button"
                                aria-label={`Penjelasan ${label}`}
                                className="text-slate-400 hover:text-slate-700 focus:outline-none focus:ring-2 focus:ring-slate-300 rounded"
                              >
                                <Info className="h-3.5 w-3.5" />
                              </button>
                            </TooltipTrigger>
                            <TooltipContent side="top">
                              {COLUMN_FLAG_HELP[key]?.description ?? label}
                            </TooltipContent>
                          </Tooltip>
                        </div>
                      ))}
                    </div>
                  </TooltipProvider>
                  {/* #162 / ADR-0009 — Makna Bisnis: opsional, tertutup by default agar
                      form kolom tidak makin panjang untuk yang tidak memakainya. */}
                  <details className="rounded-md border bg-white">
                    <summary className="cursor-pointer select-none px-3 py-2 text-xs font-medium text-slate-600 hover:text-slate-900">
                      Makna Bisnis <span className="font-normal text-muted-foreground">(opsional)</span>
                      {(watch(`model.${i}.semantic.entity`) || watch(`model.${i}.semantic.concept`)) && (
                        <Badge variant="secondary" className="ml-2 text-[10px] font-normal">
                          {[watch(`model.${i}.semantic.entity`), watch(`model.${i}.semantic.concept`)]
                            .filter(Boolean)
                            .join('.')}
                        </Badge>
                      )}
                    </summary>
                    <TooltipProvider delayDuration={150}>
                      <div className="space-y-3 border-t px-3 py-3">
                        <p className="text-[10px] text-muted-foreground">
                          Membantu sistem mengenali kolom yang mewakili konsep bisnis sama di kontrak berbeda.
                          Deskripsi di atas tetap untuk dibaca manusia — bagian ini untuk dibaca mesin.
                        </p>
                        <div className="grid grid-cols-2 gap-3">
                          {([
                            { key: 'entity', label: 'Entitas Bisnis', placeholder: 'Contoh: Customer, Product' },
                            { key: 'concept', label: 'Konsep', placeholder: 'Contoh: Identifier, FullName' },
                            { key: 'glossary', label: 'Referensi Glosarium', placeholder: 'Contoh: CUSTOMER.ID' },
                          ] as const).map(({ key, label, placeholder }) => (
                            <div key={key} className="space-y-1">
                              <div className="flex items-center gap-1.5">
                                <Label className="text-xs">{label}</Label>
                                <Tooltip>
                                  <TooltipTrigger asChild>
                                    <button type="button" aria-label={`Penjelasan ${label}`}
                                      className="text-slate-400 hover:text-slate-700 focus:outline-none focus:ring-2 focus:ring-slate-300 rounded">
                                      <Info className="h-3.5 w-3.5" />
                                    </button>
                                  </TooltipTrigger>
                                  <TooltipContent side="top" className="max-w-xs">{SEMANTIC_HELP[key]?.description}</TooltipContent>
                                </Tooltip>
                              </div>
                              <Input placeholder={placeholder} className="h-8 text-xs"
                                {...register(`model.${i}.semantic.${key}`)} />
                            </div>
                          ))}
                          <div className="space-y-1">
                            <div className="flex items-center gap-1.5">
                              <Label className="text-xs">Klasifikasi Data</Label>
                              <Tooltip>
                                <TooltipTrigger asChild>
                                  <button type="button" aria-label="Penjelasan Klasifikasi Data"
                                    className="text-slate-400 hover:text-slate-700 focus:outline-none focus:ring-2 focus:ring-slate-300 rounded">
                                    <Info className="h-3.5 w-3.5" />
                                  </button>
                                </TooltipTrigger>
                                <TooltipContent side="top" className="max-w-xs">{SEMANTIC_HELP.classification?.description}</TooltipContent>
                              </Tooltip>
                            </div>
                            <Select
                              value={watch(`model.${i}.semantic.classification`) || ''}
                              onValueChange={(v) => setValue(`model.${i}.semantic.classification`, v)}
                            >
                              <SelectTrigger className="h-8 text-xs">
                                <SelectValue placeholder="Belum ditentukan" />
                              </SelectTrigger>
                              <SelectContent>
                                {SEMANTIC_CLASSIFICATIONS.map(opt => (
                                  <SelectItem key={opt.value} value={opt.value} className="text-xs">{opt.label}</SelectItem>
                                ))}
                              </SelectContent>
                            </Select>
                            {watch(`model.${i}.semantic.classification`) && (
                              <button type="button" className="text-[10px] text-muted-foreground underline hover:text-slate-700"
                                onClick={() => setValue(`model.${i}.semantic.classification`, '')}>
                                Bersihkan pilihan
                              </button>
                            )}
                          </div>
                        </div>
                        <div className="flex items-center gap-2">
                          <Checkbox
                            id={`${field.id}-canonical`}
                            checked={!!watch(`model.${i}.semantic.canonical`)}
                            onCheckedChange={(v) => setValue(`model.${i}.semantic.canonical`, !!v)}
                          />
                          <Label htmlFor={`${field.id}-canonical`} className="text-xs font-normal cursor-pointer">Acuan Utama</Label>
                          <Tooltip>
                            <TooltipTrigger asChild>
                              <button type="button" aria-label="Penjelasan Acuan Utama"
                                className="text-slate-400 hover:text-slate-700 focus:outline-none focus:ring-2 focus:ring-slate-300 rounded">
                                <Info className="h-3.5 w-3.5" />
                              </button>
                            </TooltipTrigger>
                            <TooltipContent side="top" className="max-w-xs">{SEMANTIC_HELP.canonical?.description}</TooltipContent>
                          </Tooltip>
                        </div>
                      </div>
                    </TooltipProvider>
                  </details>
                </div>
              ))}
            </CardContent>
          </Card>
          <QualityRulesEditor
            contractNumber={watch('contract_number')}
            columns={watch('model') ?? []}
            datasetRules={watch('metadata.quality') ?? []}
            columnRules={Object.fromEntries(
              (watch('model') ?? []).map((col: any) => [col.column, col.quality ?? []])
            )}
            onSave={(dsRules, colRulesMap) => {
              setValue('metadata.quality', dsRules)
              const currentModel = form.getValues('model') ?? []
              currentModel.forEach((col, i) => {
                setValue(`model.${i}.quality` as any, colRulesMap[col.column] ?? [])
              })
              toast.success('Aturan kualitas berhasil diperbarui')
            }}
            userMode={isBusinessUser(userRole) ? 'biz' : 'eng'}
            canSwitchMode={userRole === 'admin' || userRole === 'root'}
          />
          </div>
        )}

        {/* ── Step 4: Koneksi (Port) ───────────────────────────────── */}
        {step === 4 && (
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle className="text-base">Koneksi (Port)</CardTitle>
                  <CardDescription>Sumber atau tujuan data contract — opsional</CardDescription>
                </div>
                <Button type="button" variant="outline" size="sm"
                  onClick={() => addPort({ object: '', properties: [] })}>
                  <Plus size={14} className="mr-1" />Tambah Port
                </Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {ports.length === 0 && (
                <p className="text-sm text-muted-foreground text-center py-6">
                  Belum ada koneksi. Opsional — klik &quot;Tambah Port&quot; bila kontrak punya sumber/tujuan data.
                </p>
              )}
              {ports.map((portField, i) => {
                // properties (nested array) dikelola via watch+setValue —
                // useFieldArray dengan nama dinamis dilarang (lihat AGENTS.md).
                const props = watch(`ports.${i}.properties`) ?? []
                return (
                  <div key={portField.id} className="p-4 border rounded-lg space-y-3 bg-slate-50">
                    <div className="flex items-center justify-between">
                      <div className="space-y-1 flex-1 mr-4">
                        <Label className="text-xs">Nama Objek *</Label>
                        <Input placeholder="Contoh: schema.table_name" className="h-8 text-xs font-mono"
                          {...register(`ports.${i}.object`)} />
                      </div>
                      <Button type="button" variant="ghost" size="icon"
                        className="h-7 w-7 text-red-400 hover:text-red-600 hover:bg-red-50 mt-5"
                        onClick={() => removePort(i)}>
                        <Trash2 size={13} />
                      </Button>
                    </div>
                    <div className="space-y-2">
                      <div className="flex items-center justify-between">
                        <Label className="text-xs text-muted-foreground">Properties</Label>
                        <Button type="button" variant="ghost" size="sm" className="h-6 text-xs"
                          onClick={() => setValue(`ports.${i}.properties`, [...props, { name: '', value: '' }])}>
                          <Plus size={11} className="mr-1" />Tambah
                        </Button>
                      </div>
                      {props.length === 0 && (
                        <p className="text-[11px] text-muted-foreground">Belum ada properti.</p>
                      )}
                      {props.map((_, j) => (
                        <div key={j} className="flex gap-2">
                          <Input placeholder="nama" className="h-7 text-xs"
                            {...register(`ports.${i}.properties.${j}.name`)} />
                          <Input placeholder="nilai" className="h-7 text-xs"
                            {...register(`ports.${i}.properties.${j}.value`)} />
                          <Button type="button" variant="ghost" size="icon" className="h-7 w-7 text-red-400 shrink-0"
                            onClick={() => setValue(`ports.${i}.properties`, props.filter((_, k) => k !== j))}>
                            <Trash2 size={11} />
                          </Button>
                        </div>
                      ))}
                    </div>
                  </div>
                )
              })}
            </CardContent>
          </Card>
        )}

        {/* ── Step 5: Review ───────────────────────────────────────── */}
        {step === 5 && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Tinjauan Sebelum Simpan</CardTitle>
              <CardDescription>Periksa seluruh isi kontrak di bawah sebelum menyimpan</CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              <ContractReview data={watch()} retentionValue={retentionValue} retentionUnit={retentionUnit} />
              <div className="p-3 bg-amber-50 border border-amber-200 rounded-lg">
                <p className="text-sm text-amber-800">
                  Pastikan semua informasi sudah benar sebelum menyimpan. Kontrak yang sudah disimpan tidak dapat diedit melalui antarmuka ini.
                </p>
              </div>
            </CardContent>
          </Card>
        )}

        {/* ── Navigation ───────────────────────────────────────────── */}
        <div className="flex justify-between mt-6">
          <Button type="button" variant="outline" onClick={() => step === 0 ? router.back() : setStep(s => s - 1)}>
            <ChevronLeft size={16} className="mr-1" />
            {step === 0 ? 'Batal' : 'Sebelumnya'}
          </Button>

          {/* key wajib berbeda: tanpa key React pakai ulang DOM node tombol
              yang sama untuk kedua cabang ternary. nextStep async → setStep
              resolve di microtask SELAMA event klik, menambal atribut type
              dari button ke submit sebelum browser proses default action →
              form ter-submit. key terpisah memaksa DOM node berbeda;
              preventDefault menetralkan default action bila timing lolos. */}
          {step < STEPS.length - 1 ? (
            <Button key="nav-next" type="button" onClick={(e) => { e.preventDefault(); nextStep() }}>
              Selanjutnya <ChevronRight size={16} className="ml-1" />
            </Button>
          ) : (
            <Button key="nav-submit" type="submit" disabled={isSubmitting}>
              {isSubmitting && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {isSubmitting ? 'Menyimpan...' : 'Simpan Kontrak'}
            </Button>
          )}
        </div>
      </form>
    </div>
  )
}

