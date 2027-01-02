import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router'

import { ApiError, request } from '../api/client'
import type { Role, User } from '../api/client'

import {
  changeUser,
  listPath,
  roleNames,
} from '../api/admin'

import type {
  AdminUser,
  AuditEntry,
  Change,
  Page,
} from '../api/admin'

import './admin.css'

const actions: Record<string, string> = {
  'moodle.student_linked': 'Сопоставление студента Moodle',
  'moodle.student_unlinked': 'Удаление сопоставления студента',
  'moodle.course_linked': 'Связь группы с курсом Moodle',
  'moodle.course_unlinked': 'Удаление связи группы с Moodle',
  'moodle.connection_checked': 'Проверка подключения Moodle',
  'assignment.created': 'Назначение задания',
  'assignment.cancelled': 'Отмена назначения',
  'user.role_changed': 'Изменение роли',
  'user.status_changed': 'Изменение статуса',
  'auth.login': 'Вход',
  'auth.logout': 'Выход',
  'auth.login_failed': 'Неудачный вход',
  'group.created': 'Создание группы',
  'group.joined': 'Вступление в группу',
  'group.left': 'Выход из группы',
  'group.invite_rotated': 'Смена кода группы',
}

function message(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return 'Сессия недействительна. Обновите страницу и войдите снова.'
    }

    if (error.status === 403) {
      return 'Недостаточно прав. Обновите страницу, чтобы проверить текущую роль.'
    }

    return error.message
  }

  return 'Не удалось связаться с сервером.'
}

function usePage<T>(path: string) {
  const [version, setVersion] = useState(0)

  const [state, setState] = useState<{
    key: string
    data: Page<T> | null
    error: string
  } | null>(null)

  const key = `${path}|${version}`

  useEffect(() => {
    const controller = new AbortController()

    request<Page<T>>(path, {
      signal: controller.signal,
    })
      .then(data => {
        if (!controller.signal.aborted) {
          setState({ key, data, error: '' })
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setState({
            key,
            data: null,
            error: message(error),
          })
        }
      })

    return () => controller.abort()
  }, [path, key])

  const current = state?.key === key ? state : null

  return {
    data: current?.data ?? null,
    error: current?.error ?? '',
    loading: current === null,
    refresh: () => setVersion(n => n + 1),
  }
}

function Pagination({
  page,
  disabled = false,
  onPage,
}: {
  page: Page<unknown>
  disabled?: boolean
  onPage: (offset: number) => void
}) {
  return (
    <div className="admin-row admin-pagination">
      <span className="muted">
        Найдено: {page.total}.
        На этой странице: {page.items.length}.
      </span>

      <div className="admin-actions">
        <button
          type="button"
          className="admin-button"
          disabled={disabled || page.offset === 0}
          onClick={() =>
            onPage(Math.max(0, page.offset - page.limit))
          }
        >
          Назад
        </button>

        <button
          type="button"
          className="admin-button"
          disabled={
            disabled ||
            page.offset + page.limit >= page.total
          }
          onClick={() =>
            onPage(page.offset + page.limit)
          }
        >
          Далее
        </button>
      </div>
    </div>
  )
}

function UserCard({
  account,
  currentId,
  busy,
  onChange,
  onAudit,
}: {
  account: AdminUser
  currentId: number
  busy: boolean
  onChange: (
    account: AdminUser,
    change: Change,
  ) => Promise<void>
  onAudit: (id: number) => void
}) {
  const [role, setRole] = useState<Role>(account.role)
  const own = account.id === currentId

  return (
    <article className="admin-card">
      <div className="admin-row">
        <h3>
          {account.full_name}
          {own ? ' · ваш аккаунт' : ''}
        </h3>

        <span
          className={
            account.is_active
              ? 'accent'
              : 'admin-danger'
          }
        >
          {account.is_active
            ? 'Активен'
            : 'Заблокирован'}
        </span>
      </div>

      <p>
        {account.email} · ID {account.id}
      </p>

      <p className="muted">
        {roleNames[account.role]} · Регистрация:{' '}
        {new Date(
          account.created_at,
        ).toLocaleString('ru-RU')}
      </p>

      <div className="admin-actions">
        <label>
          Новая роль

          <select
            value={role}
            disabled={busy || own}
            onChange={event =>
              setRole(event.target.value as Role)
            }
          >
            {Object.entries(roleNames).map(
              ([value, title]) => (
                <option value={value} key={value}>
                  {title}
                </option>
              ),
            )}
          </select>
        </label>

        <button
          type="button"
          className="admin-button"
          disabled={
            busy || own || role === account.role
          }
          onClick={() => void onChange(account, {
            kind: 'role',
            role,
          })}
        >
          Сохранить роль
        </button>

        <button
          type="button"
          className="admin-button"
          disabled={busy || own}
          onClick={() => void onChange(account, {
            kind: 'status',
            active: !account.is_active,
          })}
        >
          {account.is_active
            ? 'Заблокировать'
            : 'Разблокировать'}
        </button>

        <button
          type="button"
          className="admin-button"
          disabled={busy}
          onClick={() => onAudit(account.id)}
        >
          События
        </button>
      </div>

      {own && (
        <p className="muted">
          Собственную роль и статус здесь менять нельзя.
        </p>
      )}
    </article>
  )
}

