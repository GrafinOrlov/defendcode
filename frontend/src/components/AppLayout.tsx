
import { useState } from 'react'
import { NavLink, Outlet } from 'react-router'
import {
  ShieldCheck,
  LayoutDashboard,
  BookOpen,
  UserRound,
  LogOut,
  Moon,
  Sun,
  ChartNoAxesCombined,
  Network,
  Compass,
  Code,
  Trophy,
  UsersRound,
} from 'lucide-react'

import { authApi } from '../api/client'
import type { User } from '../api/client'

interface AppLayoutProps {
  user: User
  theme: 'light' | 'dark'
  onToggleTheme: () => void
  onLogout: () => void
}

const roleNames = {
  student: 'Обучающийся',
  teacher: 'Преподаватель',
  admin: 'Администратор',
}

export default function AppLayout({
  user,
  theme,
  onToggleTheme,
  onLogout,
}: AppLayoutProps) {
  const [error, setError] = useState('')
  const [leaving, setLeaving] = useState(false)

  async function handleLogout() {
    setLeaving(true)
    setError('')

    try {
      await authApi.logout()
      onLogout()
    } catch {
      setError('Не удалось завершить сессию. Повторите попытку.')
    } finally {
      setLeaving(false)
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <NavLink to="/" className="brand">
          <ShieldCheck size={30} />
          <span>Defend<span className="accent">Code</span></span>
        </NavLink>

        {user.role === 'admin' && (
        <NavLink to="/admin">
          <ShieldCheck size={19} />
          Администрирование
        </NavLink>
      )}

        <nav className="navigation">
          <NavLink to="/" end>
            <LayoutDashboard size={19} />
            Главная
          </NavLink>

          <NavLink to="/learning">
            <BookOpen size={19} />
            Обучение
          </NavLink>

          <NavLink to="/practice">
            <Code size={19} />
            Практика
          </NavLink>

          <NavLink to="/analytics">
          <ChartNoAxesCombined size={19} />
            Аналитика
          </NavLink>

          <NavLink to="/graph">
          <Network size={19} />
            Граф CWE
          </NavLink>

          <NavLink to="/recommendations">
            <Compass size={19} />
            Рекомендации
          </NavLink>

          <NavLink to="/progress">
            <Trophy size={19} />
            Прогресс
          </NavLink>
          
          <NavLink to="/groups">
            <UsersRound size={19} />
            Учебные группы
          </NavLink>

          {user.role === "admin" && (
            <NavLink to="/moodle"><ShieldCheck size={19} />Moodle</NavLink>
          )}

          <NavLink to="/profile">
            <UserRound size={19} />
            Профиль
          </NavLink>
        </nav>

        <div className="sidebar-bottom">
          <div className="user-card">
            <div className="avatar">
              {user.full_name.charAt(0).toUpperCase()}
            </div>
            <div className="user-details">
              <strong>{user.full_name}</strong>
              <small>{roleNames[user.role]}</small>
            </div>
          </div>

          <button
            className="logout-button"
            onClick={handleLogout}
            disabled={leaving}
          >
            <LogOut size={18} />
            {leaving ? 'Выход...' : 'Выйти'}
          </button>
        </div>
      </aside>

      <div className="workspace">
        <header className="workspace-header">
          <span className="muted">Учебная платформа</span>

          <button
            className="icon-button"
            onClick={onToggleTheme}
            aria-label="Переключить тему оформления"
          >
            {theme === 'dark' ? <Sun size={20} /> : <Moon size={20} />}
          </button>
        </header>

        <main className="workspace-content">
          {error && <div className="error" role="alert">{error}</div>}
          <Outlet />
        </main>
      </div>
    </div>
  )
}
