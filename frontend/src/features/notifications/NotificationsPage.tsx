import {useEffect, useState} from 'react';
import {
  getNotifications,
  markNotificationRead,
  type Notification,
} from './api';
import './notifications.css';

export function NotificationsPage() {
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  async function loadNotifications() {
    try {
      setError('');
      const data = await getNotifications();
      setNotifications(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load notifications');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadNotifications();
  }, []);

  async function handleMarkRead(id: string) {
    try {
      const updated = await markNotificationRead(id);
      setNotifications(current =>
        current.map(item => item.id === id ? updated : item),
      );
      window.dispatchEvent(new Event('notifications-updated'));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update notification');
    }
  }

  if (loading) {
    return <main className="notifications-page"><p>Loading notifications...</p></main>;
  }

  return (
    <main className="notifications-page">
      <div className="notifications-heading">
        <h1>Notifications</h1>
        <span>
          Unread: {notifications.filter(item => !item.is_read).length}
        </span>
      </div>

      {error && <p className="notifications-error">{error}</p>}

      {notifications.length === 0 ? (
        <p className="notifications-empty">You have no notifications yet.</p>
      ) : (
        <div className="notifications-list">
          {notifications.map(notification => (
            <article
              className={`notification-card ${notification.is_read ? 'is-read' : 'is-unread'}`}
              key={notification.id}
            >
              <div>
                <h2>{notification.title}</h2>
                <p>{notification.message}</p>
                <time dateTime={notification.created_at}>
                  {new Date(notification.created_at).toLocaleString()}
                </time>
              </div>

              {!notification.is_read && (
                <button onClick={() => void handleMarkRead(notification.id)}>
                  Mark as read
                </button>
              )}
            </article>
          ))}
        </div>
      )}
    </main>
  );
}