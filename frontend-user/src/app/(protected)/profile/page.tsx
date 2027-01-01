'use client'

import { useQuery } from '@tanstack/react-query'
import { getMe } from '@/lib/api/auth'
import { SAKeyCard } from '@/components/sakey/SAKeyCard'
import { Card, CardContent } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Skeleton } from '@/components/ui/skeleton'
import { Separator } from '@/components/ui/separator'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { ROLE_LABELS } from '@/types/user'

function InfoRow({ label, value }: { label: string; value?: string | null }) {
  return (
    <div className="flex items-center gap-3 py-2">
      <span className="text-sm text-muted-foreground w-40 shrink-0">{label}</span>
      <span className="text-sm font-medium text-slate-900">{value ?? '-'}</span>
    </div>
  )
}

export default function ProfilePage() {
  const { data: user, isLoading: userLoading } = useQuery({
    queryKey: ['me'],
    queryFn: getMe,
  })

  return (
    <div className="space-y-5 max-w-4xl">
      <div>
        <h2 className="text-xl font-semibold text-slate-900">Profil Saya</h2>
        <p className="text-sm text-muted-foreground mt-1">Informasi akun dan pengaturan</p>
      </div>

      {/* Profile Card */}
      <Card>
        <CardContent className="pt-6">
          {userLoading ? (
            <div className="space-y-3">
              {[1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-8 w-full" />)}
            </div>
          ) : (
            <div className="flex items-start gap-5">
              <Avatar className="h-14 w-14">
                <AvatarFallback className="bg-indigo-100 text-indigo-700 text-xl font-semibold">
                  {user?.client_id?.charAt(0)?.toUpperCase()}
                </AvatarFallback>
              </Avatar>
              <div className="flex-1">
                <div className="flex items-center gap-2 mb-4">
                  <h3 className="text-lg font-semibold">{user?.client_id}</h3>
                  <Badge variant={user?.is_active ? 'success' : 'destructive'}>
                    {user?.is_active ? 'Aktif' : 'Nonaktif'}
                  </Badge>
                </div>
                <Separator className="mb-4" />
                <div className="space-y-0.5">
                  <InfoRow label="Username" value={user?.client_id} />
                  <InfoRow label="Peran" value={ROLE_LABELS[user?.group_access ?? ''] ?? user?.group_access} />
                  <InfoRow label="Domain" value={user?.data_domain} />
                  <InfoRow label="Tipe Akun" value={user?.type === 'user' ? 'Pengguna' : 'Service Account'} />
                </div>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* SA Keys — visible for developer, admin, root */}
      <SAKeyCard role={user?.group_access} />
    </div>
  )
}
