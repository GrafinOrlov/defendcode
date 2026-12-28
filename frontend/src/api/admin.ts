import { request } from './client'
import type { Role, User } from './client'

export interface AdminUser extends User {
  created_at: string
}

export interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export interface AuditEntry {
  id: number
  actor_id: number | null
  target_user_id: number | null
  action: string
  source: string
  old_value: Record<string, unknown> | null
  new_value: Record<string, unknown> | null
  created_at: string
}

export type Change =
  | { kind: 'role'; role: Role }
  | { kind: 'status'; active: boolean }

export const roleNames: Record<Role, string> = {
  student: 'Обучающийся',
  teacher: 'Преподаватель',
  admin: 'Администратор',
}

export function listPath(
  resource: 'users' | 'audit',
  filters: Record<string, string>,
  offset: number,
) {
  const query = new URLSearchParams({
    limit: '20',
    offset: String(offset),
  })

  for (const [name, value] of Object.entries(filters)) {
    if (value) query.set(name, value)
  }

  return `/admin/${resource}?${query}`
}

export function changeUser(id: number, change: Change) {
  return request<AdminUser>(
    `/admin/users/${id}/${change.kind}`,
    {
      method: 'PATCH',
      body: JSON.stringify(
        change.kind === 'role'
          ? { role: change.role }
          : { is_active: change.active },
      ),
    },
  )
}
