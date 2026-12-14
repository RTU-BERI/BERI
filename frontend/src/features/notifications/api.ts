import {api} from '../../shared/api/client';

export type Notification = {
  id: string;
  title: string;
  message: string;
  created_at: string;
  is_read: boolean;
};

export const getNotifications = () => api<Notification[]>('/api/notifications/');
export const getUnreadCount = () => api<{unread_count: number}>('/api/notifications/unread-count/');
export const markNotificationRead = (id: string) => api<Notification>(`/api/notifications/${id}/read/`, 'POST');
