import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { ApiError, request } from '../api/client'
import './progress.css'

interface Topic {
  id: number
  slug: string
  title: string
  theory_completed: boolean
  quiz_passed: boolean
  lab_passed: boolean
}

interface ProgressData {
  xp: number
  max_xp: number
  completed_steps: number
  total_steps: number
  percent: number

  level: {
    number: number
    next_xp: number | null
    remaining: number
    percent: number
  }

  topics: Topic[]

  achievements: {
    code: string
    title: string
    description: string
    earned_at: string | null
  }[]

  events: {
    key: string
    title: string
    points: number
    created_at: string
  }[]
}

const date = (value: string) =>
  new Date(value).toLocaleString('ru-RU')

export default function ProgressPage() {
  const [data, setData] =
    useState<ProgressData | null>(null)

  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    request<ProgressData>('/progress', {
      signal: controller.signal,
    })
      .then(result => {
        if (!controller.signal.aborted) {
          setData(result)
        }
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) {
          setError(
            cause instanceof ApiError
              ? cause.message
              : 'Не удалось загрузить прогресс.',
          )
        }
      })

    return () => controller.abort()
  }, [reload])

  function refresh() {
    setData(null)
    setError('')
    setReload(n => n + 1)
  }

  return (
    <div className="progress-page">
      <header className="page-heading">
        <span className="eyebrow">
          Результаты обучения
        </span>

        <h1>Прогресс и достижения</h1>

        <p className="muted">
          Теория, тесты и практика в одном месте.
        </p>
      </header>

      <button
        className="primary-button progress-refresh"
        disabled={!data && !error}
        onClick={refresh}
      >
        Обновить
      </button>

      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : !data ? (
        <p className="muted" role="status">
          Загрузка прогресса...
        </p>
      ) : (
        <>
          <div className="progress-grid">
            <section className="panel progress-panel">
              <span className="eyebrow">
                Общий прогресс
              </span>

              <h2>{data.percent}% курса</h2>

              <progress
                max={100}
                value={data.percent}
                aria-label="Прогресс курса"
              />

              <p>
                {data.completed_steps} из{' '}
                {data.total_steps} элементов завершены.
              </p>

              <p className="muted">
                Один элемент — теория, тест
                или лабораторная работа.
              </p>
            </section>

            <section className="panel progress-panel">
              <span className="eyebrow">
                Уровень {data.level.number}
              </span>

              <h2>
                {data.xp.toLocaleString('ru-RU')} XP
              </h2>

              <progress
                max={100}
                value={data.level.percent}
                aria-label="Прогресс уровня"
              />

              <p>
                {data.level.next_xp === null
                  ? 'Достигнут максимальный уровень базового курса.'
                  : `До следующего уровня: ${data.level.remaining} XP.`}
              </p>

              <p className="muted">
                За этот курс можно получить{' '}
                {data.max_xp} XP.
              </p>
            </section>
          </div>

          <section className="panel progress-panel">
            <h2>Учебные темы</h2>

            <p className="muted">
              Тема завершена, когда пройдены
              все три её части.
            </p>

            {data.topics.map(topic => {
              const complete =
                topic.theory_completed &&
                topic.quiz_passed &&
                topic.lab_passed

              const practice =
                topic.theory_completed &&
                topic.quiz_passed &&
                !topic.lab_passed

              const steps = [
                ['Теория', topic.theory_completed],
                ['Тест', topic.quiz_passed],
                ['Практика', topic.lab_passed],
              ] as const

              return (
                <article
                  className="progress-topic"
                  key={topic.id}
                >
                  <div className="progress-row">
                    <h3>{topic.title}</h3>

                    {complete && (
                      <strong className="accent">
                        Завершено
                      </strong>
                    )}
                  </div>

                  <div className="progress-steps">
                    {steps.map(([label, done]) => (
                      <span
                        key={label}
                        data-done={done}
                      >
                        {label}: {
                          done
                            ? 'готово'
                            : 'не завершено'
                        }
                      </span>
                    ))}
                  </div>

                  <Link
                    to={`/${
                      practice
                        ? 'practice'
                        : 'learning'
                    }/${topic.slug}`}
                  >
                    {complete
                      ? 'Повторить материал'
                      : practice
                        ? 'Перейти к практике'
                        : 'Продолжить обучение'}
                    {' →'}
                  </Link>
                </article>
              )
            })}
          </section>

          <section className="panel progress-panel">
            <h2>Достижения</h2>

            <div className="progress-grid">
              {data.achievements.map(item => (
                <article
                  className="progress-achievement"
                  key={item.code}
                  data-earned={item.earned_at !== null}
                >
                  <strong>{item.title}</strong>

                  <p className="muted">
                    {item.description}
                  </p>

                  <small>
                    {item.earned_at
                      ? `Получено: ${date(item.earned_at)}`
                      : 'Пока не получено'}
                  </small>
                </article>
              ))}
            </div>
          </section>

          <section className="panel progress-panel">
            <h2>Журнал начислений</h2>

            <p className="muted">
              Повторное выполнение не даёт дополнительного XP.
              Даты показывают время начисления, а не
              обязательно время прохождения задания.
            </p>

            {data.events.length === 0 && (
              <p>Начислений пока нет.</p>
            )}

            {data.events.map(event => (
              <div
                className="progress-event"
                key={event.key}
              >
                <div>
                  <strong>{event.title}</strong>

                  <small className="muted">
                    {date(event.created_at)}
                  </small>
                </div>

                <strong className="accent">
                  +{event.points} XP
                </strong>
              </div>
            ))}
          </section>
        </>
      )}
    </div>
  )
}