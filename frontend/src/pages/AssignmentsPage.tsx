// assignment-archive-v1
import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { ApiError, request } from '../api/client'
import './assignments.css'

type Kind = 'theory' | 'quiz' | 'lab'
type Status = 'pending' | 'overdue' | 'done' | 'late' | 'cancelled'

const kinds: Record<Kind, string> = {
  theory: 'Теория',
  quiz: 'Тест',
  lab: 'Лабораторная',
}

const statuses: Record<Status, string> = {
  pending: 'Ожидает выполнения',
  overdue: 'Просрочено',
  done: 'Выполнено',
  late: 'Выполнено после срока',
  cancelled: 'Отменено',
}

interface Task {
  id: number
  title: string
  slug: string
  kind: Kind
  note: string
  due_at: string | null
  completed_at: string | null
  cancelled_at: string | null
  supported: boolean
  status: Status | null
}

interface List {
  group_name: string
  can_manage: boolean
  topics: { id: number; title: string }[]
  items: Task[]
  total: number
  limit: number
  offset: number
}

interface Results {
  items: {
    id: number
    full_name: string
    status: Status
    completed_at: string | null
  }[]
  total: number
  limit: number
  offset: number
}

const date = (value: string | null) =>
  value ? new Date(value).toLocaleString('ru-RU') : '—'

const errorText = (cause: unknown) =>
  cause instanceof ApiError
    ? cause.status === 401
      ? 'Сессия истекла. Обновите страницу и войдите снова.'
      : cause.message
    : 'Не удалось связаться с сервером.'

function useResource<T>(path: string) {
  const [version, setVersion] = useState(0)

  const [state, setState] = useState<{
    key: string
    data: T | null
    error: string
  } | null>(null)

  const key = `${path}:${version}`

  useEffect(() => {
    const controller = new AbortController()

    request<T>(path, { signal: controller.signal })
      .then(data => {
        if (!controller.signal.aborted) {
          setState({ key, data, error: '' })
        }
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) {
          setState({
            key,
            data: null,
            error: errorText(cause),
          })
        }
      })

    return () => controller.abort()
  }, [path, key])

  const current = state?.key === key ? state : null

  return {
    data: current?.data ?? null,
    error: current?.error ?? '',
    loading: !current,
    refresh: () => setVersion(n => n + 1),
  }
}

function Pager({
  page,
  onChange,
  disabled = false,
}: {
  page: { total: number; limit: number; offset: number }
  onChange: (offset: number) => void
  disabled?: boolean
}) {
  return (
    <div className="as-row">
      <span className="muted">Всего: {page.total}</span>

      <button
        type="button"
        className="as-button"
        disabled={disabled || page.offset === 0}
        onClick={() =>
          onChange(Math.max(0, page.offset - page.limit))
        }
      >
        Назад
      </button>

      <button
        type="button"
        className="as-button"
        disabled={
          disabled ||
          page.offset + page.limit >= page.total
        }
        onClick={() => onChange(page.offset + page.limit)}
      >
        Далее
      </button>
    </div>
  )
}

function Roster({ path }: { path: string }) {
  const [offset, setOffset] = useState(0)

  const resource = useResource<Results>(
    `${path}/results?limit=20&offset=${offset}`,
  )

  return (
    <section className="as-roster">
      <h3>Текущие участники группы</h3>

      <button
        type="button"
        className="as-button"
        disabled={resource.loading}
        onClick={resource.refresh}
      >
        Обновить результаты
      </button>

      {resource.loading && (
        <p role="status">Загрузка результатов...</p>
      )}

      {resource.error && (
        <p role="alert" className="error">
          {resource.error}
        </p>
      )}

      {resource.data && (
        <>
          {resource.data.items.length === 0 && (
            <p>На этой странице участников нет.</p>
          )}

          {resource.data.items.map(student => (
            <div className="as-student" key={student.id}>
              <strong>{student.full_name}</strong>
              <p>{statuses[student.status]}</p>

              <small className="muted">
                Первое выполнение: {date(student.completed_at)}
              </small>
            </div>
          ))}

          <Pager
            page={resource.data}
            onChange={setOffset}
          />
        </>
      )}
    </section>
  )
}

