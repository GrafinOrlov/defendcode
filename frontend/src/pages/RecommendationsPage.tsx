import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { ArrowRight, Compass } from 'lucide-react'
import { ApiError, request } from '../api/client'
import './recommendations.css'

interface Recommendation {
  slug: string
  title: string
  cwe_id: number
  theory_completed: boolean
  quiz_passed: boolean
  next_action: 'theory' | 'quiz'
  last_score: number | null
  errors: number | null
  total_questions: number | null
  distance: number | null
  graph_points: number
  error_points: number
  readiness_points: number
  priority: number
}

interface Recommendations {
  anchor: {
    slug: string
    title: string
    cwe_id: number
    reason: 'failed_quiz' | 'recent_quiz' | 'recent_theory'
  } | null

  total_topics: number
  completed_topics: number
  items: Recommendation[]
}

const reasons = {
  failed_quiz: 'Последний неуспешный тест по ещё не пройденной теме',
  recent_quiz: 'Последняя попытка тестирования',
  recent_theory: 'Последняя изученная теория',
}

const format = (value: number) =>
  value.toLocaleString('ru-RU', {
    maximumFractionDigits: 2,
  })

export default function RecommendationsPage() {
  const [data, setData] =
    useState<Recommendations | null>(null)

  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    request<Recommendations>('/recommendations', {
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
              : 'Не удалось загрузить рекомендации.',
          )
        }
      })

    return () => controller.abort()
  }, [version])

  function refresh() {
    setError('')
    setData(null)
    setVersion(n => n + 1)
  }

  return (
    <div className="recommendations-page">
      <header className="page-heading">
        <span className="eyebrow">
          Персональное обучение
        </span>

        <h1>Рекомендации</h1>

        <p className="muted">
          Ваш маршрут обучения на основе
          результатов тестов и графа CWE.
        </p>
      </header>

      <button
        className="primary-button recommend-refresh"
        onClick={refresh}
        disabled={!data && !error}
      >
        Обновить рекомендации
      </button>

      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : !data ? (
        <p className="muted" role="status">
          Расчёт рекомендаций...
        </p>
      ) : (
        <>
          <section className="panel recommend-panel">
            <div className="brand-icon">
              <Compass size={26} />
            </div>

            <h2>Ваш учебный маршрут</h2>

            <p>
              Теория и тест завершены
              в {data.completed_topics} из{' '}
              {data.total_topics} тем.
            </p>

            {data.anchor ? (
              <>
                <p className="muted">
                  {reasons[data.anchor.reason]}
                </p>

                <Link
                  to={`/learning/${data.anchor.slug}`}
                >
                  {data.anchor.title} · CWE-
                  {data.anchor.cwe_id}
                </Link>
              </>
            ) : (
              <p className="muted">
                Пока нет истории обучения.
                Темы предлагаются в порядке курса.
              </p>
            )}
          </section>

          {data.items.length === 0 && (
            <section className="panel recommend-panel">
              <h2>
                {data.total_topics
                  ? 'Все темы пройдены!'
                  : 'Темы ещё не загружены'}
              </h2>

              <Link to="/learning">
                Вернуться к каталогу обучения
              </Link>
            </section>
          )}

          {data.items.map((item, index) => (
            <article
              className="panel recommend-panel"
              key={item.slug}
            >
              <div className="recommend-row">
                <span className="eyebrow">
                  {index + 1}. CWE-{item.cwe_id}
                </span>

                <strong className="accent">
                  {format(item.priority)} / 100
                </strong>
              </div>

              <h2>{item.title}</h2>

              <p>
                {item.next_action === 'theory'
                  ? 'Изучить теорию'
                  : 'Пройти тест'}
              </p>

              <progress
                className="recommend-progress"
                value={item.priority}
                max={100}
                aria-label="Приоритет темы"
              />

              <p className="muted">
                Теория: {
                  item.theory_completed
                    ? 'изучена'
                    : 'не изучена'
                }

                {' · '}

                Тест: {
                  item.quiz_passed
                    ? 'пройден'
                    : 'не пройден'
                }
              </p>

              <p className="muted">
                {item.last_score === null
                  ? 'Попыток пока нет'
                  : `Последний тест: ${item.last_score}%.
                     Ошибок: ${item.errors}
                     из ${item.total_questions}.`}
              </p>

              <details className="recommend-details">
                <summary>
                  Почему рекомендована эта тема?
                </summary>

                <p className="muted">
                  {!data.anchor
                    ? 'Опорная тема ещё не определена.'
                    : item.distance === null
                      ? 'В графе нет пути от опорной темы.'
                      : `Расстояние от опорного CWE:
                         ${item.distance} рёбер.`}
                </p>

                <dl>
                  <div>
                    <dt>Близость CWE</dt>

                    <dd>
                      {format(item.graph_points)} / 50
                    </dd>
                  </div>

                  <div>
                    <dt>Ошибки в тесте</dt>

                    <dd>
                      {format(item.error_points)} / 30
                    </dd>
                  </div>

                  <div>
                    <dt>Готовность к тесту</dt>

                    <dd>
                      {format(item.readiness_points)} / 20
                    </dd>
                  </div>
                </dl>
              </details>

              <Link
                className="text-link"
                to={`/learning/${item.slug}`}
              >
                Перейти к теме
                <ArrowRight size={18} />
              </Link>
            </article>
          ))}

          <p className="muted">
            Приоритет рассчитывается по истории
            обучения, а не по критичности CVE.
            Рекомендации не ограничивают
            свободный выбор темы.
          </p>
        </>
      )}
    </div>
  )
}