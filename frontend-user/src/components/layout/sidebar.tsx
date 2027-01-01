'use client'

import { useEffect, useRef } from 'react'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { LayoutDashboard, FileText, User, ClipboardList, Puzzle, X } from 'lucide-react'
import { cn } from '@/lib/utils'

export const SIDEBAR_ID = 'sidebar-menu'

const navItems = [
  { href: '/',          label: 'Dashboard',      icon: LayoutDashboard },
  { href: '/contracts', label: 'Data Contract',  icon: FileText },
  { href: '/catalog',   label: 'Katalog Aturan', icon: Puzzle },
  { href: '/approvals', label: 'Pengajuan Saya', icon: ClipboardList },
  { href: '/profile',   label: 'Profil Saya',    icon: User },
]

interface SidebarProps {
  /** Status buka/tutup panel di layar sempit; dipegang oleh layout. */
  open: boolean
  /** Tutup panel. `restoreFocus` mengembalikan fokus ke tombol menu di header. */
  onClose: (restoreFocus?: boolean) => void
}

export function Sidebar({ open, onClose }: SidebarProps) {
  const pathname = usePathname()
  const panelRef = useRef<HTMLElement>(null)
  const closeButtonRef = useRef<HTMLButtonElement>(null)

  // Panel layar sempit: fokus masuk ke panel, Escape menutup, dan Tab berputar
  // di dalam panel supaya tidak keluar ke isi halaman di belakangnya.
  useEffect(() => {
    if (!open) return
    closeButtonRef.current?.focus()

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose(true)
        return
      }
      if (event.key !== 'Tab') return

      const panel = panelRef.current
      if (!panel) return
      const focusables = Array.from(
        panel.querySelectorAll<HTMLElement>('a[href], button:not([disabled])')
      )
      if (focusables.length === 0) return

      const first = focusables[0]
      const last = focusables[focusables.length - 1]
      const active = document.activeElement
      if (event.shiftKey) {
        if (active === first || !panel.contains(active)) {
          event.preventDefault()
          last.focus()
        }
      } else if (active === last || !panel.contains(active)) {
        event.preventDefault()
        first.focus()
      }
    }

    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [open, onClose])

  return (
    <>
      {open && (
        <div
          className="absolute inset-0 z-40 bg-black/50 md:hidden"
          aria-hidden="true"
          onClick={() => onClose(true)}
        />
      )}
      <aside
        ref={panelRef}
        id={SIDEBAR_ID}
        role={open ? 'dialog' : undefined}
        aria-modal={open ? true : undefined}
        aria-label={open ? 'Menu navigasi' : undefined}
        className={cn(
          'w-60 bg-slate-900 text-white flex-col h-full shrink-0',
          open
            ? 'flex absolute inset-y-0 left-0 z-50 md:static md:z-auto'
            : 'hidden md:flex'
        )}
      >
        {/* Brand */}
        <div className="px-6 py-5 border-b border-slate-700/60">
          <div className="flex items-center gap-2">
            <span className="text-2xl">🐝</span>
            <div>
              <h1 className="text-base font-bold leading-tight">BeeScout</h1>
              <p className="text-slate-400 text-xs">Data Contract Manager</p>
            </div>
            <button
              ref={closeButtonRef}
              type="button"
              onClick={() => onClose(true)}
              aria-label="Tutup menu"
              className="ml-auto md:hidden inline-flex h-8 w-8 items-center justify-center rounded-lg text-slate-400 hover:bg-slate-800 hover:text-white"
            >
              <X size={18} />
            </button>
          </div>
        </div>

        {/* Navigation */}
        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-0.5">
          {navItems.map(({ href, label, icon: Icon }) => {
            const isActive =
              href === '/' ? pathname === '/' : pathname.startsWith(href)
            return (
              <Link
                key={href}
                href={href}
                onClick={() => onClose(false)}
                className={cn(
                  'flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors',
                  isActive
                    ? 'bg-indigo-600 text-white'
                    : 'text-slate-400 hover:text-white hover:bg-slate-800'
                )}
              >
                <Icon size={17} />
                {label}
              </Link>
            )
          })}
        </nav>

        {/* Footer */}
        <div className="px-6 py-4 border-t border-slate-700/60">
          <p className="text-slate-500 text-xs">v0.1.0</p>
        </div>
      </aside>
    </>
  )
}
