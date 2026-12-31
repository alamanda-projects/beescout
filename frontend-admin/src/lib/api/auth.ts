import { apiClient } from './client'
import { clearSessionCache } from '@/lib/session-cache'
import type { User, SAKey } from '@/types/user'

export async function login(username: string, password: string) {
  const res = await apiClient.post('/login', { username, password })
  await clearSessionCache()
  return res.data
}

export async function getSetupStatus(): Promise<{ setup_complete: boolean }> {
  const res = await apiClient.get('/setup/status')
  return res.data
}

export async function createRootAccount(data: {
  username: string
  password: string
  name: string
  import_sample_contracts: boolean
  import_catalog_rules: boolean
}) {
  const res = await apiClient.post('/setup', data)
  return res.data
}

export async function logout() {
  try {
    await apiClient.post('/logout')
  } finally {
    await clearSessionCache()
  }
}

export async function getMe(): Promise<User> {
  const res = await apiClient.get('/user/me')
  return res.data
}

export async function getSAKeys(): Promise<{ sakeys: SAKey[] }> {
  const res = await apiClient.get('/sakey/lists')
  return res.data
}

export async function createSAKey(scopes: string[]) {
  const params = new URLSearchParams()
  for (const scope of scopes) params.append('scope', scope)
  const query = params.toString()
  const res = await apiClient.post(`/sakey/create${query ? `?${query}` : ''}`)
  return res.data
}

export async function revokeSAKey(clientId: string) {
  const res = await apiClient.delete(`/sakey/${encodeURIComponent(clientId)}`)
  return res.data
}
