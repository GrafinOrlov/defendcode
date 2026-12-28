import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { ApiError, request } from '../api/client'
import './practice.css'

interface Task {
  slug: string
  title: string
  topic_title: string
  cwe_id: number
  description: string
  attempts_count: number
  passed: boolean
}

interface Check {
  group: 'syntax' | 'functional' | 'security'
  label: string
  passed: boolean
}

interface Attempt {
  id: number
  source: string
  passed: boolean
  feedback: Check[]
  created_at: string
  diff: string | null
}

interface TaskDetail extends Task {
  starter: string
  hint: string
  reference: string | null
  attempts: Attempt[]
}

interface SubmissionResult {
  attempt: Attempt
  reference: string | null
}

const groups = {
  syntax: 'Синтаксис',
  functional: 'Функциональность',
  security: 'Безопасность',
}

function errorMessage(cause: unknown) {
  return cause instanceof ApiError
    ? cause.message
    : 'Не удалось связаться с сервером.'
}

export default function PracticePage() {
  const [tasks, setTasks] = useState<Task[] | null>(null)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    request<Task[]>('/practice/tasks', {
      signal: controller.signal,
    })
      .then(data => {
        if (!controller.signal.aborted) setTasks(data)
      })
      .catch(cause => {
        if (!controller.signal.aborted) {
          setError(errorMessage(cause))
        }
      })

    return () => controller.abort()
  }, [reload])

  return (
    <div className="practice-page">
      <header className="page-heading">
        <span className="eyebrow">
          Практическое обучение
        </span>

        <h1>Учебная песочница</h1>

        <p className="muted">
          Исправляйте код и проверяйте его
          функциональность и безопасность.
        </p>
      </header>

      {error ? (
        <section className="panel practice-panel">
          <p role="alert" className="error">{error}</p>

          <button
            className="primary-button"
            onClick={() => {
              setError('')
              setReload(n => n + 1)
            }}
          >
            Повторить
          </button>
        </section>
      ) : !tasks ? (
        <p className="muted" role="status">
          Загрузка заданий...
        </p>
      ) : (
        <>
          <section className="panel practice-panel">
            <h2>
              Выполнено {
                tasks.filter(t => t.passed).length
              } из {tasks.length}
            </h2>

            <progress
              className="practice-progress"
              max={tasks.length || 1}
              value={tasks.filter(t => t.passed).length}
              aria-label="Прогресс практики"
            />
          </section>

          <div className="practice-grid">
            {tasks.map(task => (
              <Link
                className="panel practice-panel practice-card"
                key={task.slug}
                to={`/practice/${task.slug}`}
              >
                <span className="eyebrow">
                  CWE-{task.cwe_id} · {task.topic_title}
                </span>

                <h2>{task.title}</h2>

                <p className="muted">
                  {task.description}
                </p>

                <p className="accent">
                  {task.passed
                    ? 'Выполнено'
                    : 'Не выполнено'}
                </p>

                <small className="muted">
                  Попыток: {task.attempts_count}
                </small>

                <strong className="accent">
                  Открыть редактор →
                </strong>
              </Link>
            ))}
          </div>

          {tasks.length === 0 && (
            <p className="muted">
              Задания ещё не доступны.
            </p>
          )}
        </>
      )}
    </div>
  )
}

export function PracticeTaskPage() {
  const { slug } = useParams<{ slug: string }>()

  return slug
    ? <TaskEditor key={slug} slug={slug} />
    : <Link to="/practice">К заданиям</Link>
}

function Feedback({ attempt }: { attempt: Attempt }) {
  return (
    <div className="practice-feedback">
      <p className={attempt.passed ? 'notice' : 'error'}>
        {attempt.passed
          ? 'Все проверки пройдены'
          : 'Решение требует доработки'}
      </p>

      {attempt.feedback.map((check, i) => (
        <div className="practice-check" key={i}>
          <div>
            <small className="muted">
              {groups[check.group]}
            </small>

            <p>{check.label}</p>
          </div>

          <strong
            className={
              check.passed
                ? 'accent'
                : 'practice-failed'
            }
          >
            {check.passed ? 'Пройдено' : 'Ошибка'}
          </strong>
        </div>
      ))}
    </div>
  )
}

