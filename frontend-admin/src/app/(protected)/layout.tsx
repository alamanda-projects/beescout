'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { usePathname, useRouter } from 'next/navigation'
import { useQuery } from '@tanstack/react-query'
import { getMe, logout } from '@/lib/api/auth'
import { Sidebar } from '@/components/layout/sidebar'
import { Header } from '@/components/layout/header'
import { Skeleton } from '@/components/ui/skeleton'
import { ShieldX } from 'lucide-react'

const ADMIN_ROLES = ['admin', 'root']

export default function AdminProtectedLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter()
  const pathname = usePathname()
  const [menuOpen, setMenuOpen] = useState(false)
  const menuButtonRef = useRef<HTMLButtonElement>(null)
  const { data: user, isLoading, isError } = useQuery({
    queryKey: ['me'],
    queryFn: getMe,
    retry: 1,
  })

  const openMenu = useCallback(() => setMenuOpen(true), [])
  const closeMenu = useCallback((restoreFocus = false) => {
    setMenuOpen(false)
    if (restoreFocus) menuButtonRef.current?.focus()
  }, [])

  // Pindah halaman menutup panel menu di layar sempit.
  useEffect(() => {
    setMenuOpen(false)
  }, [pathname])

  // Layar melebar ke desktop: kembali ke tampilan biasa tanpa latar gelap tertinggal.
  useEffect(() => {
    const desktop = window.matchMedia('(min-width: 768px)')
    const handleChange = (event: MediaQueryListEvent) => {
      if (event.matches) setMenuOpen(false)
    }
    desktop.addEventListener('change', handleChange)
    return () => desktop.removeEventListener('change', handleChange)
  }, [])

  useEffect(() => {
    if (isLoading) return
    if (isError) {
      logout().catch(() => {}).finally(() => router.replace('/login'))
      return
    }
    if (user && !ADMIN_ROLES.includes(user.group_access)) {
      logout().catch(() => {}).finally(() => router.replace('/login?error=forbidden'))
    }
  }, [user, isLoading, isError, router])

  if (isLoading || (!user && !isError)) {
    return (
      <div className="flex h-screen bg-slate-50 overflow-hidden">
        <div className="hidden md:block w-60 bg-slate-900 shrink-0" />
        <div className="flex flex-col flex-1 p-8 gap-4">
          <Skeleton className="h-8 w-48" />
          <Skeleton className="h-32 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      </div>
    )
  }

  if (isError || !user || !ADMIN_ROLES.includes(user.group_access)) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50">
        <div className="text-center">
          <ShieldX size={48} className="mx-auto text-red-400 mb-4" />
          <h2 className="text-lg font-semibold text-slate-800">Akses Ditolak</h2>
          <p className="text-sm text-muted-foreground mt-1">Halaman ini hanya untuk admin dan root.</p>
        </div>
      </div>
    )
  }

  // Border merah tebal mengelilingi viewport admin sebagai visual cue —
  // mencegah operator salah mengira sedang berada di user panel saat
  // multitasking antar tab (issue #48).
  // Pakai box-shadow inset (ring) selain border tebal supaya tetap kelihatan
  // walau viewport browser memotong sebagian edge — lebih bulletproof
  // dibanding border saja.
  return (
    <div className="flex h-screen bg-slate-50 overflow-hidden border-8 border-red-600 shadow-[inset_0_0_0_2px_#7f1d1d] relative">
      <Sidebar open={menuOpen} onClose={closeMenu} />
      <div className="flex flex-col flex-1 min-w-0">
        <Header menuOpen={menuOpen} onOpenMenu={openMenu} menuButtonRef={menuButtonRef} />
        <main className="flex-1 overflow-y-auto p-4 md:p-6">{children}</main>
      </div>
    </div>
  )
}
