import {useEffect, useState} from 'react';
import {CustomerAccess} from '../auth/CustomerAccess';
import {useAuth} from '../auth/AuthProvider';
import {getNotifications, markNotificationRead} from './api';
import type {Notification} from './api';
import './notifications.css';

function NotificationList() {
  const [rows, setRows] = useState<Notification[]>();
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setError('');
    getNotifications().then(data => {if (active) setRows(data);})
      .catch(() => {if (active) setError('Не удалось загрузить уведомления.');});
    return () => {active = false;};
  }, [revision]);

  async function read(id: string) {
    try {
      const updated = await markNotificationRead(id);
      setRows(current => current?.map(row => row.id === id ? updated : row));
      window.dispatchEvent(new Event('notifications-updated'));
    } catch {
      setError('Не удалось отметить уведомление. Обновите список.');
    }
  }
  return <>
    <div className="notifications-heading"><h1>Уведомления</h1>
      <span>Непрочитано: {rows?.filter(row => !row.is_read).length ?? '—'}</span>
    </div>
    {error && <p role="alert" className="notifications-error">{error}{' '}
      <button onClick={() => setRevision(value => value + 1)}>Обновить список</button></p>}
    {!rows && !error && <p role="status">Загрузка уведомлений…</p>}
    {rows?.length === 0 && <p className="notifications-empty">Уведомлений пока нет.</p>}
    <div className="notifications-list">{rows?.map(row => <article key={row.id}
      className={`notification-card ${row.is_read ? 'is-read' : 'is-unread'}`}>
      <div><h2>{row.title}</h2><p>{row.message}</p>
        <time dateTime={row.created_at}>{new Date(row.created_at).toLocaleString('ru-RU')}</time>
      </div>
      {!row.is_read && <button onClick={() => void read(row.id)}>Отметить прочитанным</button>}
    </article>)}</div>
  </>;
}

export function NotificationsPage() {
  const auth = useAuth();
  return <main className="notifications-page">
    <CustomerAccess><NotificationList key={auth.user?.id}/></CustomerAccess>
  </main>;
}
