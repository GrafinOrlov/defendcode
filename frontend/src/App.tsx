import MoodleStudentsPage from './pages/MoodleStudentsPage'
import MoodlePage from './pages/MoodlePage'
import GroupAnalyticsPage from './pages/GroupAnalyticsPage'
import AssignmentsPage from './pages/AssignmentsPage'
import GroupResultsPage from './pages/GroupResultsPage'
import { useEffect, useState } from 'react'
import {
  Routes,
  Route,
  Navigate,
  Link,
} from 'react-router'
import {
  ShieldCheck,
  UserRound,
  ArrowRight,
} from 'lucide-react'

import { ApiError, authApi } from './api/client'
import type { User } from './api/client'

import AuthPage from './pages/AuthPage'
import AppLayout from './components/AppLayout'
import AdminPage from './pages/AdminPage'
import GroupsPage from './pages/GroupsPage'

import LearningPage, {
  TopicPage,
} from './pages/LearningPage'

import PracticePage, {
  PracticeTaskPage,
} from './pages/PracticePage'

import AnalyticsPage from './pages/AnalyticsPage'
import GraphPage from './pages/GraphPage'
import RecommendationsPage from './pages/RecommendationsPage'
import ProgressPage from './pages/ProgressPage'

type Theme = 'light' | 'dark'

function Dashboard({ user }: { user: User }) {
  return (
    <>
      <div className="page-heading">
        <span className="eyebrow">
          Личный кабинет
        </span>

        <h1>
          Здравствуйте, {user.full_name}!
        </h1>

        <p className="muted">
          Изучайте методы защиты веб-приложений
          в собственном темпе.
        </p>
      </div>

      <section className="welcome-panel panel">
        <div>
          <div className="brand-icon">
            <ShieldCheck size={28} />
          </div>

          <h2>Начните обучение</h2>

          <p className="muted">
            Выберите учебную тему, изучите теорию
            и проверьте знания.
            Результаты сохраняются в вашем аккаунте.
          </p>

          <Link
            to="/learning"
            className="text-link"
          >
            Перейти к обучению
            <ArrowRight size={18} />
          </Link>
        </div>
      </section>
    </>
  )
}

function Profile({ user }: { user: User }) {
  const roleNames = {
    student: 'Обучающийся',
    teacher: 'Преподаватель',
    admin: 'Администратор',
  }

  return (
    <>
      <div className="page-heading">
        <h1>Профиль</h1>

        <p className="muted">
          Данные вашей учётной записи
        </p>
      </div>

      <section className="panel profile-panel">
        <div className="brand-icon">
          <UserRound size={26} />
        </div>

        <h2>{user.full_name}</h2>

        <dl className="profile-list">
          <div>
            <dt>Электронная почта</dt>
            <dd>{user.email}</dd>
          </div>

          <div>
            <dt>Роль</dt>
            <dd>{roleNames[user.role]}</dd>
          </div>

          <div>
            <dt>Состояние аккаунта</dt>

            <dd>
              {user.is_active
                ? 'Активен'
                : 'Заблокирован'}
            </dd>
          </div>
        </dl>
      </section>
    </>
  )
}

export default function App() {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  const [sessionError, setSessionError] = useState('')

  const [theme, setTheme] = useState<Theme>(() => {
    const saved = localStorage.getItem('defendcode-theme')

    if (saved === 'light' || saved === 'dark') {
      return saved
    }

    return window.matchMedia(
      '(prefers-color-scheme: dark)',
    ).matches
      ? 'dark'
      : 'light'
  })

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('defendcode-theme', theme)
  }, [theme])

  useEffect(() => {
    let active = true

    authApi.me()
      .then((currentUser) => {
        if (active) {
          setUser(currentUser)
        }
      })
      .catch((error: unknown) => {
        if (!active) {
          return
        }

        if (
          error instanceof ApiError &&
          error.status === 401
        ) {
          setUser(null)
          return
        }

        setSessionError(
          'Не удалось подключиться к серверу.',
        )
      })
      .finally(() => {
        if (active) {
          setLoading(false)
        }
      })

    return () => {
      active = false
    }
  }, [])

  function toggleTheme() {
    setTheme((current) =>
      current === 'dark' ? 'light' : 'dark',
    )
  }

  if (loading) {
    return (
      <div className="loading-screen">
        <ShieldCheck size={36} />

        <p>Загрузка DefendCode...</p>
      </div>
    )
  }

  if (sessionError) {
    return (
      <div className="loading-screen">
        <ShieldCheck size={36} />

        <p>{sessionError}</p>

        <button
          type="button"
          className="primary-button"
          onClick={() => window.location.reload()}
        >
          Повторить
        </button>
      </div>
    )
  }

  return (
    <Routes>
      {/* Вход и регистрация отображаются без бокового меню. */}
      <Route
        path="/login"
        element={
          user ? (
            <Navigate to="/" replace />
          ) : (
            <AuthPage
              key="login"
              mode="login"
              theme={theme}
              onToggleTheme={toggleTheme}
              onLogin={setUser}
            />
          )
        }
      />

      <Route
        path="/register"
        element={
          user ? (
            <Navigate to="/" replace />
          ) : (
            <AuthPage
              key="register"
              mode="register"
              theme={theme}
              onToggleTheme={toggleTheme}
              onLogin={setUser}
            />
          )
        }
      />

      {/* Все внутренние страницы используют общий AppLayout. */}
      <Route
        element={
          user ? (
            <AppLayout
              user={user}
              theme={theme}
              onToggleTheme={toggleTheme}
              onLogout={() => setUser(null)}
            />
          ) : (
            <Navigate to="/login" replace />
          )
        }
      >
        <Route
          path="/"
          element={
            user ? <Dashboard user={user} /> : null
          }
        />

        <Route
          path="/learning"
          element={<LearningPage />}
        />

        <Route
          path="/learning/:slug"
          element={<TopicPage />}
        />

        <Route
          path="/practice"
          element={<PracticePage />}
        />

        <Route
          path="/practice/:slug"
          element={<PracticeTaskPage />}
        />

        <Route
          path="/graph"
          element={<GraphPage />}
        />

        <Route
          path="/analytics"
          element={<AnalyticsPage />}
        />

        <Route
          path="/recommendations"
          element={<RecommendationsPage />}
        />

        <Route
          path="/progress"
          element={<ProgressPage />}
        />

        <Route
          path="/admin"
          element={
            user?.role === 'admin'
              ? <AdminPage user={user} />
              : <Navigate to="/" replace />
          }
        />
        <Route
          path="/groups"
          element={
            user ? <GroupsPage user={user} /> : null
          }
        />

        <Route path="/groups/:groupId/results" element={<GroupResultsPage />} />

        <Route path="/groups/:groupId/assignments" element={<AssignmentsPage />} />

        <Route path="/groups/:groupId/analytics" element={<GroupAnalyticsPage />} />

        <Route path="/moodle" element={user?.role === "admin" ? <MoodlePage /> : <Navigate to="/" replace />} />

        <Route path="/moodle/groups/:groupId/students" element={user?.role === "admin" ? <MoodleStudentsPage /> : <Navigate to="/" replace />} />

        <Route
          path="/profile"
          element={
            user ? <Profile user={user} /> : null
          }
        />
      </Route>

      {/* Неизвестный адрес перенаправляется на доступную страницу. */}
      <Route
        path="*"
        element={
          <Navigate
            to={user ? '/' : '/login'}
            replace
          />
        }
      />
    </Routes>
  )
}