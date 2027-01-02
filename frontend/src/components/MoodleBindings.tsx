import { Link } from 'react-router'
import { useEffect, useRef, useState } from 'react'
import { ApiError, request } from '../api/client'
import './moodle-bindings.css'

interface Course {
  id: number
  fullname: string
  shortname: string
}

interface Group {
  id: number
  name: string
  owner_name: string

  link: {
    moodle_url: string
    course_id: number
    course_name: string
    course_shortname: string
    service_user_id: number
    checked_at: string
    revision: string
    matches_configuration: boolean
  } | null
}

interface Page {
  items: Group[]
  total: number
  limit: number
  offset: number
}

interface Props {
  courses: Course[]
  moodleUrl: string | null
  checked: boolean
}

const base = '/integrations/moodle/group-links'

function GroupBinding({
  group,
  courses,
  moodleUrl,
  checked,
  busy,
  onSave,
  onRemove,
}: Props & {
  group: Group
  busy: boolean
  onSave: (group: Group, courseId: number) => void
  onRemove: (group: Group) => void
}) {
  const [selected, setSelected] = useState(
    group.link?.matches_configuration
      ? String(group.link.course_id)
      : '',
  )

  const available = courses.some(
    course => String(course.id) === selected,
  )

  return (
    <article className="mb-group">
      <h3>{group.name}</h3>
      {group.link && <p><Link to={`/moodle/groups/${group.id}/students`}>Сопоставить студентов →</Link></p>}


      <p className="muted">
        Группа #{group.id}
        {' · '}
        Руководитель: {group.owner_name}
      </p>

      {group.link ? (
        <>
          <p>
            Связано с:{' '}
            <strong>{group.link.course_name}</strong>
            {' · '}
            Moodle ID {group.link.course_id}
          </p>

          <p className="muted">
            {group.link.course_shortname}
            {' · '}
            Проверено при сохранении:{' '}
            {new Date(
              group.link.checked_at,
            ).toLocaleString('ru-RU')}
          </p>

          {!group.link.matches_configuration && (
            <p className="error" role="alert">
              Текущий адрес Moodle отличается от сохранённого
              или настройки недоступны.
              Старая связь не подтверждена.
            </p>
          )}
        </>
      ) : (
        <p className="muted">
          Курс ещё не связан.
        </p>
      )}

      <div className="mb-actions">
        <label>
          Курс Moodle

          <select
            value={available ? selected : ''}
            disabled={busy || !checked}
            onChange={event =>
              setSelected(event.target.value)
            }
          >
            <option value="">Выберите курс</option>

            {courses.map(course => (
              <option
                key={course.id}
                value={String(course.id)}
              >
                {course.fullname} · ID {course.id}
              </option>
            ))}
          </select>
        </label>

        <button
          type="button"
          className="primary-button"
          disabled={
            busy ||
            !checked ||
            !moodleUrl ||
            !available
          }
          onClick={() =>
            onSave(group, Number(selected))
          }
        >
          {group.link
            ? 'Подтвердить выбранный курс'
            : 'Связать'}
        </button>

        {group.link && (
          <button
            type="button"
            className="mb-button"
            disabled={busy}
            onClick={() => onRemove(group)}
          >
            Убрать связь
          </button>
        )}
      </div>
    </article>
  )
}

