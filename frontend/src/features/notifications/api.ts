import {api} from '../../shared/api/client';

export type Notification = {
  id: string;
  notification_type: string;
  title: string;
  message: string;
  related_object_type: string | null;
  related_object_id: string | null;
  created_at: string;
  read_at: string | null;
  is_read: boolean;
};

export type UnreadCount = {
  unread_count: number;
};

export function getNotifications(): Promise<Notification[]> {
  return api('/api/notifications/');
}

export function getUnreadCount(): Promise<UnreadCount> {
  return api('/api/notifications/unread-count/');
}

export function markNotificationRead(id: string): Promise<Notification> {
  return api(`/api/notifications/${id}/read/`, 'POST');
}