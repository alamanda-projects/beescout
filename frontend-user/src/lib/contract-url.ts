export function contractPath(cn: string, suffix = ''): string {
  return `/contracts/${encodeURIComponent(cn)}${suffix}`
}

export function contractNumberFromParam(param: string): string {
  try {
    return decodeURIComponent(param)
  } catch {
    return param
  }
}
