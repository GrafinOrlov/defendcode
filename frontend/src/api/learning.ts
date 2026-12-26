import { request } from './client'

export interface TopicCard {
  id: number
  slug: string
  title: string
  summary: string
  cwe_id: number
  passing_score: number
  theory_completed: boolean
  attempts_count: number
  best_score: number | null
  quiz_passed: boolean
}

export interface TopicDetail extends TopicCard {
  theory: string
}

export interface Question {
  id: number
  prompt: string
  options: string[]
}

export interface Quiz {
  topic_id: number
  passing_score: number
  questions: Question[]
}

export interface Answer {
  question_id: number
  selected_option: number
}

export interface AnswerFeedback {
  question_id: number
  prompt: string
  options: string[]
  selected_option: number
  correct_option: number
  is_correct: boolean
  explanation: string
}

export interface Attempt {
  id: number
  topic_id: number
  score: number
  correct_answers: number
  total_questions: number
  passed: boolean
  created_at: string
  feedback: AnswerFeedback[]
}

export interface TheoryCompletion {
  topic_id: number
  completed_at: string
}

const base = '/learning/topics'

const topicPath = (slug: string) =>
  `${base}/${encodeURIComponent(slug)}`

export const learningApi = {
  topics(signal?: AbortSignal) {
    return request<TopicCard[]>(base, { signal })
  },

  topic(slug: string, signal?: AbortSignal) {
    return request<TopicDetail>(topicPath(slug), { signal })
  },

  quiz(slug: string, signal?: AbortSignal) {
    return request<Quiz>(
      `${topicPath(slug)}/quiz`,
      { signal },
    )
  },

  attempts(slug: string, signal?: AbortSignal) {
    return request<Attempt[]>(
      `${topicPath(slug)}/attempts?limit=20`,
      { signal },
    )
  },

  submit(slug: string, answers: Answer[]) {
    return request<Attempt>(
      `${topicPath(slug)}/attempts`,
      {
        method: 'POST',
        body: JSON.stringify({ answers }),
      },
    )
  },

  completeTheory(slug: string) {
    return request<TheoryCompletion>(
      `${topicPath(slug)}/theory/complete`,
      { method: 'POST' },
    )
  },
}