function UsersPanel({
  user,
  onAudit,
}: {
  user: User
  onAudit: (id: number) => void
}) {
  const [filters, setFilters] =
    useState<Record<string, string>>({})

  const [offset, setOffset] = useState(0)
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const [notice, setNotice] = useState('')
  const [actionError, setActionError] = useState('')

  const resource = usePage<AdminUser>(
    listPath('users', filters, offset),
  )

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    const form = new FormData(event.currentTarget)

    setFilters({
      search: String(form.get('search') ?? '').trim(),
      role: String(form.get('role') ?? ''),
      is_active: String(form.get('is_active') ?? ''),
    })

    setOffset(0)
    resource.refresh()
  }

  async function change(
    account: AdminUser,
    operation: Change,
  ) {
    if (lock.current || account.id === user.id) {
      return
    }

    const question = operation.kind === 'role'
      ? `Изменить роль ${account.email} на «${roleNames[operation.role]}»?\nСессии пользователя будут завершены. Для новых прав потребуется повторный вход.`
      : operation.active
        ? `Разблокировать ${account.email}? Пользователь снова сможет войти.`
        : `Заблокировать ${account.email}?\nСессии будут завершены. Учебные результаты сохранятся.`

    if (!window.confirm(question)) return

    lock.current = true
    setBusy(true)
    setNotice('')
    setActionError('')

    try {
      await changeUser(account.id, operation)

      setNotice(
        `Изменение для ${account.email} сохранено.`,
      )

      resource.refresh()
    } catch (error) {
      setActionError(
        `${message(error)} Перед повторной операцией обновите список.`,
      )
    } finally {
      lock.current = false
      setBusy(false)
    }
  }

  return (
    <section className="panel admin-panel">
      <h2>Пользователи</h2>

      <form className="admin-filters" onSubmit={search}>
        <label>
          Имя или email
          <input
            name="search"
            type="search"
            maxLength={100}
            placeholder="Найти пользователя"
          />
        </label>

        <label>
          Роль
          <select name="role" defaultValue="">
            <option value="">Все роли</option>

            {Object.entries(roleNames).map(
              ([value, title]) => (
                <option value={value} key={value}>
                  {title}
                </option>
              ),
            )}
          </select>
        </label>

        <label>
          Статус
          <select name="is_active" defaultValue="">
            <option value="">Любой</option>
            <option value="true">Активные</option>
            <option value="false">Заблокированные</option>
          </select>
        </label>

        <button
          className="primary-button"
          disabled={busy}
        >
          Найти
        </button>

        <button
          type="button"
          className="admin-button"
          disabled={busy || resource.loading}
          onClick={resource.refresh}
        >
          Обновить список
        </button>
      </form>

      {notice && (
        <p className="notice" role="status">
          {notice}
        </p>
      )}

      {(resource.error || actionError) && (
        <p className="error" role="alert">
          {resource.error || actionError}
        </p>
      )}

      {busy && (
        <p role="status">Сохранение изменения...</p>
      )}

      {resource.loading && (
        <p className="muted" role="status">
          Загрузка пользователей...
        </p>
      )}

      {resource.data && (
        <>
          {resource.data.items.length === 0 && (
            <p>Пользователи не найдены.</p>
          )}

          {resource.data.items.map(account => (
            <UserCard
              key={`${account.id}:${account.role}:${account.is_active}`}
              account={account}
              currentId={user.id}
              busy={busy}
              onChange={change}
              onAudit={onAudit}
            />
          ))}

          <Pagination
            page={resource.data}
            disabled={busy}
            onPage={setOffset}
          />
        </>
      )}
    </section>
  )
}

