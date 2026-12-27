import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, clearToken, errorMessage } from '../api';
import CopyButton from '../components/CopyButton';
import type { Me, PairingCode, QuietHours } from '../types';

const PASSWORD_MIN_LENGTH = 8;

const HHMM_RE = /^([01]\d|2[0-3]):[0-5]\d$/;

const TIMEZONE_PRESETS = [
  'Asia/Shanghai',
  'Asia/Hong_Kong',
  'Asia/Tokyo',
  'Asia/Singapore',
  'Europe/London',
  'Europe/Berlin',
  'America/New_York',
  'America/Los_Angeles',
  'UTC',
];

function buildCurl(origin: string): string {
  return `curl -X POST '${origin}/api/v1/notify' -H 'Authorization: Bearer uns_你的Token' -H 'Content-Type: application/json' -d '{"title":"测试","body":"**你好**，世界","format":"markdown","priority":"high","code":"123456"}'`;
}

function formatCountdown(totalSeconds: number): string {
  const safe = Math.max(0, totalSeconds);
  const minutes = Math.floor(safe / 60);
  const seconds = safe % 60;
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
}

export default function SettingsPage() {
  const navigate = useNavigate();

  // 账号信息
  const [me, setMe] = useState<Me | null>(null);
  const [meLoading, setMeLoading] = useState(true);
  const [meError, setMeError] = useState<string | null>(null);

  // 配对码
  const [pairing, setPairing] = useState<PairingCode | null>(null);
  const [pairingBusy, setPairingBusy] = useState(false);
  const [pairingError, setPairingError] = useState<string | null>(null);
  const [now, setNow] = useState<number>(() => Date.now());

  // 修改密码
  const [oldPassword, setOldPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [pwBusy, setPwBusy] = useState(false);
  const [pwError, setPwError] = useState<string | null>(null);
  const [pwSuccess, setPwSuccess] = useState<string | null>(null);

  // 免打扰时段
  const [qhLoading, setQhLoading] = useState(true);
  const [qhError, setQhError] = useState<string | null>(null);
  const [qhBusy, setQhBusy] = useState(false);
  const [qhErrorMsg, setQhErrorMsg] = useState<string | null>(null);
  const [qhSuccess, setQhSuccess] = useState<string | null>(null);
  const [qhEnabled, setQhEnabled] = useState(false);
  const [qhStart, setQhStart] = useState('23:00');
  const [qhEnd, setQhEnd] = useState('09:30');
  const [qhTimezone, setQhTimezone] = useState('Asia/Shanghai');

  const applyQhForm = useCallback((value: QuietHours) => {
    setQhEnabled(value.enabled);
    setQhStart(value.start);
    setQhEnd(value.end);
    setQhTimezone(value.timezone);
  }, []);

  const loadSettings = useCallback(async () => {
    setQhLoading(true);
    setQhError(null);
    setQhErrorMsg(null);
    try {
      const res = await api.getSettings();
      applyQhForm(res.quiet_hours);
    } catch (err) {
      setQhError(errorMessage(err));
    } finally {
      setQhLoading(false);
    }
  }, [applyQhForm]);

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  const handleSaveQuietHours = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (qhBusy) return;
    setQhErrorMsg(null);
    setQhSuccess(null);
    if (!HHMM_RE.test(qhStart)) {
      setQhErrorMsg('开始时间格式应为 HH:MM（如 23:00）');
      return;
    }
    if (!HHMM_RE.test(qhEnd)) {
      setQhErrorMsg('结束时间格式应为 HH:MM（如 09:30）');
      return;
    }
    const timezone = qhTimezone.trim();
    if (timezone === '') {
      setQhErrorMsg('请填写时区（IANA 时区名，如 Asia/Shanghai）');
      return;
    }
    setQhBusy(true);
    try {
      const res = await api.patchSettings({
        quiet_hours: { enabled: qhEnabled, start: qhStart, end: qhEnd, timezone },
      });
      applyQhForm(res.quiet_hours);
      setQhSuccess('已保存');
    } catch (err) {
      setQhErrorMsg(errorMessage(err));
    } finally {
      setQhBusy(false);
    }
  };

  // 退出
  const [loggingOut, setLoggingOut] = useState(false);

  const loadMe = useCallback(async () => {
    setMeLoading(true);
    setMeError(null);
    try {
      setMe(await api.me());
    } catch (err) {
      setMeError(errorMessage(err));
    } finally {
      setMeLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadMe();
  }, [loadMe]);

  // 配对码倒计时：到 0 自动停止
  useEffect(() => {
    if (pairing === null) return;
    const expiresMs = new Date(pairing.expires_at).getTime();
    if (!Number.isFinite(expiresMs)) return;
    setNow(Date.now());
    const timer = window.setInterval(() => {
      const current = Date.now();
      setNow(current);
      if (current >= expiresMs) window.clearInterval(timer);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [pairing]);

  const handleGeneratePairing = async () => {
    if (pairingBusy) return;
    setPairingBusy(true);
    setPairingError(null);
    try {
      const res = await api.createPairingCode();
      setNow(Date.now());
      setPairing(res);
    } catch (err) {
      setPairingError(errorMessage(err));
    } finally {
      setPairingBusy(false);
    }
  };

  const handlePasswordChange = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (pwBusy) return;
    setPwError(null);
    setPwSuccess(null);
    if (oldPassword === '') {
      setPwError('请输入旧密码');
      return;
    }
    if (newPassword.length < PASSWORD_MIN_LENGTH) {
      setPwError(`新密码至少 ${PASSWORD_MIN_LENGTH} 位`);
      return;
    }
    if (newPassword !== confirmPassword) {
      setPwError('两次输入的新密码不一致');
      return;
    }
    setPwBusy(true);
    try {
      await api.changePassword(oldPassword, newPassword);
      setOldPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setPwSuccess('已修改，其它设备需重新登录');
    } catch (err) {
      setPwError(errorMessage(err));
    } finally {
      setPwBusy(false);
    }
  };

  const handleLogout = async () => {
    if (loggingOut) return;
    setLoggingOut(true);
    try {
      await api.logout();
    } catch {
      // 退出失败也继续清理本地会话
    } finally {
      clearToken();
      setLoggingOut(false);
      navigate('/login', { replace: true });
    }
  };

  const expiresMs = pairing !== null ? new Date(pairing.expires_at).getTime() : Number.NaN;
  const remainingMs = Number.isFinite(expiresMs) ? Math.max(0, expiresMs - now) : 0;
  const pairingExpired = pairing !== null && remainingMs <= 0;
  const remainingSeconds = Math.ceil(remainingMs / 1000);
  const countdown = formatCountdown(remainingSeconds);
  const pairingDisplay = pairing !== null ? `${pairing.code.slice(0, 3)} ${pairing.code.slice(3)}` : '';

  const origin = window.location.origin;
  const curlExample = buildCurl(origin);

  return (
    <div className="settings-page">
      <div className="page-head">
        <div>
          <h1 className="page-title">设置</h1>
          <p className="page-sub">账号信息、设备配对、接入示例与安全设置。</p>
        </div>
      </div>

      <div className="settings-grid">
        <section className="card settings-card" aria-labelledby="settings-account-title">
          <h2 id="settings-account-title">账号信息</h2>
          <p className="settings-desc">当前登录账号与所连接的服务端信息。</p>
          {meLoading ? (
            <p className="field-hint">加载中…</p>
          ) : meError !== null ? (
            <div className="banner banner-error" role="alert">
              <span>账号信息加载失败：{meError}</span>
              <button type="button" className="btn btn-sm banner-action" onClick={() => void loadMe()}>
                重试
              </button>
            </div>
          ) : me !== null ? (
            <dl className="kv">
              <dt>用户名</dt>
              <dd>{me.username}</dd>
              <dt>用户 ID</dt>
              <dd>{me.id}</dd>
              <dt>服务端版本</dt>
              <dd>{me.server_version}</dd>
              <dt>WebSocket 路径</dt>
              <dd>
                <code className="mono">{me.ws_path}</code>
              </dd>
            </dl>
          ) : null}
        </section>

        <section className="card settings-card" aria-labelledby="settings-pairing-title">
          <h2 id="settings-pairing-title">配对码</h2>
          <p className="settings-desc">
            在手机 App 登录页选择「配对码」输入，5 分钟内有效、仅可使用一次。生成新配对码后旧码立即作废。
          </p>
          {pairing === null ? (
            <button type="button" className="btn btn-primary" onClick={() => void handleGeneratePairing()} disabled={pairingBusy}>
              {pairingBusy ? '生成中…' : '生成配对码'}
            </button>
          ) : (
            <div className="pairing-box">
              <div
                className={`pairing-code${pairingExpired ? ' expired' : ''}`}
                aria-label={pairingExpired ? '配对码已过期' : `配对码 ${pairing.code}`}
              >
                {pairingDisplay}
              </div>
              <div className="pairing-meta">
                <div className={`pairing-timer${pairingExpired ? ' expired' : ''}`}>
                  {pairingExpired ? '已过期，请重新生成' : `剩余 ${countdown}`}
                </div>
                <div className="pairing-actions">
                  <CopyButton
                    text={pairing.code}
                    label="复制配对码"
                    copiedLabel="已复制"
                    className="btn btn-sm"
                    disabled={pairingExpired}
                  />
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => void handleGeneratePairing()}
                    disabled={pairingBusy}
                  >
                    {pairingBusy ? '生成中…' : '重新生成'}
                  </button>
                </div>
              </div>
            </div>
          )}
          {pairingError !== null && (
            <div className="banner banner-error" role="alert">
              {pairingError}
            </div>
          )}
        </section>

        <section className="card settings-card" aria-labelledby="settings-quiet-title">
          <h2 id="settings-quiet-title">免打扰时段</h2>
          <p className="settings-desc">
            安静时段内普通推送会延后到结束时刻统一提醒；紧急（urgent）通知例外、立即送达；到点前消息在收件箱展示为定时提醒。
          </p>
          {qhLoading ? (
            <p className="field-hint">加载中…</p>
          ) : qhError !== null ? (
            <div className="banner banner-error" role="alert">
              <span>免打扰设置加载失败：{qhError}</span>
              <button type="button" className="btn btn-sm banner-action" onClick={() => void loadSettings()}>
                重试
              </button>
            </div>
          ) : (
            <form className="form-stack form-narrow" onSubmit={(event) => void handleSaveQuietHours(event)} noValidate>
              <label className="field">
                <span className="field-label">启用免打扰</span>
                <label className="checkbox-inline">
                  <input
                    type="checkbox"
                    checked={qhEnabled}
                    onChange={(event) => setQhEnabled(event.target.checked)}
                  />
                  <span>{qhEnabled ? '已启用' : '已关闭'}</span>
                </label>
              </label>
              <div className="form-grid">
                <label className="field">
                  <span className="field-label">开始时间</span>
                  <input
                    className="input"
                    type="time"
                    value={qhStart}
                    onChange={(event) => setQhStart(event.target.value)}
                  />
                </label>
                <label className="field">
                  <span className="field-label">结束时间</span>
                  <input
                    className="input"
                    type="time"
                    value={qhEnd}
                    onChange={(event) => setQhEnd(event.target.value)}
                  />
                </label>
              </div>
              <label className="field">
                <span className="field-label">时区（IANA 时区名）</span>
                <input
                  className="input"
                  list="tz-list"
                  value={qhTimezone}
                  onChange={(event) => setQhTimezone(event.target.value)}
                  placeholder="Asia/Shanghai"
                  maxLength={64}
                />
                <datalist id="tz-list">
                  {TIMEZONE_PRESETS.map((tz) => (
                    <option key={tz} value={tz} />
                  ))}
                </datalist>
              </label>
              {qhErrorMsg !== null && (
                <div className="banner banner-error" role="alert">
                  {qhErrorMsg}
                </div>
              )}
              {qhSuccess !== null && (
                <div className="banner banner-success" role="status">
                  {qhSuccess}
                </div>
              )}
              <div>
                <button type="submit" className="btn btn-primary" disabled={qhBusy}>
                  {qhBusy ? '保存中…' : '保存'}
                </button>
              </div>
            </form>
          )}
        </section>

        <section className="card settings-card" aria-labelledby="settings-curl-title">
          <h2 id="settings-curl-title">接入示例</h2>
          <p className="settings-desc">
            把 <code className="mono">uns_你的Token</code> 换成来源 Token（在「来源」页创建或轮换时获得），即可推送一条
            markdown 消息：
          </p>
          <div className="code-wrap">
            <div className="code-head">
              <span className="code-label">bash</span>
              <CopyButton text={curlExample} label="复制命令" copiedLabel="已复制" className="btn btn-sm" />
            </div>
            <pre className="code-block">
              <code>{curlExample}</code>
            </pre>
          </div>
          <p className="field-hint">
            也支持 ntfy 兼容接口：<code className="mono">{origin}/api/v1/ntfy/mail</code>（路径末段为来源 slug，这里以
            mail 为例）。
          </p>
        </section>

        <section className="card settings-card" aria-labelledby="settings-password-title">
          <h2 id="settings-password-title">修改密码</h2>
          <p className="settings-desc">修改后其它设备上的登录会失效、需要重新登录；当前会话保持有效。</p>
          <form className="form-stack form-narrow" onSubmit={(event) => void handlePasswordChange(event)} noValidate>
            <label className="field">
              <span className="field-label">旧密码</span>
              <input
                className="input"
                type="password"
                value={oldPassword}
                onChange={(event) => setOldPassword(event.target.value)}
                autoComplete="current-password"
                maxLength={256}
              />
            </label>
            <label className="field">
              <span className="field-label">新密码（至少 8 位）</span>
              <input
                className="input"
                type="password"
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
                autoComplete="new-password"
                maxLength={256}
              />
            </label>
            <label className="field">
              <span className="field-label">确认新密码</span>
              <input
                className="input"
                type="password"
                value={confirmPassword}
                onChange={(event) => setConfirmPassword(event.target.value)}
                autoComplete="new-password"
                maxLength={256}
              />
            </label>
            {pwError !== null && (
              <div className="banner banner-error" role="alert">
                {pwError}
              </div>
            )}
            {pwSuccess !== null && (
              <div className="banner banner-success" role="status">
                {pwSuccess}
              </div>
            )}
            <div>
              <button type="submit" className="btn btn-primary" disabled={pwBusy}>
                {pwBusy ? '提交中…' : '修改密码'}
              </button>
            </div>
          </form>
        </section>

        <section className="card settings-card" aria-labelledby="settings-logout-title">
          <h2 id="settings-logout-title">退出登录</h2>
          <p className="settings-desc">吊销当前会话 Token 并返回登录页；之后再访问控制台需要重新登录。</p>
          <button type="button" className="btn btn-danger" onClick={() => void handleLogout()} disabled={loggingOut}>
            {loggingOut ? '退出中…' : '退出登录'}
          </button>
        </section>
      </div>
    </div>
  );
}
