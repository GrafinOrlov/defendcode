
import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { ShieldCheck, Moon, Sun } from 'lucide-react'

import { authApi } from '../api/client'
import type { User } from '../api/client'

interface AuthPageProps {
  mode: 'login' | 'register'
  theme: 'light' | 'dark'
  onToggleTheme: () => void
  onLogin: (user: User) => void
}

export default function AuthPage({
  mode,
  theme,
  onToggleTheme,
  onLogin,
}: AuthPageProps) {
  const isRegister = mode === 'register'
  const navigate = useNavigate()
  const location = useLocation()

  const notice = (
    location.state as { notice?: string } | null
  )?.notice

  const [email, setEmail] = useState('')
  const [fullName, setFullName] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setLoading(true)

    try {
      if (isRegister) {
        await authApi.register({
          email,
          full_name: fullName,
          password,
        })

        navigate('/login', {
          replace: true,
          state: {
            notice: 'Аккаунт создан. Теперь выполните вход.',
          },
        })
      } else {
        const user = await authApi.login({
          email,
          password,
        })

        onLogin(user)
        navigate('/', { replace: true })
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Ошибка подключения к серверу',
      )
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="auth-page">
      <header className="auth-header">
        <Link to="/" className="brand">
          <ShieldCheck size={32} />
          <span>Defend<span className="accent">Code</span></span>
        </Link>

        <button
          type="button"
          className="icon-button"
          onClick={onToggleTheme}
          aria-label="Переключить тему оформления"
        >
          {theme === 'dark' ? <Sun size={20} /> : <Moon size={20} />}
        </button>
      </header>

      <main className="auth-content">
        <section className="auth-card panel">
          <div className="brand-icon">
            <ShieldCheck size={28} />
          </div>

          <h1>
            {isRegister ? 'Создание аккаунта' : 'Вход в аккаунт'}
          </h1>

          <p className="muted">
            {isRegister
              ? 'Начните изучать безопасную веб-разработку.'
              : 'Продолжите обучение в DefendCode.'}
          </p>

          {notice && <div className="notice">{notice}</div>}
          {error && <div className="error" role="alert">{error}</div>}

          <form className="auth-form" onSubmit={handleSubmit}>
            {isRegister && (
              <label>
                Имя
                <input
                  required
                  minLength={2}
                  maxLength={150}
                  autoComplete="name"
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                />
              </label>
            )}

            <label>
              Электронная почта
              <input
                type="email"
                required
                autoComplete="email"
                placeholder="name@example.com"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
              />
            </label>

            <label>
              Пароль
              <input
                type="password"
                required
                minLength={isRegister ? 12 : 1}
                maxLength={128}
                autoComplete={
                  isRegister ? 'new-password' : 'current-password'
                }
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
              {isRegister && (
                <span className="field-hint">
                  Не менее 12 символов
                </span>
              )}
            </label>

            <button className="primary-button" disabled={loading}>
              {loading
                ? 'Подождите...'
                : isRegister
                  ? 'Зарегистрироваться'
                  : 'Войти'}
            </button>
          </form>

          <p className="auth-footer">
            {isRegister ? 'Уже есть аккаунт? ' : 'Нет аккаунта? '}
            <Link to={isRegister ? '/login' : '/register'}>
              {isRegister ? 'Войти' : 'Зарегистрироваться'}
            </Link>
          </p>
        </section>
      </main>
    </div>
  )
}
