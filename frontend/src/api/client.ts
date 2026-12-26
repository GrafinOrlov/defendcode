
export type Role = 'student' | 'teacher' | 'admin'

export interface User {
  id: number
  email: string
  full_name: string
  role: Role
  is_active: boolean
}

export interface LoginData {
  email: string
  password: string
}

export interface RegisterData extends LoginData {
  full_name: string
}

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers)

  headers.set('Accept', 'application/json')

  if (options.body) {
    headers.set('Content-Type', 'application/json')
  }

  if ((options.method ?? 'GET').toUpperCase() !== 'GET') {
    headers.set('X-DefendCode-Request', '1')
  }

  const response = await fetch(`/api/v1${path}`, {
    ...options,
    headers,
    credentials: 'same-origin',
  })

  if (!response.ok) {
    const data = await response.json().catch(() => null)

    let message = 'Не удалось выполнить запрос'

    if (typeof data?.detail === 'string') {
      message = data.detail
    } else if (Array.isArray(data?.detail)) {
      message = 'Проверьте корректность введённых данных'
    }

    throw new ApiError(response.status, message)
  }

  if (response.status === 204) {
    return undefined as T
  }

  return response.json() as Promise<T>
}

export const authApi = {
  login(data: LoginData) {
    return request<User>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  register(data: RegisterData) {
    return request<User>('/auth/register', {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  me() {
    return request<User>('/auth/me')
  },

  logout() {
    return request<void>('/auth/logout', {
      method: 'POST',
    })
  },
}
