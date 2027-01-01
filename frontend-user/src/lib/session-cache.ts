import type { QueryClient } from '@tanstack/react-query'

let activeQueryClient: QueryClient | null = null

// Simpan rujukan QueryClient aktif — hanya didaftarkan di browser.
export function registerSessionCache(client: QueryClient) {
  if (typeof window === 'undefined') return
  activeQueryClient = client
}

// Kosongkan cache sesi. Batalkan request yang masih berjalan lebih dulu
// agar hasilnya tidak mengisi cache lagi setelah dibersihkan.
export async function clearSessionCache(): Promise<void> {
  const client = activeQueryClient
  if (!client) return
  try {
    await client.cancelQueries()
  } catch {
    // Kegagalan pembatalan tidak boleh menghalangi pembersihan cache.
  } finally {
    client.clear()
  }
}
