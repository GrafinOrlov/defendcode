import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router'
import { ApiError, request } from '../api/client'
import './moodle-students.css'

interface Candidate {
  id: number
  fullname: string
}

interface Student {
  id: number
  full_name: string
  email: string
  eligible: boolean
  link: {
    moodle_user_id: number
    moodle_name: string
    revision: string
    checked_at: string
    current: boolean
  } | null
}

interface Data {
  group_name: string
  course_name: string
  course_revision: string
  configured: boolean
  items: Student[]
}

const message = (error: unknown) =>
  error instanceof ApiError
    ? error.message
    : 'Не удалось связаться с сервером.'

function Students({ groupId }: { groupId: string }) {
  const base =
    `/integrations/moodle/group-links/${groupId}/students`

  const [data, setData] = useState<Data | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [reload, setReload] = useState(0)
  const [busy, setBusy] = useState(false)
  const action = useRef<AbortController | null>(null)

  const [localId, setLocalId] = useState('')
  const [remoteId, setRemoteId] = useState('')

  const [remote, setRemote] = useState<{
    revision: string
    items: Candidate[]
  } | null>(null)

  useEffect(() => {
    const controller = new AbortController()

    request<Data>(base, {
      signal: controller.signal,
    })
      .then(value => {
        if (!controller.signal.aborted) {
          setData(value)
        }
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) {
          setError(message(cause))
        }
      })

    return () => controller.abort()
  }, [base, reload])

  useEffect(
    () => () => action.current?.abort(),
    [],
  )

  function refresh() {
    setData(null)
    setError('')
    setLocalId('')
    setRemoteId('')
    setReload(value => value + 1)
  }

  async function operate(
    student?: Student,
    candidate?: Candidate,
  ) {
    if (!data || action.current) return

    const removing = !!student && !candidate

    if (removing && !student.link) return

    if (
      student &&
      !window.confirm(
        removing
          ? `Убрать сопоставление ${student.email}? Прогресс и XP сохранятся.`
          : `Подтвердить пару: ${student.full_name} (${student.email}, ID ${student.id}) → ${candidate?.fullname} в Moodle (ID ${candidate?.id})? Проверьте, что это один человек.`,
      )
    ) return

    const controller = new AbortController()
    action.current = controller

    setBusy(true)
    setError('')
    setNotice('')

    try {
      const version = {
        course_revision: data.course_revision,
      }

      if (!student) {
        const items = await request<Candidate[]>(
          `${base}/candidates`,
          {
            method: 'POST',
            signal: controller.signal,
            body: JSON.stringify(version),
          },
        )

        if (!controller.signal.aborted) {
          setRemote({
            revision: data.course_revision,
            items,
          })
          setRemoteId('')
        }
      } else {
        await request<void>(
          `${base}/${student.id}${removing ? '/remove' : ''}`,
          {
            method: removing ? 'POST' : 'PUT',
            signal: controller.signal,
            body: JSON.stringify({
              ...version,
              expected_revision:
                student.link?.revision ?? null,
              ...(candidate
                ? { moodle_user_id: candidate.id }
                : {}),
            }),
          },
        )

        if (!controller.signal.aborted) {
          setNotice(
            removing
              ? 'Сопоставление удалено.'
              : 'Пара сохранена. Оценки не отправлялись.',
          )
          refresh()
        }
      }
    } catch (cause) {
      if (!controller.signal.aborted) {
        setError(message(cause))
      }
    } finally {
      if (action.current === controller) {
        action.current = null
      }

      if (!controller.signal.aborted) {
        setBusy(false)
      }
    }
  }

  const ready =
    !!data &&
    !!remote &&
    data.configured &&
    remote.revision === data.course_revision

  const candidates =
    ready && remote ? remote.items : []

  const student = data?.items.find(
    item => String(item.id) === localId,
  )

  const candidate = candidates.find(
    item => String(item.id) === remoteId,
  )

  return (
    <div className="ms-page">
      <Link to="/moodle">
        ← Подключение Moodle
      </Link>

      <header className="page-heading">
        <span className="eyebrow">
          Сопоставление аккаунтов
        </span>

        <h1>
          {data?.group_name ?? 'Студенты группы'}
        </h1>

        <p className="muted">
          Пару подтверждает администратор.
          Совпадение имён не доказывает,
          что это один человек.
          Новые аккаунты и оценки здесь не создаются.
        </p>
      </header>

      <div className="ms-actions">
        <button
          type="button"
          className="ms-button"
          disabled={busy || (!data && !error)}
          onClick={() => {
            setRemote(null)
            refresh()
          }}
        >
          Обновить страницу
        </button>

        {data && (
          <button
            type="button"
            className="primary-button"
            disabled={busy || !data.configured}
            onClick={() => void operate()}
          >
            Загрузить участников Moodle
          </button>
        )}
      </div>

      {busy && (
        <p role="status">
          Проверка или сохранение...
        </p>
      )}

      {!data && !error && (
        <p role="status">Загрузка группы...</p>
      )}

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {notice && (
        <p className="notice" role="status">
          {notice}
        </p>
      )}

      {data && (
        <section className="panel ms-panel">
          <h2>Курс: {data.course_name}</h2>

          {!data.configured && (
            <p className="error">
              Настройки Moodle изменились.
              Перепроверьте связь курса.
            </p>
          )}

          <p className="muted">
            Выбирайте учебного студента.
            API может вернуть и преподавателей.
            Сервисная учётная запись исключена.
            Доступность выбранного аккаунта проверяется
            повторно перед сохранением.
          </p>

          {ready && (
            <p>
              Доступных аккаунтов Moodle:{' '}
              {candidates.length}.
            </p>
          )}

          {data.items.length === 0 ? (
            <p>Участников DefendCode пока нет.</p>
          ) : (
            <>
              <div className="ms-actions">
                <label>
                  Студент DefendCode

                  <select
                    value={localId}
                    disabled={busy}
                    onChange={event =>
                      setLocalId(event.target.value)
                    }
                  >
                    <option value="">
                      Выберите студента
                    </option>

                    {data.items
                      .filter(item => item.eligible)
                      .map(item => (
                        <option
                          key={item.id}
                          value={String(item.id)}
                        >
                          {item.full_name} · {item.email}
                          {' · '}ID {item.id}
                        </option>
                      ))}
                  </select>
                </label>

                <label>
                  Участник Moodle

                  <select
                    value={remoteId}
                    disabled={busy || !ready}
                    onChange={event =>
                      setRemoteId(event.target.value)
                    }
                  >
                    <option value="">
                      Выберите аккаунт
                    </option>

                    {candidates.map(item => (
                      <option
                        key={item.id}
                        value={String(item.id)}
                      >
                        {item.fullname} · ID {item.id}
                      </option>
                    ))}
                  </select>
                </label>

                <button
                  type="button"
                  className="primary-button"
                  disabled={
                    busy ||
                    !ready ||
                    !student?.eligible ||
                    !candidate
                  }
                  onClick={() => {
                    if (student && candidate) {
                      void operate(student, candidate)
                    }
                  }}
                >
                  Подтвердить пару
                </button>
              </div>

              <h3>Сохранённые сопоставления</h3>

              {data.items.map(item => (
                <article
                  className="ms-card"
                  key={item.id}
                >
                  <strong>
                    {item.full_name}
                    {' · '}DefendCode ID {item.id}
                  </strong>

                  <p className="muted">
                    {item.email}
                  </p>

                  {!item.eligible && (
                    <p>
                      Аккаунт неактивен или больше
                      не имеет роли студента.
                    </p>
                  )}

                  {item.link ? (
                    <>
                      <p>
                        {item.link.moodle_name}
                        {' · '}
                        Moodle ID {item.link.moodle_user_id}
                      </p>

                      <p className="muted">
                        Проверено при сохранении:{' '}
                        {new Date(
                          item.link.checked_at,
                        ).toLocaleString('ru-RU')}
                      </p>

                      {!item.link.current && (
                        <p className="error">
                          Связь курса изменилась.
                          Подтвердите пару заново.
                        </p>
                      )}

                      <button
                        type="button"
                        className="ms-button"
                        disabled={busy}
                        onClick={() => void operate(item)}
                      >
                        Убрать сопоставление
                      </button>
                    </>
                  ) : (
                    <p>
                      Аккаунт Moodle ещё не выбран.
                    </p>
                  )}
                </article>
              ))}
            </>
          )}
        </section>
      )}
    </div>
  )
}

export default function MoodleStudentsPage() {
  const { groupId } = useParams<{ groupId: string }>()

  return groupId && /^[1-9]\d*$/.test(groupId)
    ? <Students key={groupId} groupId={groupId} />
    : <Link to="/moodle">Вернуться к Moodle</Link>
}
