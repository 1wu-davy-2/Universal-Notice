import { useState } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import { api, clearToken, getToken } from '../api';

function navClass({ isActive }: { isActive: boolean }): string {
  return isActive ? 'nav-link active' : 'nav-link';
}

export default function Layout() {
  const navigate = useNavigate();
  const [loggingOut, setLoggingOut] = useState(false);

  const handleLogout = async () => {
    if (loggingOut) return;
    setLoggingOut(true);
    try {
      if (getToken() !== null) {
        await api.logout();
      }
    } catch {
      // 退出请求失败也继续清理本地会话
    } finally {
      clearToken();
      setLoggingOut(false);
      navigate('/login', { replace: true });
    }
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <NavLink to="/" className="brand" aria-label="万能通知 控制台首页">
            <span className="brand-mark" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9" />
                <path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
              </svg>
            </span>
            <span className="brand-name">万能通知</span>
          </NavLink>
          <nav className="nav" aria-label="主导航">
            <NavLink to="/" end className={navClass}>
              收件箱
            </NavLink>
            <NavLink to="/sources" className={navClass}>
              来源
            </NavLink>
            <NavLink to="/api-keys" className={navClass}>
              API Key
            </NavLink>
            <NavLink to="/settings" className={navClass}>
              设置
            </NavLink>
          </nav>
          <div className="topbar-right">
            <button type="button" className="btn btn-ghost" onClick={() => void handleLogout()} disabled={loggingOut}>
              {loggingOut ? '退出中…' : '退出'}
            </button>
          </div>
        </div>
      </header>
      <main className="page">
        <Outlet />
      </main>
    </div>
  );
}
