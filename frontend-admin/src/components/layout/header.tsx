'use client'

import { useQuery } from '@tanstack/react-query'
import { useRouter } from 'next/navigation'
import { getMe, logout } from '@/lib/api/auth'
import { Button } from '@/components/ui/button'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem,
  DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { ChevronDown, LogOut, Menu, User } from 'lucide-react'
import { ROLE_LABELS } from '@/types/user'
import { toast } from 'sonner'
import { SIDEBAR_ID } from '@/components/layout/sidebar'

interface HeaderProps {
  menuOpen: boolean
  onOpenMenu: () => void
  menuButtonRef: React.RefObject<HTMLButtonElement>
}

export function Header({ menuOpen, onOpenMenu, menuButtonRef }: HeaderProps) {
  const router = useRouter()
  const { data: user } = useQuery({ queryKey: ['me'], queryFn: getMe, staleTime: 5 * 60 * 1000 })

  const handleLogout = async () => {
    try {
      await logout()
      router.push('/login')
      router.refresh()
    } catch {
      toast.error('Gagal keluar. Coba lagi.')
    }
  }

  const initials = user?.client_id?.charAt(0)?.toUpperCase() ?? 'A'
  const roleLabel = user?.group_access ? ROLE_LABELS[user.group_access] : ''

  return (
    <header className="h-14 bg-white border-b border-slate-200 flex items-center justify-between px-6 shrink-0">
      <div className="flex items-center gap-2">
        <button
          ref={menuButtonRef}
          type="button"
          onClick={onOpenMenu}
          aria-label="Buka menu"
          aria-expanded={menuOpen}
          aria-controls={SIDEBAR_ID}
          className="md:hidden inline-flex h-9 w-9 items-center justify-center rounded-lg text-slate-600 hover:bg-slate-100 hover:text-slate-900"
        >
          <Menu size={20} />
        </button>
        <Badge variant="warning" className="text-xs">Admin Portal</Badge>
      </div>

      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" className="flex items-center gap-2 h-9 px-2">
            <Avatar className="h-7 w-7">
              <AvatarFallback className="bg-amber-100 text-amber-700 text-xs font-semibold">{initials}</AvatarFallback>
            </Avatar>
            {/* span (bukan div/p): elemen button hanya boleh berisi phrasing
                content — block element memicu hydration mismatch. */}
            <span className="text-left hidden sm:block">
              <span className="block text-sm font-medium leading-none">{user?.client_id ?? '...'}</span>
              {roleLabel && <span className="block text-xs text-muted-foreground mt-0.5">{roleLabel}</span>}
            </span>
            <ChevronDown size={15} className="text-muted-foreground" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-48">
          <DropdownMenuLabel>
            <p className="font-medium">{user?.client_id}</p>
            <p className="text-xs text-muted-foreground font-normal">{user?.data_domain}</p>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem onClick={() => router.push('/profile')}>
            <User className="mr-2 h-4 w-4" /> Profil Saya
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem onClick={handleLogout} className="text-red-600 focus:text-red-600">
            <LogOut className="mr-2 h-4 w-4" /> Keluar
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </header>
  )
}
