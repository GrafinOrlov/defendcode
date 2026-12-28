import MoodleBindings from '../components/MoodleBindings'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { ApiError, request } from '../api/client'
import './moodle.css'

interface Configuration {
  state: 'configured' | 'not_configured' | 'invalid'
  url: string | null
  message: string
}

interface Check {
  checked_at: string
  site_name: string
  release: string
  service_user_id: number
  courses: {
    id: number
    fullname: string
    shortname: string
  }[]
}

const errorText = (cause: unknown) =>
  cause instanceof ApiError
    ? cause.message
    : 'Не удалось выполнить запрос.'

export default function MoodlePage() {
  const [config, setConfig] =
    useState<Configuration | null>(null)

  const [result, setResult] =
    useState<Check | null>(null)

  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const activeCheck =
    useRef<AbortController | null>(null)

  useEffect(() => {
    const controller = new AbortController()

    request<Configuration>(
      '/integrations/moodle',
      { signal: controller.signal },
    )
      .then(data => {
        if (!controller.signal.aborted) {
          setConfig(data)
        }
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) {
          setError(errorText(cause))
        }
      })

    return () => {
      controller.abort()
      activeCheck.current?.abort()
    }
  }, [])

  async function check() {
    if (activeCheck.current) return

    const controller = new AbortController()
    activeCheck.current = controller

    setBusy(true)
    setError('')
    setResult(null)

    try {
      const data = await request<Check>(
        '/integrations/moodle/check',
        {
          method: 'POST',
          signal: controller.signal,
        },
      )

      if (!controller.signal.aborted) {
        setResult(data)
      }

    } catch (cause) {
      if (!controller.signal.aborted) {
        setError(errorText(cause))
      }

    } finally {
      if (!controller.signal.aborted) {
        activeCheck.current = null
        setBusy(false)
      }
    }
  }

  return (
    <div className="moodle-page">
      <header className="page-heading">
        <span className="eyebrow">
          Внешняя учебная система
        </span>

        <h1>Подключение Moodle</h1>

        <p className="muted">
          Проверка связи, чтение курсов и сопоставление групп. Оценки и данные студентов
          DefendCode пока не передаются.
        </p>
      </header>

      <section className="panel moodle-panel">
        <h2>Настройки подключения</h2>

        {!config && !error && (
          <p role="status">
            Загрузка настроек...
          </p>
        )}

        {config && (
          <>
            <p>{result ? 'Последняя проверка подключения успешна.' : config.message}</p>

            {config.url && (
              <p className="moodle-url">
                Адрес: {config.url}
              </p>
            )}

            <p className="muted">
              Токен задаётся на сервере через .env.
              В браузер он не передаётся.
              Наличие настроек ещё не означает
              успешное соединение.
            </p>
          </>
        )}

        <div className="moodle-actions">
          <button
            type="button"
            className="primary-button"
            disabled={
              busy ||
              config?.state !== 'configured'
            }
            onClick={() => void check()}
          >
            {busy
              ? 'Проверка Moodle...'
              : 'Проверить подключение'}
          </button>

          <button
            type="button"
            className="moodle-button"
            disabled={busy}
            onClick={() => window.location.reload()}
          >
            Обновить страницу
          </button>
        </div>

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </section>

      {result && (
        <section className="panel moodle-panel">
          <p className="notice" role="status">
            Связь подтверждена двумя запросами API.
          </p>

          <h2>{result.site_name}</h2>

          <p>Версия Moodle: {result.release}</p>

          <p>
            ID сервисного пользователя в Moodle:{' '}
            {result.service_user_id}
          </p>

          <p className="muted">
            Проверено:{' '}
            {new Date(
              result.checked_at,
            ).toLocaleString('ru-RU')}
          </p>

          <h3>Курсы сервисного пользователя</h3>

          <p className="muted">
            Это курсы, в которые он зачислен
            и к которым имеет доступ,
            а не все курсы сайта.
            Соответствия группам DefendCode настраиваются ниже.
          </p>

          {result.courses.length === 0 && (
            <p>
              Курсов нет. Проверьте зачисление
              сервисного пользователя в Moodle.
            </p>
          )}

          {result.courses.map(course => (
            <article
              className="moodle-course"
              key={course.id}
            >
              <strong>{course.fullname}</strong>

              <p className="muted">
                {course.shortname}
                {' · '}
                Moodle ID {course.id}
              </p>
            </article>
          ))}
        </section>
      )}

      <MoodleBindings
        courses={result?.courses ?? []}
        moodleUrl={config?.url ?? null}
        checked={result !== null}
      />

      <Link to="/admin">
        К администрированию →
      </Link>
    </div>
  )
}
