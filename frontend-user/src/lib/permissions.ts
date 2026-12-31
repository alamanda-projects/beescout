import type { Contract } from '@/types/contract'
import type { User } from '@/types/user'

// Sama dengan aturan /datacontract/update: admin/root boleh, user lain hanya
// pembuat atau pengelola kontrak (created_by / managers).
export function canEditContract(
  user: User | null | undefined,
  contract: Contract | null | undefined,
): boolean {
  if (!user || !contract) return false
  if (user.group_access === 'admin' || user.group_access === 'root') return true
  if (contract.created_by && contract.created_by === user.client_id) return true
  return (contract.managers ?? []).includes(user.client_id)
}
