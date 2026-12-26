import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { ApiError, request } from '../api/client'
import './analytics.css'

interface Source {
  code: string
  publisher: string
  url: string
  license_url: string
  version: string | null
  source_date: string | null
  loaded_at: string | null
  sha256: string | null
  counts: Record<string, number>
}

interface Summary {
  counts: {
    weaknesses: number
    relations: number
    vulnerabilities: number
    cve_cwe_links: number
    with_cvss31: number
  }
  sources: Source[]
}

interface Bin {
  start: number
  end: number
  count: number
}

interface Topic {
  slug: string
  title: string
  cwe_id: number
  cve_count: number
}

interface Statistics {
  year: number | null
  total: number
  with_cvss31: number
  without_cvss31: number
  average_cvss31: number | null
  histogram: Bin[]
  by_topic: Topic[]
}

const format = (n: number) => n.toLocaleString('ru-RU')

function interval(bin: Bin) {
  return `${bin.start}–${bin.end}${
    bin.end === 10
      ? ' включительно'
      : ' (верхняя граница не входит)'
  }`
}

function Metric({
  label,
  value,
  note,
}: {
  label: string
  value: string
  note?: string
}) {
  return (
    <div className="panel analytics-metric">
      <span className="muted">{label}</span>
      <strong>{value}</strong>

      {note && (
        <small className="muted">{note}</small>
      )}
    </div>
  )
}

