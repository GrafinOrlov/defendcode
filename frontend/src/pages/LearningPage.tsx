import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  CheckCircle,
} from 'lucide-react'

import { ApiError } from '../api/client'
import { learningApi } from '../api/learning'
import type { Attempt } from '../api/learning'
import './learning.css'

function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return 'Сессия истекла. Обновите страницу и войдите снова.'
    }
    return error.message
  }

  return 'Не удалось связаться с сервером.'
}

function useResource<T>(
  load: (signal: AbortSignal) => Promise<T>,
) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    load(controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) {
          setData(value)
        }
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) {
          setError(errorMessage(cause))
        }
      })

    return () => controller.abort()
  }, [load, version])

  function retry() {
    setError('')
    setData(null)
    setVersion((value) => value + 1)
  }

  return { data, setData, error, retry }
}

function LoadState({
  error,
  retry,
}: {
  error: string
  retry: () => void
}) {
  return error ? (
    <section className="panel learning-panel">
      <p className="error" role="alert">
        {error}
      </p>

      <button
        className="primary-button"
        onClick={retry}
      >
        Повторить
      </button>
    </section>
  ) : (
    <p className="muted" role="status">
      Загрузка материалов...
    </p>
  )
}

export default function LearningPage() {
  const {
    data: topics,
    error,
    retry,
  } = useResource(learningApi.topics)

  const [search, setSearch] = useState('')

  if (!topics) {
    return <LoadState error={error} retry={retry} />
  }

  const theoryCount = topics.filter(
    (topic) => topic.theory_completed,
  ).length

  const passedCount = topics.filter(
    (topic) => topic.quiz_passed,
  ).length

  const totalSteps = topics.length * 2
  const completedSteps = theoryCount + passedCount

  const percent = totalSteps
    ? Math.floor(completedSteps * 100 / totalSteps)
    : 0

  const query = search.trim().toLowerCase()

  const visibleTopics = topics.filter((topic) =>
    `${topic.title} ${topic.summary} ${topic.slug} CWE-${topic.cwe_id}`
      .toLowerCase()
      .includes(query),
  )

  return (
    <div className="learning-page">
      <div className="page-heading">
        <span className="eyebrow">
          Самостоятельное обучение
        </span>

        <h1>Учебные темы</h1>

        <p className="muted">
          Изучайте теорию и проверяйте свои знания.
        </p>
      </div>

      <section className="panel learning-panel">
        <div className="learning-row">
          <h2>Теория и тесты</h2>

          <strong className="accent">
            {percent}%
          </strong>
        </div>

        <progress
          className="learning-progress"
          max={100}
          value={percent}
          aria-label="Прогресс теории и тестов"
        />

        <div className="learning-stats">
          <span>
            Теория: {theoryCount} из {topics.length}
          </span>

          <span>
            Тесты: {passedCount} из {topics.length}
          </span>
        </div>
      </section>

      <label className="learning-search">
        <span>
          Поиск по названию, описанию или CWE
        </span>

        <input
          type="search"
          value={search}
          placeholder="Например, SQL или CWE-79"
          onChange={(event) =>
            setSearch(event.target.value)
          }
        />
      </label>

      <div className="topic-grid">
        {visibleTopics.map((topic) => (
          <Link
            className="panel topic-card"
            key={topic.id}
            to={`/learning/${topic.slug}`}
          >
            <div className="learning-row">
              <div className="brand-icon">
                <BookOpen size={24} />
              </div>

              <span className="learning-tag">
                CWE-{topic.cwe_id}
              </span>
            </div>

            <h2>{topic.title}</h2>

            <p className="muted">
              {topic.summary}
            </p>

            <div className="topic-status">
              <span>
                Теория: {
                  topic.theory_completed
                    ? 'изучена'
                    : 'не изучена'
                }
              </span>

              <span>
                Тест: {
                  topic.quiz_passed
                    ? 'пройден'
                    : 'не пройден'
                }
              </span>

              <span>
                Лучший результат: {
                  topic.best_score === null
                    ? '—'
                    : `${topic.best_score}%`
                }
              </span>
            </div>

            <span className="text-link">
              Открыть тему
              <ArrowRight size={17} />
            </span>
          </Link>
        ))}
      </div>

      {visibleTopics.length === 0 && (
        <p className="muted">
          {topics.length
            ? 'Темы не найдены.'
            : 'Учебные материалы ещё не загружены.'}
        </p>
      )}
    </div>
  )
}