function AuditPanel({
  initialTarget,
}: {
  initialTarget: string
}) {
  const [filters, setFilters] =
    useState<Record<string, string>>({
      target_user_id: initialTarget,
    })

  const [offset, setOffset] = useState(0)
  const [filterError, setFilterError] = useState('')

  const resource = usePage<AuditEntry>(
    listPath('audit', filters, offset),
  )

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    const form = new FormData(event.currentTarget)
    const next: Record<string, string> = {}

    for (const name of [
      'action',
      'source',
      'actor_id',
      'target_user_id',
    ]) {
      next[name] = String(form.get(name) ?? '').trim()
    }

    for (const name of ['actor_id', 'target_user_id']) {
      if (
        next[name] &&
        (
          !/^[1-9]\d*$/.test(next[name]) ||
          Number(next[name]) > 2147483647
        )
      ) {
        setFilterError(
          'ID должен быть положительным целым числом до 2147483647.',
        )
        return
      }
    }

    for (const name of ['date_from', 'date_to']) {
      const value = String(form.get(name) ?? '')

      if (value) {
        const date = new Date(value)

        if (!Number.isFinite(date.getTime())) {
          setFilterError('Проверьте формат даты.')
          return
        }

        next[name] = date.toISOString()
      }
    }

    if (
      next.date_from &&
      next.date_to &&
      next.date_from > next.date_to
    ) {
      setFilterError(
        'Начало периода не может быть позже окончания.',
      )
      return
    }

    setFilterError('')
    setFilters(next)
    setOffset(0)
    resource.refresh()
  }

  return (
    <section className="panel admin-panel">
      <h2>Журнал аудита</h2>

      <p className="muted">
        Даты фильтра задаются в часовом поясе браузера.
        Журнал доступен только для чтения.
      </p>

      <form className="admin-filters" onSubmit={search}>
        <label>
          Событие
          <select name="action" defaultValue="">
            <option value="">Все события</option>

            {Object.entries(actions).map(
              ([value, title]) => (
                <option value={value} key={value}>
                  {title}
                </option>
              ),
            )}
          </select>
        </label>

        <label>
          Источник
          <select name="source" defaultValue="">
            <option value="">Все источники</option>
            <option value="application">
              Приложение
            </option>
            <option value="database">
              База данных
            </option>
          </select>
        </label>

        <label>
          ID инициатора
          <input
            name="actor_id"
            type="number"
            min={1}
            max={2147483647}
            step={1}
          />
        </label>

        <label>
          ID пользователя
          <input
            name="target_user_id"
            type="number"
            min={1}
            max={2147483647}
            step={1}
            defaultValue={initialTarget}
          />
        </label>

        <label>
          С даты и времени
          <input
            name="date_from"
            type="datetime-local"
          />
        </label>

        <label>
          До даты и времени
          <input
            name="date_to"
            type="datetime-local"
          />
        </label>

        <button className="primary-button">
          Применить
        </button>

        <button
          type="button"
          className="admin-button"
          disabled={resource.loading}
          onClick={resource.refresh}
        >
          Обновить журнал
        </button>
      </form>

      {(filterError || resource.error) && (
        <p className="error" role="alert">
          {filterError || resource.error}
        </p>
      )}

      {resource.loading && (
        <p className="muted" role="status">
          Загрузка событий...
        </p>
      )}

      {resource.data && (
        <>
          {resource.data.items.length === 0 && (
            <p>События не найдены.</p>
          )}

          {resource.data.items.map(entry => (
            <article
              key={entry.id}
              className="admin-card"
            >
              <div className="admin-row">
                <h3>
                  {actions[entry.action] ?? entry.action}
                </h3>

                <time dateTime={entry.created_at}>
                  {new Date(
                    entry.created_at,
                  ).toLocaleString('ru-RU')}
                </time>
              </div>

              <p className="muted">
                Событие #{entry.id}
                {' · '}{entry.action}
                {' · '}{entry.source}
              </p>

              <p>
                Инициатор: {entry.actor_id ?? 'не указан'}
                {' · '}
                Пользователь: {
                  entry.target_user_id ?? 'не указан'
                }
              </p>

              <details>
                <summary>
                  Старое и новое значения
                </summary>

                <div className="admin-values">
                  <div>
                    <h4>До изменения</h4>
                    <pre>
                      {JSON.stringify(
                        entry.old_value,
                        null,
                        2,
                      )}
                    </pre>
                  </div>

                  <div>
                    <h4>После изменения</h4>
                    <pre>
                      {JSON.stringify(
                        entry.new_value,
                        null,
                        2,
                      )}
                    </pre>
                  </div>
                </div>
              </details>
            </article>
          ))}

          <Pagination
            page={resource.data}
            onPage={setOffset}
          />
        </>
      )}
    </section>
  )
}

export default function AdminPage({
  user,
}: {
  user: User
}) {
  const [tab, setTab] =
    useState<'users' | 'audit'>('users')

  const [target, setTarget] = useState('')

  if (user.role !== 'admin') {
    return (
      <section className="panel admin-panel">
        <h1>Недостаточно прав</h1>
        <Link to="/">На главную</Link>
      </section>
    )
  }

  return (
    <div className="admin-page">
      <header className="page-heading">
        <span className="eyebrow">
          Управление платформой
        </span>

        <h1>Администрирование</h1>

        <p className="muted">
          Учётные записи, полномочия и история изменений.
        </p>
      </header>

      <div
        className="admin-actions"
        aria-label="Разделы администрирования"
      >
        <button
          type="button"
          className="admin-button"
          aria-pressed={tab === 'users'}
          onClick={() => setTab('users')}
        >
          Пользователи
        </button>

        <button
          type="button"
          className="admin-button"
          aria-pressed={tab === 'audit'}
          onClick={() => {
            setTarget('')
            setTab('audit')
          }}
        >
          Аудит
        </button>
      </div>

      {tab === 'users' ? (
        <UsersPanel
          user={user}
          onAudit={id => {
            setTarget(String(id))
            setTab('audit')
          }}
        />
      ) : (
        <AuditPanel
          key={target}
          initialTarget={target}
        />
      )}
    </div>
  )
}