export default function MoodleBindings(props: Props) {
  const [offset, setOffset] = useState(0)
  const [reload, setReload] = useState(0)
  const key = `${offset}:${reload}`

  const [state, setState] = useState<{
    key: string
    data: Page | null
    error: string
  } | null>(null)

  const [busy, setBusy] = useState(false)
  const locked = useRef(false)
  const [actionError, setActionError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    const controller = new AbortController()

    request<Page>(
      `${base}?limit=20&offset=${offset}`,
      { signal: controller.signal },
    )
      .then(data => {
        if (!controller.signal.aborted) {
          setState({
            key,
            data,
            error: '',
          })
        }
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) {
          setState({
            key,
            data: null,
            error: cause instanceof ApiError
              ? cause.message
              : 'Не удалось загрузить группы.',
          })
        }
      })

    return () => controller.abort()
  }, [key, offset])

  async function change(
    group: Group,
    courseId?: number,
  ) {
    if (locked.current) return

    const removing = courseId === undefined

    const course = props.courses.find(
      item => item.id === courseId,
    )

    if (removing && !group.link) return

    if (
      !removing &&
      (
        !props.checked ||
        !props.moodleUrl ||
        !course
      )
    ) {
      return
    }

    const question = removing
      ? `Убрать связь группы «${group.name}» с Moodle? Учебные данные сохранятся.`
      : `Связать группу «${group.name}» с курсом «${course?.fullname}» (ID ${courseId})? Оценки сейчас не передаются.`

    if (!window.confirm(question)) return

    locked.current = true
    setBusy(true)
    setActionError('')
    setNotice('')

    try {
      await request(
        `${base}/${group.id}${removing ? '/remove' : ''}`,
        {
          method: removing ? 'POST' : 'PUT',

          body: JSON.stringify(
            removing
              ? {
                  expected_revision:
                    group.link?.revision,
                }
              : {
                  course_id: courseId,
                  moodle_url: props.moodleUrl,
                  expected_revision:
                    group.link?.revision ?? null,
                },
          ),
        },
      )

      setNotice(
        removing
          ? 'Связь удалена.'
          : 'Курс проверен и связь сохранена.',
      )

      setReload(n => n + 1)

    } catch (cause) {
      setActionError(
        cause instanceof ApiError
          ? cause.message
          : 'Не удалось сохранить изменение.',
      )

    } finally {
      locked.current = false
      setBusy(false)
    }
  }

  const current = state?.key === key ? state : null
  const page = current?.data

  return (
    <section className="panel mb-panel">
      <h2>Связи групп с курсами Moodle</h2>

      <p className="muted">
        Здесь администратор назначает курс любой группе
        платформы. Участники и их результаты
        в этом списке не раскрываются.
        Одна группа связана максимум с одним курсом.
      </p>

      <p className="muted">
        {!props.checked
          ? 'Сначала нажмите «Проверить подключение» выше, чтобы получить курсы.'
          : props.courses.length === 0
            ? 'Доступных курсов нет. Проверьте зачисление сервисного пользователя.'
            : 'Сохранение повторно проверит доступ к курсу через Moodle.'}
      </p>

      <button
        type="button"
        className="mb-button"
        disabled={busy || !current}
        onClick={() => setReload(n => n + 1)}
      >
        Обновить группы
      </button>

      {notice && (
        <p className="notice" role="status">
          {notice}
        </p>
      )}

      {(actionError || current?.error) && (
        <p className="error" role="alert">
          {actionError || current?.error}
        </p>
      )}

      {!current && (
        <p role="status">Загрузка групп...</p>
      )}

      {busy && (
        <p role="status">Проверка и сохранение...</p>
      )}

      {page && (
        <>
          {page.items.length === 0 && (
            <p>На этой странице групп нет.</p>
          )}

          {page.items.map(group => (
            <GroupBinding
              key={`${group.id}:${group.link?.revision ?? 'new'}:${props.moodleUrl}`}
              {...props}
              group={group}
              busy={busy}
              onSave={(item, id) =>
                void change(item, id)
              }
              onRemove={item =>
                void change(item)
              }
            />
          ))}

          <div className="mb-actions">
            <span className="muted">
              Всего групп: {page.total}
            </span>

            <button
              type="button"
              className="mb-button"
              disabled={busy || offset === 0}
              onClick={() =>
                setOffset(
                  Math.max(0, offset - page.limit),
                )
              }
            >
              Назад
            </button>

            <button
              type="button"
              className="mb-button"
              disabled={
                busy ||
                offset + page.limit >= page.total
              }
              onClick={() =>
                setOffset(offset + page.limit)
              }
            >
              Далее
            </button>
          </div>
        </>
      )}

      <p className="muted">
        Связь хранится в DefendCode.
        Она не зачисляет студентов в Moodle,
        не сопоставляет аккаунты и не отправляет оценки.
      </p>
    </section>
  )
}