function AttemptFeedback({
  attempt,
}: {
  attempt: Attempt
}) {
  return (
    <div className="attempt-feedback">
      <p className={attempt.passed ? 'notice' : 'error'}>
        <strong>
          {attempt.score}% — {
            attempt.passed
              ? 'тест пройден'
              : 'тест не пройден'
          }
        </strong>

        {' · '}
        {attempt.correct_answers} из{' '}
        {attempt.total_questions} верно
      </p>

      {attempt.feedback.map((item) => (
        <div
          className="feedback-item"
          key={item.question_id}
        >
          <strong>{item.prompt}</strong>

          <p>
            Ваш ответ: {
              item.options[item.selected_option]
            }
          </p>

          <p
            className={
              item.is_correct
                ? 'accent'
                : 'answer-incorrect'
            }
          >
            {item.is_correct
              ? 'Верно'
              : `Правильный ответ: ${
                  item.options[item.correct_option]
                }`}
          </p>

          <p className="muted">
            {item.explanation}
          </p>
        </div>
      ))}
    </div>
  )
}

export function TopicPage() {
  const { slug } = useParams<{ slug: string }>()

  if (!slug) {
    return (
      <Link to="/learning">
        Вернуться к темам
      </Link>
    )
  }

  return <TopicLesson key={slug} slug={slug} />
}

