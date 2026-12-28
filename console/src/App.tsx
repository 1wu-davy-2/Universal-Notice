import type { ReactElement } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { getToken } from './api';
import Layout from './components/Layout';
import ApiKeysPage from './pages/ApiKeysPage';
import InboxPage from './pages/InboxPage';
import LoginPage from './pages/LoginPage';
import SettingsPage from './pages/SettingsPage';
import SourcesPage from './pages/SourcesPage';

/** 路由守卫：localStorage 中没有 token 时跳转 /login。 */
function RequireAuth({ children }: { children: ReactElement }) {
  if (getToken() === null || getToken() === '') {
    return <Navigate to="/login" replace />;
  }
  return children;
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route
          element={
            <RequireAuth>
              <Layout />
            </RequireAuth>
          }
        >
          <Route path="/" element={<InboxPage />} />
          <Route path="/sources" element={<SourcesPage />} />
          <Route path="/api-keys" element={<ApiKeysPage />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
