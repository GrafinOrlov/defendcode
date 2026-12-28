import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { ApiError, request } from '../api/client'
import './group-results.css'

interface Student {
  id: number
  full_name: string
  email: string
  is_active: boolean
  joined_at: string
  completed_steps: number
  total_steps: number
  percent: number
  xp: number
}

interface Overview {
  group_id: number
  group_name: string
  total: number
  limit: number
  offset: number
  total_steps: number
  average_percent: number
  finished_students: number
  items: Student[]
}

interface Details {
  group_id: number
  student_id: number
  full_name: string
  lab_version: number
  topics: {
    slug: string
    title: string
    theory_completed: boolean
    quiz_passed: boolean
    quiz_attempts: number
    best_score: number | null
    lab_passed: boolean
    lab_attempts: number
  }[]
}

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
          const error = cause instanceof ApiError
            ? cause.status === 401
              ? 'Сессия недействительна. Обновите страницу и войдите снова.'
              : cause.message
            : 'Не удалось связаться с сервером.'

          setState({ key, data: null, error })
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

function StudentDetails({ path }: { path: string }) {
  const resource = useResource<Details>(path)

  return (
    <section className="gr-details">
      <div className="gr-row">
        <h3>Результаты по темам</h3>

        <button
          type="button"
          className="gr-button"
          onClick={resource.refresh}
          disabled={resource.loading}
        >
          Обновить детали
        </button>
      </div>

      {resource.loading && (
        <p role="status">Загрузка результатов...</p>
      )}

      {resource.error && (
        <p className="error" role="alert">
          {resource.error}
        </p>
      )}

      {resource.data && (
        <>
          <p className="muted">
            Практика учитывается для версии задания{' '}
            {resource.data.lab_version}.
          </p>

          <div className="gr-scroll">
            <table className="gr-table">
              <caption>
                Результаты: {resource.data.full_name}
              </caption>

              <thead>
                <tr>
                  <th scope="col">Тема</th>
                  <th scope="col">Теория</th>
                  <th scope="col">Тест</th>
                  <th scope="col">Практика</th>
                </tr>
              </thead>

              <tbody>
                {resource.data.topics.map(topic => (
                  <tr key={topic.slug}>
                    <th scope="row">{topic.title}</th>

                    <td>
                      {topic.theory_completed
                        ? 'Изучена'
                        : 'Не изучена'}
                    </td>

                    <td>
                      {topic.quiz_passed
                        ? 'Пройден'
                        : 'Не пройден'}

                      <small>
                        Лучший: {
                          topic.best_score === null
                            ? '—'
                            : `${topic.best_score}%`
                        }
                      </small>

                      <small>
                        Попыток: {topic.quiz_attempts}
                      </small>
                    </td>

                    <td>
                      {topic.lab_passed
                        ? 'Выполнена'
                        : 'Не выполнена'}

                      <small>
                        Попыток: {topic.lab_attempts}
                      </small>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  )
}

function Results({ groupId }: { groupId: string }) {
  const [offset, setOffset] = useState(0)
  const [opened, setOpened] = useState<number | null>(null)

  const base = `/groups/${groupId}/results`
  const resource = useResource<Overview>(
    `${base}?limit=20&offset=${offset}`,
  )

  const data = resource.data

  function page(next: number) {
    setOpened(null)
    setOffset(next)
  }

  return (
    <div className="gr-page">
      <Link to="/groups">← Учебные группы</Link>

      <header className="page-heading">
        <span className="eyebrow">
          Кабинет преподавателя
        </span>

        <h1>
          {data ? data.group_name : 'Результаты группы'}
        </h1>

        <p className="muted">
          Текущий прогресс участников по всему базовому курсу,
          включая результаты до вступления.
          Это не оценки за назначенные задания.
        </p>
      </header>

      <button
        type="button"
        className="primary-button gr-refresh"
        disabled={resource.loading}
        onClick={() => {
          setOpened(null)
          resource.refresh()
        }}
      >
        Обновить результаты
      </button>

      {resource.loading && (
        <p role="status">Загрузка группы...</p>
      )}

      {resource.error && (
        <p className="error" role="alert">
          {resource.error}
        </p>
      )}

      {data && (
        <>
          <div className="gr-metrics">
            <section className="panel gr-panel">
              <span className="muted">Участников</span>
              <strong>{data.total}</strong>
            </section>

            <section className="panel gr-panel">
              <span className="muted">
                Средний прогресс группы
              </span>

              <strong>
                {data.total
                  ? `${data.average_percent.toLocaleString('ru-RU')}%`
                  : '—'}
              </strong>
            </section>

            <section className="panel gr-panel">
              <span className="muted">
                Завершили все {data.total_steps} элементов
              </span>

              <strong>{data.finished_students}</strong>
            </section>
          </div>

          <p className="muted">
            Показатели рассчитаны по всей группе,
            а не только по текущей странице.
            XP показан из журнала начислений;
            просмотр результатов его не изменяет.
          </p>

          {data.items.length === 0 && (
            <p>
              {data.total
                ? 'На этой странице участников нет.'
                : 'В группе пока нет участников.'}
            </p>
          )}

          {data.items.map(student => (
            <article
              className="panel gr-panel"
              key={student.id}
            >
              <div className="gr-row">
                <h2>{student.full_name}</h2>

                <strong className="accent">
                  {student.percent}% · {student.xp} XP
                </strong>
              </div>

              <p className="muted">
                {student.email} · {
                  student.is_active
                    ? 'Активен'
                    : 'Заблокирован'
                }
              </p>

              <p>
                Завершено {student.completed_steps} из{' '}
                {student.total_steps} элементов.
              </p>

              <progress
                max={student.total_steps}
                value={student.completed_steps}
                aria-label={`Прогресс: ${student.full_name}`}
              />

              <button
                type="button"
                className="gr-button"
                aria-expanded={opened === student.id}
                onClick={() =>
                  setOpened(
                    opened === student.id
                      ? null
                      : student.id,
                  )
                }
              >
                {opened === student.id
                  ? 'Скрыть детали'
                  : 'Результаты по темам'}
              </button>

              {opened === student.id && (
                <StudentDetails
                  path={`${base}/${student.id}`}
                />
              )}
            </article>
          ))}

          <div className="gr-row">
            <span className="muted">
              На странице: {data.items.length}.
              Всего: {data.total}.
            </span>

            <div className="gr-actions">
              <button
                type="button"
                className="gr-button"
                disabled={offset === 0}
                onClick={() =>
                  page(Math.max(0, offset - data.limit))
                }
              >
                Назад
              </button>

              <button
                type="button"
                className="gr-button"
                disabled={
                  offset + data.limit >= data.total
                }
                onClick={() =>
                  page(offset + data.limit)
                }
              >
                Далее
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  )
}

export default function GroupResultsPage() {
  const { groupId } = useParams<{ groupId: string }>()

  if (!groupId || !/^[1-9]\d*$/.test(groupId)) {
    return (
      <Link to="/groups">
        Вернуться к учебным группам
      </Link>
    )
  }

  return <Results key={groupId} groupId={groupId} />
}