function TopicLesson({ slug }: { slug: string }) {
  const load = useCallback(
    async (signal: AbortSignal) => {
      const [topic, quiz, history] =
        await Promise.all([
          learningApi.topic(slug, signal),
          learningApi.quiz(slug, signal),
          learningApi.attempts(slug, signal),
        ])

      return { topic, quiz, history }
    },
    [slug],
  )

  const {
    data,
    setData,
    error,
    retry,
  } = useResource(load)

  const [answers, setAnswers] =
    useState<Record<number, number>>({})

  const [busy, setBusy] =
    useState<'theory' | 'quiz' | null>(null)

  const [actionError, setActionError] = useState('')

  const [result, setResult] =
    useState<Attempt | null>(null)

  if (!data) {
    return <LoadState error={error} retry={retry} />
  }

  const { topic, quiz, history } = data

  const answeredCount = quiz.questions.filter(
    (question) => answers[question.id] !== undefined,
  ).length

  async function completeTheory() {
    if (busy) return

    setBusy('theory')
    setActionError('')

    try {
      await learningApi.completeTheory(slug)

      setData((current) =>
        current && ({
          ...current,
          topic: {
            ...current.topic,
            theory_completed: true,
          },
        }),
      )
    } catch (cause) {
      setActionError(errorMessage(cause))
    } finally {
      setBusy(null)
    }
  }

  async function submit(
    event: FormEvent<HTMLFormElement>,
  ) {
    event.preventDefault()

    if (
      busy ||
      answeredCount !== quiz.questions.length
    ) {
      return
    }

    setBusy('quiz')
    setActionError('')

    try {
      const attempt = await learningApi.submit(
        slug,
        quiz.questions.map((question) => ({
          question_id: question.id,
          selected_option: answers[question.id],
        })),
      )

      setResult(attempt)

      setData((current) =>
        current && ({
          ...current,
          topic: {
            ...current.topic,

            attempts_count:
              current.topic.attempts_count + 1,

            best_score: Math.max(
              current.topic.best_score ?? 0,
              attempt.score,
            ),

            quiz_passed:
              current.topic.quiz_passed ||
              attempt.passed,
          },

          history: [
            attempt,
            ...current.history,
          ].slice(0, 20),
        }),
      )
    } catch (cause) {
      setActionError(errorMessage(cause))
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="learning-page">
      <Link
        to="/learning"
        className="text-link"
      >
        <ArrowLeft size={18} />
        Все темы
      </Link>

      <div className="page-heading">
        <span className="eyebrow">
          CWE-{topic.cwe_id}
        </span>

        <h1>{topic.title}</h1>

        <p className="muted">
          {topic.summary}
        </p>

        <div className="learning-stats">
          <span>
            Попыток: {topic.attempts_count}
          </span>

          <span>
            Лучший результат: {
              topic.best_score === null
                ? '—'
                : `${topic.best_score}%`
            }
          </span>

          <span>
            Тест: {
              topic.quiz_passed
                ? 'пройден'
                : 'не пройден'
            }
          </span>
        </div>
      </div>

      <Link
        className="text-link"
        to={`/practice/${slug}`}
        >
        Выполнить практическое задание
        <ArrowRight size={18} />
        </Link>

      <section className="panel learning-panel">
        <h2>Теория</h2>

        <div className="lesson-text">
          {topic.theory}
        </div>

        {topic.theory_completed ? (
          <p className="text-link">
            <CheckCircle size={18} />
            Теория изучена
          </p>
        ) : (
          <button
            className="primary-button"
            disabled={busy !== null}
            onClick={completeTheory}
          >
            {busy === 'theory'
              ? 'Сохранение...'
              : 'Отметить как изученную'}
          </button>
        )}
      </section>

      {actionError && (
        <p className="error" role="alert">
          {actionError}
        </p>
      )}

      <section className="panel learning-panel">
        <h2>Проверка знаний</h2>

        <p className="muted">
          Проходной балл: {quiz.passing_score}%.
        </p>

        {result ? (
          <>
            <div role="status">
              <AttemptFeedback attempt={result} />
            </div>

            <button
              className="primary-button"
              disabled={busy !== null}
              onClick={() => {
                setAnswers({})
                setResult(null)
                setActionError('')
              }}
            >
              Пройти ещё раз
            </button>
          </>
        ) : (
          <form onSubmit={submit}>
            {quiz.questions.map(
              (question, index) => (
                <fieldset
                  key={question.id}
                  className="quiz-question"
                  disabled={busy !== null}
                >
                  <legend>
                    {index + 1}. {question.prompt}
                  </legend>

                  {question.options.map(
                    (option, number) => (
                      <label
                        key={number}
                        className="quiz-option"
                      >
                        <input
                          type="radio"
                          name={`question-${question.id}`}
                          checked={
                            answers[question.id] === number
                          }
                          onChange={() =>
                            setAnswers((current) => ({
                              ...current,
                              [question.id]: number,
                            }))
                          }
                        />

                        <span>{option}</span>
                      </label>
                    ),
                  )}
                </fieldset>
              ),
            )}

            <div className="learning-row">
              <span className="muted">
                Ответов: {answeredCount} /{' '}
                {quiz.questions.length}
              </span>

              <button
                type="submit"
                className="primary-button"
                disabled={
                  busy !== null ||
                  !quiz.questions.length ||
                  answeredCount !== quiz.questions.length
                }
              >
                {busy === 'quiz'
                  ? 'Проверка...'
                  : 'Проверить ответы'}
              </button>
            </div>
          </form>
        )}
      </section>

      <section className="panel learning-panel">
        <h2>История попыток</h2>

        {history.length === 0 && (
          <p className="muted">
            Вы ещё не проходили этот тест.
          </p>
        )}

        {topic.attempts_count > 20 && (
          <p className="muted">
            Показаны последние 20 попыток.
          </p>
        )}

        {history.map((attempt) => (
          <details
            className="attempt-row"
            key={attempt.id}
          >
            <summary>
              <strong>
                {attempt.score}% · {
                  attempt.passed
                    ? 'Пройден'
                    : 'Не пройден'
                }
              </strong>

              <span className="muted">
                {new Date(
                  attempt.created_at,
                ).toLocaleString('ru-RU')}
              </span>
            </summary>

            <AttemptFeedback attempt={attempt} />
          </details>
        ))}
      </section>
    </div>
  )
}