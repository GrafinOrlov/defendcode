import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { ArrowRight, Compass } from 'lucide-react'
import { ApiError, request } from '../api/client'
import './recommendations.css'

interface Attempt {
  errors: number
  total: number
  passed: boolean
}

interface Recommendation {
  slug: string
  title: string
  cwe_id: number
  theory_completed: boolean
  quiz_passed: boolean
  lab_passed: boolean
  next_action: 'theory' | 'quiz' | 'lab'
  quiz_attempt: Attempt | null
  lab_attempt: Attempt | null
  distance: number | null
  error_basis: 'quiz' | 'lab' | null
  graph_points: number
  error_points: number
  readiness_points: number
  priority: number
}

const reasons = {
  failed_quiz: 'Последний неуспешный тест среди незачтённых этапов',
  failed_lab: 'Последняя неуспешная практика среди незачтённых этапов',
  recent_quiz: 'Последняя попытка тестирования',
  recent_lab: 'Последняя попытка практического задания',
  recent_theory: 'Последняя изученная теория',
}

interface Recommendations {
  anchor: {
    slug: string
    title: string
    cwe_id: number
    reason: keyof typeof reasons
  } | null
  total_topics: number
  completed_topics: number
  items: Recommendation[]
}

const actions = {
  theory: 'Изучить теорию',
  quiz: 'Пройти тест',
  lab: 'Выполнить лабораторную',
}

const format = (value: number) => value.toLocaleString('ru-RU', {
  maximumFractionDigits: 2,
})

export default function RecommendationsPage() {
  const [data, setData] = useState<Recommendations | null>(null)
  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    request<Recommendations>('/recommendations', {
      signal: controller.signal,
    })
      .then(result => {
        if (!controller.signal.aborted) setData(result)
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) {
          setError(cause instanceof ApiError
            ? cause.message
            : 'Не удалось загрузить рекомендации.')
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
        <span className="eyebrow">Персональное обучение</span>
        <h1>Рекомендации</h1>
        <p className="muted">
          Теория, тесты и практика с учётом ваших результатов.
        </p>
      </header>

      <button
        type="button"
        className="primary-button recommend-refresh"
        onClick={refresh}
        disabled={!data && !error}
      >
        Обновить рекомендации
      </button>

      {error ? (
        <p className="error" role="alert">{error}</p>
      ) : !data ? (
        <p className="muted" role="status">Расчёт рекомендаций...</p>
      ) : (
        <>
          <section className="panel recommend-panel">
            <div className="brand-icon">
              <Compass size={26} />
            </div>

            <h2>Ваш учебный маршрут</h2>

            <p>
              Полностью завершено {data.completed_topics} из{' '}
              {data.total_topics} тем: теория, тест и лабораторная.
            </p>

            {data.anchor ? (
              <>
                <p className="muted">
                  {reasons[data.anchor.reason]}
                </p>

                <Link to={`/learning/${data.anchor.slug}`}>
                  {data.anchor.title} · CWE-{data.anchor.cwe_id}
                </Link>
              </>
            ) : (
              <p className="muted">
                Пока нет истории обучения. Сохраняется порядок курса.
              </p>
            )}

            <p>
              <Link to="/progress">Открыть общий прогресс →</Link>
            </p>
          </section>

          {data.items.length === 0 && (
            <section className="panel recommend-panel">
              <h2>
                {data.total_topics
                  ? 'Все три части каждой темы пройдены!'
                  : 'Темы ещё не загружены'}
              </h2>

              <Link to="/learning">
                Вернуться к учебным темам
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
                  Приоритет: {format(item.priority)} / 100
                </strong>
              </div>

              <h2>{item.title}</h2>

              <p>{actions[item.next_action]}</p>

              <progress
                className="recommend-progress"
                value={item.priority}
                max={100}
                aria-label="Приоритет темы, не оценка знаний"
              />

              <p className="muted">
                Теория: {
                  item.theory_completed
                    ? 'изучена'
                    : 'не изучена'
                }
                {' · '}Тест: {
                  item.quiz_passed
                    ? 'пройден'
                    : 'не пройден'
                }
                {' · '}Практика: {
                  item.lab_passed
                    ? 'выполнена'
                    : 'не выполнена'
                }
              </p>

              <p className="muted">
                {item.quiz_attempt
                  ? `Ошибок в последнем тесте: ${item.quiz_attempt.errors} из ${item.quiz_attempt.total}.`
                  : 'Попыток тестирования пока нет.'}
              </p>

              <p className="muted">
                {item.lab_attempt
                  ? `Не пройдено проверок последней практики: ${item.lab_attempt.errors} из ${item.lab_attempt.total}.`
                  : 'Попыток практики пока нет.'}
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
                      : `Расстояние от опорного CWE: ${item.distance} рёбер.`}
                </p>

                <dl>
                  <div>
                    <dt>Близость CWE</dt>
                    <dd>{format(item.graph_points)} / 50</dd>
                  </div>

                  <div>
                    <dt>Ошибки незачтённых этапов</dt>
                    <dd>{format(item.error_points)} / 30</dd>
                  </div>

                  <div>
                    <dt>Готовность к следующему заданию</dt>
                    <dd>{format(item.readiness_points)} / 20</dd>
                  </div>
                </dl>

                <p className="muted">
                  {item.error_basis === 'lab'
                    ? 'На приоритет влияет последняя неуспешная лабораторная.'
                    : item.error_basis === 'quiz'
                      ? 'На приоритет влияет последний неуспешный тест.'
                      : 'Ошибки не добавляют приоритет.'}
                  {' '}Берётся большая доля ошибок теста или практики,
                  а не их сумма. Уже зачтённые этапы не отменяются.
                </p>

                <p className="muted">
                  В практике учитываются проверки функциональности
                  и безопасности. При ошибке синтаксиса учитывается
                  только проверка синтаксиса.
                </p>
              </details>

              <Link
                className="text-link"
                to={`/${item.next_action === 'lab' ? 'practice' : 'learning'}/${item.slug}`}
              >
                {actions[item.next_action]}
                <ArrowRight size={18} />
              </Link>
            </article>
          ))}

          <p className="muted">
            Приоритет — объяснимая эвристика, а не оценка знаний или XP.
            Рекомендации не ограничивают свободный выбор задания.
          </p>
        </>
      )}
    </div>
  )
}