function Assignments({ groupId }: { groupId: string }) {
  const base = `/groups/${groupId}/assignments`
  const [offset, setOffset] = useState(0)
  const [view, setView] = useState<'active' | 'cancelled'>('active')

  const resource = useResource<List>(
    `${base}?view=${view}&limit=20&offset=${offset}`,
  )

  const [opened, setOpened] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function mutate(path: string, body?: object) {
    if (lock.current) return false

    lock.current = true
    setBusy(true)
    setError('')
    setNotice('')

    try {
      await request(path, {
        method: 'POST',
        ...(body ? { body: JSON.stringify(body) } : {}),
      })

      setNotice('Изменение сохранено.')
      setOffset(0)
      setOpened(null)
      resource.refresh()
      return true
    } catch (cause) {
      setError(errorText(cause))
      return false
    } finally {
      lock.current = false
      setBusy(false)
    }
  }

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    const form = event.currentTarget
    const fields = new FormData(form)
    const raw = String(fields.get('due_at') ?? '')
    const due = raw ? new Date(raw) : null

    if (
      due &&
      (
        !Number.isFinite(due.getTime()) ||
        due.getTime() <= Date.now()
      )
    ) {
      setError('Укажите будущую дату или оставьте срок пустым.')
      return
    }

    const ok = await mutate(base, {
      topic_id: Number(fields.get('topic_id')),
      kind: fields.get('kind'),
      note: String(fields.get('note') ?? '').trim(),
      due_at: due?.toISOString() ?? null,
    })

    if (ok) {
      form.reset()
      setOffset(0)
    }
  }

  const data = resource.data

  return (
    <div className="as-page">
      <Link to="/groups">← Учебные группы</Link>

      <header className="page-heading">
        <span className="eyebrow">Задания группы</span>
        <h1>{data?.group_name ?? 'Назначенные задания'}</h1>

        <p className="muted">
          Ранее выполненная работа засчитывается.
          Новое назначение не даёт повторный XP.
          Просрочка не блокирует обучение.
          Время показано в часовом поясе браузера.
        </p>
      </header>

      <button
        type="button"
        className="as-button as-refresh"
        disabled={resource.loading || busy}
        onClick={() => {
          setOpened(null)
          resource.refresh()
        }}
      >
        Обновить
      </button>

      {(error || resource.error) && (
        <p className="error" role="alert">
          {error || resource.error}
        </p>
      )}

      {notice && (
        <p className="notice" role="status">{notice}</p>
      )}

      {resource.loading && (
        <p role="status">Загрузка назначений...</p>
      )}

      {data && (
        <>
          {data.can_manage && (
            <div
              className="as-row"
              role="group"
              aria-label="Раздел назначений"
            >
              {(['active', 'cancelled'] as const).map(value => (
                <button
                  key={value}
                  type="button"
                  className={
                    view === value
                      ? 'primary-button'
                      : 'as-button'
                  }
                  aria-pressed={view === value}
                  disabled={busy}
                  onClick={() => {
                    setView(value)
                    setOffset(0)
                    setOpened(null)
                  }}
                >
                  {value === 'active'
                    ? 'Действующие'
                    : 'Отменённые'}
                </button>
              ))}
            </div>
          )}

          {data.can_manage && view === 'active' && (
            <section className="panel as-panel">
              <h2>Назначить работу</h2>

              <form
                onSubmit={event => void create(event)}
                className="as-form"
              >
                <fieldset disabled={busy}>
                  <label>
                    Тема

                    <select
                      name="topic_id"
                      required
                      defaultValue=""
                    >
                      <option value="" disabled>
                        Выберите тему
                      </option>

                      {data.topics.map(topic => (
                        <option key={topic.id} value={topic.id}>
                          {topic.title}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label>
                    Вид работы

                    <select name="kind" defaultValue="quiz">
                      {Object.entries(kinds).map(([key, title]) => (
                        <option value={key} key={key}>
                          {title}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label>
                    Срок (необязательно)
                    <input name="due_at" type="datetime-local" />
                  </label>

                  <label>
                    Комментарий преподавателя
                    <textarea name="note" maxLength={1000} rows={3} />
                  </label>

                  <button className="primary-button">
                    {busy ? 'Сохранение...' : 'Назначить'}
                  </button>
                </fieldset>
              </form>

              <p className="muted">
                Для изменения срока отмените старое назначение
                и создайте новое. Участники, вступившие позже,
                тоже увидят задания группы.
              </p>
            </section>
          )}

          {data.items.length === 0 && (
            <p>
              {view === 'active'
                ? 'На этой странице действующих назначений нет.'
                : 'На этой странице отменённых назначений нет.'}
            </p>
          )}

          {data.items.map(task => (
            <article className="panel as-panel" key={task.id}>
              <span className="eyebrow">
                {kinds[task.kind]}
              </span>

              <h2>{task.title}</h2>

              <p>
                Срок: {
                  task.due_at
                    ? date(task.due_at)
                    : 'без ограничения'
                }
              </p>

              {task.note && (
                <p className="as-note">{task.note}</p>
              )}

              <p className="accent">
                {task.cancelled_at
                  ? 'Отменено'
                  : task.status
                    ? statuses[task.status]
                    : 'Активное назначение'}
              </p>

              {task.cancelled_at && (
                <p className="muted">
                  Отменено: {date(task.cancelled_at)}
                </p>
              )}

              {task.completed_at && (
                <p>
                  Первое выполнение: {date(task.completed_at)}
                </p>
              )}

              {!task.supported && (
                <p className="error">
                  Версия лабораторной изменилась.
                  Преподавателю нужно заменить назначение.
                </p>
              )}

              <div className="as-row">
                {!task.cancelled_at && task.supported && (
                  <Link
                    to={`/${
                      task.kind === 'lab'
                        ? 'practice'
                        : 'learning'
                    }/${task.slug}`}
                  >
                    {data.can_manage
                      ? 'Открыть материал'
                      : 'Перейти к выполнению'}
                    {' →'}
                  </Link>
                )}

                {data.can_manage && (
                  <>
                    <button
                      type="button"
                      className="as-button"
                      disabled={busy}
                      aria-expanded={opened === task.id}
                      onClick={() =>
                        setOpened(
                          opened === task.id ? null : task.id,
                        )
                      }
                    >
                      Результаты участников
                    </button>

                    {!task.cancelled_at && (
                      <button
                        type="button"
                        className="as-button"
                        disabled={busy}
                        onClick={() => {
                          if (window.confirm(
                            'Отменить назначение? '
                            + 'Учебные результаты и XP сохранятся.',
                          )) {
                            void mutate(
                              `${base}/${task.id}/cancel`,
                            )
                          }
                        }}
                      >
                        Отменить назначение
                      </button>
                    )}
                  </>
                )}
              </div>

              {data.can_manage && opened === task.id && (
                <Roster path={`${base}/${task.id}`} />
              )}
            </article>
          ))}

          <Pager
            page={data}
            disabled={busy}
            onChange={value => {
              setOpened(null)
              setOffset(value)
            }}
          />
        </>
      )}
    </div>
  )
}

export default function AssignmentsPage() {
  const { groupId } = useParams<{ groupId: string }>()

  if (!groupId || !/^[1-9]\d*$/.test(groupId)) {
    return <Link to="/groups">К учебным группам</Link>
  }

  return <Assignments key={groupId} groupId={groupId} />
}
