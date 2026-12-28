import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router'
import { ApiError, request } from '../api/client'
import './group-analytics.css'

interface Bin {
  start: number
  end: number
  count: number
}

interface Report {
  group_id: number
  group_name: string
  generated_at: string
  lab_version: number
  participants: number
  total_steps: number
  average_progress: number | null
  finished: number
  histogram: Bin[]

  topics: {
    id: number
    title: string
    theory: number
    quiz: number
    lab: number
    completed: number
    quiz_attempts: number
    quiz_failed: number
    lab_attempts: number
    lab_failed: number
  }[]
}

const interval = (bin: Bin) =>
  `[${bin.start}; ${bin.end}${bin.end === 100 ? ']' : ')'} %`

const errorText = (error: unknown) =>
  error instanceof ApiError
    ? error.status === 401
      ? 'Сессия недействительна. Обновите страницу и войдите снова.'
      : error.message
    : 'Не удалось загрузить данные.'

function Histogram({ bins }: { bins: Bin[] }) {
  const max = Math.max(
    1,
    ...bins.map(bin => bin.count),
  )

  return (
    <>
      <div className="ga-scroll">
        <svg
          viewBox="0 0 600 250"
          className="ga-chart"
          role="img"
          aria-label="Число участников по интервалам прогресса; точные значения в таблице ниже"
        >
          <line
            x1={50}
            y1={210}
            x2={550}
            y2={210}
            stroke="var(--border)"
          />

          {bins.map((bin, index) => {
            const height = bin.count / max * 160

            return (
              <g key={bin.start}>
                <rect
                  x={50 + index * 100}
                  y={210 - height}
                  width={100}
                  height={height}
                  fill="var(--accent)"
                  stroke="var(--surface)"
                >
                  <title>
                    {interval(bin)}: {bin.count} участников
                  </title>
                </rect>

                <text
                  x={100 + index * 100}
                  y={200 - height}
                  textAnchor="middle"
                >
                  {bin.count}
                </text>
              </g>
            )
          })}

          {[0, 20, 40, 60, 80, 100].map((value, index) => (
            <text
              key={value}
              x={50 + index * 100}
              y={235}
              textAnchor="middle"
            >
              {value}%
            </text>
          ))}
        </svg>
      </div>

      <div className="ga-scroll">
        <table className="ga-table">
          <caption>
            Точные значения распределения
          </caption>

          <thead>
            <tr>
              <th>Прогресс</th>
              <th>Участников</th>
            </tr>
          </thead>

          <tbody>
            {bins.map(bin => (
              <tr key={bin.start}>
                <td>{interval(bin)}</td>
                <td>{bin.count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

function Analytics({ groupId }: { groupId: string }) {
  const [report, setReport] = useState<Report | null>(null)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const [downloading, setDownloading] = useState(false)
  const [downloadError, setDownloadError] = useState('')
  const download = useRef<AbortController | null>(null)

  useEffect(() => {
    const controller = new AbortController()

    request<Report>(
      `/groups/${groupId}/analytics`,
      { signal: controller.signal },
    )
      .then(data => {
        if (!controller.signal.aborted) {
          setReport(data)
        }
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) {
          setError(errorText(cause))
        }
      })

    return () => controller.abort()
  }, [groupId, reload])

  useEffect(() => () => download.current?.abort(), [])

  async function exportCsv() {
    if (download.current) return

    const controller = new AbortController()
    download.current = controller

    setDownloading(true)
    setDownloadError('')

    try {
      const response = await fetch(
        `/api/v1/groups/${groupId}/results.csv`,
        {
          credentials: 'same-origin',
          headers: { Accept: 'text/csv' },
          signal: controller.signal,
        },
      )

      if (!response.ok) {
        const body = await response.json().catch(() => null)

        throw new ApiError(
          response.status,
          typeof body?.detail === 'string'
            ? body.detail
            : 'Выгрузка не выполнена.',
        )
      }

      if (
        !response.headers
          .get('Content-Type')
          ?.startsWith('text/csv')
      ) {
        throw new ApiError(
          502,
          'Сервер вернул не CSV. Проверьте подключение маршрута.',
        )
      }

      const blob = await response.blob()

      if (controller.signal.aborted) return

      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')

      link.href = url
      link.download = `group-${groupId}-results.csv`

      document.body.appendChild(link)
      link.click()
      link.remove()

      window.setTimeout(
        () => URL.revokeObjectURL(url),
        1000,
      )
    } catch (cause) {
      if (!controller.signal.aborted) {
        setDownloadError(errorText(cause))
      }
    } finally {
      download.current = null

      if (!controller.signal.aborted) {
        setDownloading(false)
      }
    }
  }

  return (
    <div className="ga-page">
      <Link to="/groups">
        ← Учебные группы
      </Link>

      <header className="page-heading">
        <span className="eyebrow">
          Аналитика обучения
        </span>

        <h1>
          {report?.group_name ?? 'Статистика группы'}
        </h1>

        <p className="muted">
          Весь базовый курс и текущие участники,
          включая заблокированные аккаунты.
          Учитываются результаты до вступления.
          Это не оценки за назначения.
        </p>
      </header>

      <div className="ga-actions">
        <button
          type="button"
          className="primary-button"
          disabled={!report && !error}
          onClick={() => {
            setReport(null)
            setError('')
            setReload(n => n + 1)
          }}
        >
          Обновить статистику
        </button>

        {report && (
          <button
            type="button"
            className="ga-button"
            disabled={downloading}
            onClick={() => void exportCsv()}
          >
            {downloading
              ? 'Подготовка CSV...'
              : 'Скачать результаты CSV'}
          </button>
        )}
      </div>

      {(error || downloadError) && (
        <p className="error" role="alert">
          {error || downloadError}
        </p>
      )}

      {!report && !error && (
        <p role="status">
          Расчёт статистики...
        </p>
      )}

      {report && (
        <>
          <div className="ga-metrics">
            <section className="panel ga-panel">
              <span>Участников</span>
              <strong>{report.participants}</strong>
            </section>

            <section className="panel ga-panel">
              <span>Средний прогресс</span>

              <strong>
                {report.average_progress === null
                  ? '—'
                  : `${report.average_progress.toLocaleString('ru-RU')}%`}
              </strong>
            </section>

            <section className="panel ga-panel">
              <span>Завершили курс</span>
              <strong>{report.finished}</strong>
            </section>
          </div>

          <section className="panel ga-panel">
            <h2>Распределение прогресса</h2>

            <p className="muted">
              Прогресс — доля выполненных элементов
              из {report.total_steps}.
              Верхняя граница интервала не включается,
              кроме 100% в последнем.
            </p>

            {report.participants
              ? <Histogram bins={report.histogram} />
              : (
                <p>
                  В группе нет участников.
                  Распределение пока не сформировано.
                </p>
              )}
          </section>

          <section className="panel ga-panel">
            <h2>Освоение тем</h2>

            <p className="muted">
              Теория, тест, практика — число участников
              с зачтённым этапом. Повторные успешные попытки
              не увеличивают эти показатели.
            </p>

            <div className="ga-scroll">
              <table className="ga-table">
                <caption>
                  Текущая версия лабораторных:{' '}
                  {report.lab_version}
                </caption>

                <thead>
                  <tr>
                    <th>Тема</th>
                    <th>Теория</th>
                    <th>Тест</th>
                    <th>Практика</th>
                    <th>Все три этапа</th>
                    <th>
                      Тест: неуспешных / всех попыток
                    </th>
                    <th>
                      Практика: неуспешных / всех попыток
                    </th>
                  </tr>
                </thead>

                <tbody>
                  {report.topics.map(topic => (
                    <tr key={topic.id}>
                      <th scope="row">{topic.title}</th>
                      <td>{topic.theory}</td>
                      <td>{topic.quiz}</td>
                      <td>{topic.lab}</td>
                      <td>{topic.completed}</td>

                      <td>
                        {topic.quiz_failed}
                        {' / '}
                        {topic.quiz_attempts}
                      </td>

                      <td>
                        {topic.lab_failed}
                        {' / '}
                        {topic.lab_attempts}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <p className="muted">
              Неуспешная попытка практики — отправленное
              решение, которое не прошло все проверки.
              Это не число отдельных ошибок
              и не число студентов.
            </p>
          </section>

          <section className="panel ga-panel">
            <h2>О выгрузке</h2>

            <p>
              Одна строка CSV соответствует одному участнику
              и одной теме: шесть строк на человека.
              Файл содержит имена, email, состояния этапов,
              число попыток и лучший результат теста.
              XP в этот файл не включается.
            </p>

            <p className="muted">
              UTF-8, разделитель «;».
              Потенциальные формулы в текстовых полях
              получают префикс «Текст: ».
              Данные в базе не изменяются.
              Не публикуйте выгрузку с реальными
              персональными данными в репозитории.
            </p>

            <p className="muted">
              Сформировано:{' '}
              {new Date(
                report.generated_at,
              ).toLocaleString('ru-RU')}.
              При скачивании CSV создаётся новый срез данных.
            </p>

            <Link to={`/groups/${groupId}/results`}>
              К индивидуальным результатам →
            </Link>
          </section>
        </>
      )}
    </div>
  )
}

export default function GroupAnalyticsPage() {
  const { groupId } = useParams<{ groupId: string }>()

  if (!groupId || !/^[1-9]\d*$/.test(groupId)) {
    return (
      <Link to="/groups">
        К учебным группам
      </Link>
    )
  }

  return <Analytics key={groupId} groupId={groupId} />
}
