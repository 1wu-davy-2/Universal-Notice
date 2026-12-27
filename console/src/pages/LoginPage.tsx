import { useState } from 'react';
import type { FormEvent } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { ApiError, api, errorMessage, getToken, setToken } from '../api';

export default function LoginPage() {
  const navigate = useNavigate();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (getToken() !== null) {
    return <Navigate to="/" replace />;
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitting) return;
    const name = username.trim();
    if (name === '') {
      setError('请输入用户名');
      return;
    }
    if (password === '') {
      setError('请输入密码');
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const res = await api.login(name, password);
      setToken(res.token);
      navigate('/', { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          setError('用户名或密码错误');
        } else if (err.status === 429) {
          setError('尝试过于频繁，请稍后再试');
        } else {
          setError(errorMessage(err));
        }
      } else {
        setError(errorMessage(err));
      }
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-page">
      <div className="card auth-card">
        <div className="auth-brand">
          <span className="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9" />
              <path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
            </svg>
          </span>
          <span className="brand-name">万能通知</span>
        </div>
        <h1 className="auth-title">登录控制台</h1>
        <p className="auth-sub">使用管理员账号登录，管理推送来源与消息收件箱。</p>
        <form className="form-stack" onSubmit={(event) => void handleSubmit(event)} noValidate>
          <label className="field">
            <span className="field-label">用户名</span>
            <input
              className="input"
              name="username"
              type="text"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              maxLength={64}
              autoFocus
            />
          </label>
          <label className="field">
            <span className="field-label">密码</span>
            <input
              className="input"
              name="password"
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="current-password"
              maxLength={256}
            />
          </label>
          {error !== null && (
            <div className="banner banner-error" role="alert">
              {error}
            </div>
          )}
          <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
            {submitting ? '登录中…' : '登录'}
          </button>
        </form>
      </div>
    </div>
  );
}
