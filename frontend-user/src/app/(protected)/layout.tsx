'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { usePathname } from 'next/navigation'
import { Sidebar } from '@/components/layout/sidebar'
import { Header } from '@/components/layout/header'

export default function ProtectedLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname()
  const [menuOpen, setMenuOpen] = useState(false)
  const menuButtonRef = useRef<HTMLButtonElement>(null)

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

  return (
    <div className="flex h-screen bg-slate-50 overflow-hidden relative">
      <Sidebar open={menuOpen} onClose={closeMenu} />
      <div className="flex flex-col flex-1 min-w-0">
        <Header menuOpen={menuOpen} onOpenMenu={openMenu} menuButtonRef={menuButtonRef} />
        <main className="flex-1 overflow-y-auto p-4 md:p-6">{children}</main>
      </div>
    </div>
  )
}