function Histogram({ bins }: { bins: Bin[] }) {
  const max = Math.max(
    1,
    ...bins.map(bin => bin.count),
  )

  const left = 64
  const top = 24
  const height = 190
  const width = 550
  const baseline = top + height
  const step = width / 10

  const ticks = [
    ...new Set([0, Math.floor(max / 2), max]),
  ]

  return (
    <>
      <div className="analytics-chart-scroll">
        <svg
          viewBox="0 0 640 258"
          className="analytics-histogram"
          role="img"
          aria-label="Распределение оценок CVSS 3.1 по десяти интервалам"
        >
          {ticks.map(tick => {
            const y = baseline - tick / max * height

            return (
              <g key={tick}>
                <line
                  x1={left}
                  x2={left + width}
                  y1={y}
                  y2={y}
                  stroke="var(--border)"
                />

                <text
                  x={left - 8}
                  y={y + 4}
                  textAnchor="end"
                >
                  {format(tick)}
                </text>
              </g>
            )
          })}

          {bins.map(bin => {
            const h = bin.count / max * height

            return (
              <rect
                key={bin.start}
                x={left + bin.start * step}
                y={baseline - h}
                width={step}
                height={h}
                fill="var(--accent)"
                stroke="var(--surface)"
                strokeWidth={0.6}
              >
                <title>
                  {interval(bin)}: {format(bin.count)}
                </title>
              </rect>
            )
          })}

          {Array.from({ length: 11 }, (_, i) => (
            <text
              key={i}
              x={left + i * step}
              y={baseline + 20}
              textAnchor="middle"
            >
              {i}
            </text>
          ))}

          <text
            x={left + width / 2}
            y={253}
            textAnchor="middle"
          >
            CVSS 3.1
          </text>
        </svg>
      </div>

      <details className="analytics-details">
        <summary>
          Точные значения по интервалам
        </summary>

        <table className="analytics-table">
          <thead>
            <tr>
              <th>Интервал</th>
              <th>Количество CVE</th>
            </tr>
          </thead>

          <tbody>
            {bins.map(bin => (
              <tr key={bin.start}>
                <td>{interval(bin)}</td>
                <td>{format(bin.count)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </>
  )
}

export default function AnalyticsPage() {
  const [year, setYear] = useState('')
  const [reload, setReload] = useState(0)

  const [data, setData] = useState<{
    summary: Summary
    stats: Statistics
  } | null>(null)

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()

    const options = {
      signal: controller.signal,
    }

    const query = year
      ? `?year=${encodeURIComponent(year)}`
      : ''

    Promise.all([
      request<Summary>(
        '/catalog/summary',
        options,
      ),

      request<Statistics>(
        `/catalog/statistics${query}`,
        options,
      ),
    ])
      .then(([summary, stats]) => {
        if (!controller.signal.aborted) {
          setData({ summary, stats })
        }
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) {
          setError(
            cause instanceof ApiError
              ? cause.message
              : 'Не удалось загрузить статистику.',
          )
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      })

    return () => controller.abort()
  }, [year, reload])

  const years = data?.summary.sources.flatMap(source => {
    const match = /^nvd-(\d{4})$/.exec(source.code)

    return match && source.loaded_at
      ? [match[1]]
      : []
  }).sort() ?? []

  function refresh() {
    setError('')
    setLoading(true)
    setReload(value => value + 1)
  }

  const stats = data?.stats

  const topics = [
    ...(stats?.by_topic ?? []),
  ].sort((a, b) => b.cve_count - a.cve_count)

  const maxTopic = Math.max(
    1,
    ...topics.map(topic => topic.cve_count),
  )

  const coverage = stats?.total
    ? 100 * stats.with_cvss31 / stats.total
    : 0

  return (
    <div className="analytics-page">
      <header className="page-heading">
        <span className="eyebrow">
          Открытые данные
        </span>

        <h1>Аналитика уязвимостей</h1>

        <p className="muted">
          Каталоги MITRE CWE и NIST NVD,
          импортированные в DefendCode.
        </p>
      </header>

      <div className="panel analytics-panel analytics-toolbar">
        <label>
          Год идентификатора CVE

          <select
            value={year}
            onChange={event => {
              setError('')
              setLoading(true)
              setYear(event.target.value)
            }}
          >
            <option value="">
              Все загруженные годы
            </option>

            {years.map(value => (
              <option
                key={value}
                value={value}
              >
                {value}
              </option>
            ))}
          </select>
        </label>

        <button
          className="primary-button"
          onClick={refresh}
          disabled={loading}
        >
          Обновить
        </button>
      </div>

      {loading ? (
        <p className="muted" role="status">
          Загрузка статистики...
        </p>
      ) : error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : data && stats ? (
        <>
          <div className="analytics-metrics">
            <Metric
              label="Типы недостатков CWE"
              value={format(data.summary.counts.weaknesses)}
              note="Весь каталог"
            />

            <Metric
              label="Связи CWE"
              value={format(data.summary.counts.relations)}
              note="Весь каталог"
            />

            <Metric
              label="Записи CVE"
              value={format(stats.total)}
              note="Выбранная выгрузка"
            />

            <Metric
              label="С оценкой CVSS 3.1"
              value={format(stats.with_cvss31)}
              note={`${coverage.toFixed(1)}% выборки`}
            />
          </div>

          <section className="panel analytics-panel">
            <h2>CVE по учебным темам</h2>

            <p className="muted">
              Учитываются прямые соответствия
              идентификаторам CWE.
            </p>

            <div className="analytics-topic-bars">
              {topics.map(topic => (
                <div
                  key={topic.slug}
                  className="analytics-topic"
                >
                  <div className="analytics-row">
                    <Link to={`/learning/${topic.slug}`}>
                      {topic.title} · CWE-{topic.cwe_id}
                    </Link>

                    <strong>
                      {format(topic.cve_count)}
                    </strong>
                  </div>

                  <div className="analytics-track">
                    <div
                      className="analytics-fill"
                      style={{
                        width: `${
                          topic.cve_count / maxTopic * 100
                        }%`,
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>

            <p className="muted analytics-footnote">
              Одна CVE может соответствовать
              нескольким CWE. Число зарегистрированных
              CVE не измеряет распространённость
              всех уязвимостей.
            </p>
          </section>

          <section className="panel analytics-panel">
            <h2>Гистограмма оценок CVSS 3.1</h2>

            <p className="muted">
              Десять равных интервалов от 0 до 10.
              Значение 10 включено в последний интервал.
            </p>

            <div className="analytics-metrics analytics-metrics-small">
              <Metric
                label="Средняя оценка"
                value={
                  stats.average_cvss31 === null
                    ? '—'
                    : format(stats.average_cvss31)
                }
              />

              <Metric
                label="Без CVSS 3.1"
                value={format(stats.without_cvss31)}
                note="Исключены из гистограммы"
              />
            </div>

            <Histogram bins={stats.histogram} />
          </section>

          <section className="panel analytics-panel">
            <h2>Источники данных</h2>

            <p className="muted">
              Версии и сведения о фактических загрузках
              из журнала импорта.
            </p>

            {data.summary.sources.map(source => (
              <article
                className="analytics-source"
                key={source.code}
              >
                <h3>
                  {source.code.toUpperCase()} ·{' '}
                  {source.publisher}
                </h3>

                <p>
                  Версия: {source.version ?? '—'}
                </p>

                <p>
                  Дата источника: {
                    source.source_date ?? '—'
                  }
                </p>

                <p>
                  Загружено: {
                    source.loaded_at
                      ? new Date(
                          source.loaded_at,
                        ).toLocaleString('ru-RU')
                      : '—'
                  }
                </p>

                <div className="analytics-source-links">
                  <a
                    href={source.url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Исходная выгрузка
                  </a>

                  <a
                    href={source.license_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Условия использования
                  </a>
                </div>

                <details className="analytics-details">
                  <summary>
                    Контрольная сумма SHA-256
                  </summary>

                  <code className="analytics-hash">
                    {source.sha256 ?? '—'}
                  </code>
                </details>
              </article>
            ))}

            <p className="muted analytics-footnote">
              Год выгрузки определяется идентификатором
              CVE и может отличаться от года публикации.
              Отклонённые записи не включены.
            </p>
          </section>
        </>
      ) : null}
    </div>
  )
}