function TaskEditor({ slug }: { slug: string }) {
  const [data, setData] =
    useState<TaskDetail | null>(null)

  const [source, setSource] = useState('')
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')

  const path = `/practice/tasks/${encodeURIComponent(slug)}`

  useEffect(() => {
    const controller = new AbortController()

    request<TaskDetail>(path, {
      signal: controller.signal,
    })
      .then(task => {
        if (!controller.signal.aborted) {
          setData(task)

          setSource(
            task.attempts[0]?.source ?? task.starter,
          )
        }
      })
      .catch(cause => {
        if (!controller.signal.aborted) {
          setError(errorMessage(cause))
        }
      })

    return () => controller.abort()
  }, [path, reload])

  async function submit() {
    if (busy || !source.trim()) return

    setBusy(true)
    setActionError('')

    try {
      const result = await request<SubmissionResult>(
        `${path}/attempts`,
        {
          method: 'POST',
          body: JSON.stringify({ source }),
        },
      )

      setData(current => current && ({
        ...current,

        passed:
          current.passed || result.attempt.passed,

        reference:
          result.reference ?? current.reference,

        attempts_count:
          current.attempts_count + 1,

        attempts: [
          result.attempt,
          ...current.attempts,
        ].slice(0, 20),
      }))

    } catch (cause) {
      setActionError(errorMessage(cause))
    } finally {
      setBusy(false)
    }
  }

  if (!data) return (
    <div className="practice-page">
      <Link to="/practice">
        ← Все задания
      </Link>

      {error ? (
        <section className="panel practice-panel">
          <p className="error" role="alert">
            {error}
          </p>

          <button
            className="primary-button"
            onClick={() => {
              setError('')
              setReload(n => n + 1)
            }}
          >
            Повторить
          </button>
        </section>
      ) : (
        <p className="muted" role="status">
          Загрузка задания...
        </p>
      )}
    </div>
  )

  const latest = data.attempts[0]

  return (
    <div className="practice-page">
      <Link to="/practice">
        ← Все задания
      </Link>

      <header className="page-heading">
        <span className="eyebrow">
          CWE-{data.cwe_id}
        </span>

        <h1>{data.title}</h1>

        <p className="muted">
          {data.description}
        </p>

        <Link to={`/learning/${slug}`}>
          Перейти к теории
        </Link>
      </header>

      <section className="panel practice-panel">
        <div className="practice-row">
          <h2>Редактор решения</h2>

          <span className="muted">
            Python · {source.length}/3000
          </span>
        </div>

        <p className="muted">
          Одна функция solve с одним выражением return.
          Сохраните исходные параметры функции.
        </p>

        <textarea
          className="practice-editor"
          aria-label="Код решения"
          value={source}
          maxLength={3000}
          rows={10}
          spellCheck={false}
          autoCapitalize="off"
          autoCorrect="off"
          disabled={busy}
          onChange={event => setSource(event.target.value)}
        />

        <div className="practice-row">
          <button
            className="primary-button"
            onClick={submit}
            disabled={busy || !source.trim()}
          >
            {busy
              ? 'Проверка...'
              : 'Проверить решение'}
          </button>

          <button
            className="practice-button"
            disabled={busy}
            onClick={() => setSource(data.starter)}
          >
            Сбросить код
          </button>
        </div>

        {actionError && (
          <p className="error" role="alert">
            {actionError}
          </p>
        )}

        <details className="practice-details">
          <summary>Подсказка</summary>
          <p>{data.hint}</p>
        </details>
      </section>

      {latest && (
        <section className="panel practice-panel">
          <h2>Последняя проверка</h2>
          <Feedback attempt={latest} />
        </section>
      )}

      {data.reference !== null && (
        <section className="panel practice-panel">
          <h2>Эталонное решение</h2>

          <p className="muted">
            Вы уже успешно выполнили это задание.
          </p>

          <pre className="practice-code">
            {data.reference}
          </pre>

          {latest?.passed && (
            <details className="practice-details">
              <summary>
                Сравнение с эталоном (diff)
              </summary>

              <pre className="practice-code">
                {latest.diff ||
                  'Решение совпадает с эталоном по строкам.'}
              </pre>
            </details>
          )}
        </section>
      )}

      <section className="panel practice-panel">
        <h2>
          История попыток · {data.attempts_count}
        </h2>

        {data.attempts.length === 0 && (
          <p className="muted">
            Попыток пока нет.
          </p>
        )}

        {data.attempts_count > 20 && (
          <p className="muted">
            Показаны последние 20 попыток.
          </p>
        )}

        {data.attempts.map(attempt => (
          <details
            className="practice-details"
            key={attempt.id}
          >
            <summary>
              {attempt.passed
                ? 'Выполнено'
                : 'Не выполнено'}
              {' · '}
              {new Date(
                attempt.created_at,
              ).toLocaleString('ru-RU')}
            </summary>

            <pre className="practice-code">
              {attempt.source}
            </pre>

            <button
              className="practice-button"
              disabled={busy}
              onClick={() => setSource(attempt.source)}
            >
              Вернуть код в редактор
            </button>

            <Feedback attempt={attempt} />
          </details>
        ))}
      </section>
    </div>
  )
}