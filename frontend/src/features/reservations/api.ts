import {api, ApiError} from '../../shared/api/client';
import type {CreateReservationInput, Reservation} from './types';

export const formatReservationDate = (date: string) => new Date(date).toLocaleString('ru-RU');
export const getReservations = () => api<Reservation[]>('/api/reservations/');
export const cancelReservation = (id: string) => api<void>('/api/reservations/' + id + '/cancel/', 'POST');

export async function createReservation(input: CreateReservationInput) {
  const row = await api<Reservation>('/api/reservations/', 'POST', input);
  if (row.id !== input.request_id || row.product_id !== input.product_id || row.pickup_point_id !== input.pickup_point_id)
    throw new Error('Неверный ответ');
  return row;
}

export function reservationError(error: unknown) {
  return error instanceof ApiError ? error.message : 'Нет ответа. Проверьте свои бронирования перед повтором.';
}
