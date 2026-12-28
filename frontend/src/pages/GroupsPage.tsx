import { Link } from 'react-router'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError, request } from '../api/client'
import type { User } from '../api/client'
import './groups.css'

interface Group {
  id: number
  name: string
  teacher_name: string
  created_at: string
  member_count: number
  can_manage: boolean
  invite_code: string | null
}

interface Member {
  id: number
  full_name: string
  email: string
  joined_at: string
}

interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

function message(error: unknown) {
  if (error instanceof ApiError) {
    return error.status === 401
      ? 'Сессия недействительна. Обновите страницу и войдите снова.'
      : error.message
  }

  return 'Не удалось связаться с сервером.'
}

function useList<T>(path: string) {
  const [version, setVersion] = useState(0)

  const [state, setState] = useState<{
    key: string
    data: Page<T> | null
    error: string
  } | null>(null)

  const key = `${path}:${version}`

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
  onPage,
  disabled = false,
}: {
  page: Page<unknown>
  onPage: (offset: number) => void
  disabled?: boolean
}) {
  return (
    <div className="groups-row">
      <span className="muted">
        Всего: {page.total}
      </span>

      <div className="groups-actions">
        <button
          type="button"
          className="groups-button"
          disabled={disabled || page.offset === 0}
          onClick={() =>
            onPage(Math.max(0, page.offset - page.limit))
          }
        >
          Назад
        </button>

        <button
          type="button"
          className="groups-button"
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

function Members({ groupId }: { groupId: number }) {
  const [offset, setOffset] = useState(0)

  const resource = useList<Member>(
    `/groups/${groupId}/members?limit=20&offset=${offset}`,
  )

  return (
    <div className="groups-members">
      <h3>Участники группы</h3>

      <button
        type="button"
        className="groups-button"
        disabled={resource.loading}
        onClick={resource.refresh}
      >
        Обновить состав
      </button>

      {resource.loading && (
        <p role="status">Загрузка участников...</p>
      )}

      {resource.error && (
        <p className="error" role="alert">
          {resource.error}
        </p>
      )}

      {resource.data && (
        <>
          {resource.data.items.length === 0 && (
            <p>На этой странице участников нет.</p>
          )}

          {resource.data.items.map(member => (
            <article
              className="groups-member"
              key={member.id}
            >
              <strong>{member.full_name}</strong>

              <p>{member.email}</p>

              <small className="muted">
                Вступил:{' '}
                {new Date(
                  member.joined_at,
                ).toLocaleString('ru-RU')}
              </small>
            </article>
          ))}

          <Pagination
            page={resource.data}
            onPage={setOffset}
          />
        </>
      )}
    </div>
  )
}

function GroupCard({
  group,
  busy,
  onRotate,
  onLeave,
}: {
  group: Group
  busy: boolean
  onRotate: (id: number) => void
  onLeave: (id: number) => void
}) {
  const [showMembers, setShowMembers] = useState(false)

  return (
    <article className="panel groups-panel">
      <div className="groups-row">
        <h2>{group.name}</h2>

        <span className="muted">
          Участников: {group.member_count}
        </span>
      </div>

      <p className="muted">
        Руководитель: {group.teacher_name}
      </p>

      <p><Link to={`/groups/${group.id}/assignments`}>Назначенные задания →</Link></p>

      {group.can_manage ? (
        <>
          <p><Link to={`/groups/${group.id}/analytics`}>Статистика и CSV →</Link></p>

          <p><Link to={`/groups/${group.id}/results`}>Результаты обучения →</Link></p>

          <label className="groups-field">
            Код приглашения

            <input
              readOnly
              value={group.invite_code ?? ''}
              onFocus={event =>
                event.currentTarget.select()
              }
            />
          </label>

          <p className="muted">
            Передавайте код только своим студентам.
            Нажмите на поле, чтобы выделить его.
          </p>

          <div className="groups-actions">
            <button
              type="button"
              className="groups-button"
              disabled={busy}
              aria-expanded={showMembers}
              onClick={() =>
                setShowMembers(value => !value)
              }
            >
              {showMembers
                ? 'Скрыть участников'
                : 'Участники'}
            </button>

            <button
              type="button"
              className="groups-button"
              disabled={busy}
              onClick={() => onRotate(group.id)}
            >
              Сменить код
            </button>
          </div>

          {showMembers && (
            <Members groupId={group.id} />
          )}
        </>
      ) : (
        <button
          type="button"
          className="groups-button"
          disabled={busy}
          onClick={() => onLeave(group.id)}
        >
          Выйти из группы
        </button>
      )}
    </article>
  )
}

export default function GroupsPage({
  user,
}: {
  user: User
}) {
  const manager =
    user.role === 'teacher' ||
    user.role === 'admin'

  const [offset, setOffset] = useState(0)

  const resource = useList<Group>(
    `/groups?limit=20&offset=${offset}`,
  )

  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function mutate(
    path: string,
    method: string,
    success: string,
    body?: object,
  ): Promise<boolean> {
    if (lock.current) return false

    lock.current = true
    setBusy(true)
    setError('')
    setNotice('')

    try {
      await request(path, {
        method,
        ...(body
          ? { body: JSON.stringify(body) }
          : {}),
      })

      setNotice(success)
      resource.refresh()

      return true
    } catch (cause) {
      setError(message(cause))
      return false
    } finally {
      lock.current = false
      setBusy(false)
    }
  }

  async function submit(
    event: FormEvent<HTMLFormElement>,
  ) {
    event.preventDefault()

    const form = event.currentTarget

    const value = String(
      new FormData(form).get('value') ?? '',
    ).trim()

    const ok = await mutate(
      manager ? '/groups' : '/groups/join',
      'POST',
      manager
        ? 'Группа создана.'
        : 'Участие в группе подтверждено. Прогресс сохранён.',
      manager
        ? { name: value }
        : { code: value },
    )

    if (ok) {
      form.reset()
      setOffset(0)
    }
  }

  function rotate(id: number) {
    if (window.confirm(
      'Сменить код? Старый перестанет работать. '
      + 'Участники останутся в группе.',
    )) {
      void mutate(
        `/groups/${id}/invite`,
        'POST',
        'Код приглашения изменён.',
      )
    }
  }

  function leave(id: number) {
    if (window.confirm(
      'Выйти из группы? Результаты и XP сохранятся. '
      + 'Для возвращения потребуется действующий код.',
    )) {
      void mutate(
        `/groups/${id}/membership`,
        'DELETE',
        'Вы вышли из группы. Прогресс сохранён.',
      )
    }
  }

  return (
    <div className="groups-page">
      <header className="page-heading">
        <span className="eyebrow">
          Совместное обучение
        </span>

        <h1>Учебные группы</h1>

        <p className="muted">
          {manager
            ? 'Создавайте свои группы и приглашайте студентов.'
            : 'Вступайте по приглашению преподавателя. Самостоятельное обучение также остаётся доступным.'}
        </p>
      </header>

      <section className="panel groups-panel">
        <h2>
          {manager
            ? 'Создать группу'
            : 'Вступить в группу'}
        </h2>

        <form
          className="groups-form"
          onSubmit={event => void submit(event)}
        >
          <label className="groups-field">
            {manager
              ? 'Название группы'
              : 'Код приглашения'}

            <input
              name="value"
              required
              minLength={manager ? 2 : 16}
              maxLength={manager ? 150 : 64}
              disabled={busy}
              autoComplete="off"
              spellCheck={false}
              autoCapitalize="off"
              placeholder={
                manager
                  ? 'Безопасная разработка — группа 1'
                  : 'Вставьте код преподавателя'
              }
            />
          </label>

          <button
            className="primary-button"
            disabled={busy}
          >
            {busy
              ? 'Сохранение...'
              : manager
                ? 'Создать'
                : 'Вступить'}
          </button>
        </form>

        {notice && (
          <p className="notice" role="status">
            {notice}
          </p>
        )}

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </section>

      <div className="groups-row">
        <h2>
          {manager ? 'Мои группы' : 'Мои участия'}
        </h2>

        <button
          type="button"
          className="groups-button"
          disabled={busy || resource.loading}
          onClick={resource.refresh}
        >
          Обновить
        </button>
      </div>

      {resource.loading && (
        <p role="status">Загрузка групп...</p>
      )}

      {resource.error && (
        <p className="error" role="alert">
          {resource.error}
        </p>
      )}

      {resource.data && (
        <>
          {resource.data.items.length === 0 && (
            <p className="muted">
              На этой странице групп нет.
            </p>
          )}

          {resource.data.items.map(group => (
            <GroupCard
              key={group.id}
              group={group}
              busy={busy}
              onRotate={rotate}
              onLeave={leave}
            />
          ))}

          <Pagination
            page={resource.data}
            disabled={busy}
            onPage={setOffset}
          />
        </>
      )}
    </div>
  )
}