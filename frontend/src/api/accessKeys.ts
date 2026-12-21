import { apiRequest } from './client'

export const permissions = [
  'todos:read', 'todos:create', 'todos:update', 'todos:complete',
  'todos:move', 'todos:delete', 'categories:read',
] as const
export type Permission = typeof permissions[number]
export type Action = 'pause' | 'resume' | 'rotate' | 'revoke' | 'delete'

export interface Policy {
  name: string
  permissions: Permission[]
  category_ids: number[] | null
  allow_uncategorized: boolean
  allow_shared: boolean
  write_scope: 'created_by_self' | 'owned' | 'all'
}

export interface AccessKey extends Policy {
  id: number
  prefix: string
  enabled: boolean
  expires_at: number | null
  last_used_at: number | null
  revoked_at: number | null
}

const path = '/access-keys'
export const listKeys = () => apiRequest<AccessKey[]>(path)
export const createKey = (policy: Policy, days: number) =>
  apiRequest<AccessKey & { secret: string }>(path, {
    method: 'POST', body: { ...policy, expires_in_days: days || null },
  })
export const editKey = (id: number, policy: Policy) =>
  apiRequest<AccessKey>(path + '/' + id, { method: 'PUT', body: policy })
export const changeKey = (id: number, action: Action) =>
  action === 'delete'
    ? apiRequest<void>(path + '/' + id, { method: 'DELETE' })
    : apiRequest<AccessKey & { secret?: string }>(path + '/' + id + '/' + action, { method: 'POST' })
