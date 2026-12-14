import {api, ApiError} from '../../shared/api/client';
import type {Debt, PaymentStatus, Rental, Settlement} from './types';
import type {ApiMetadata} from '../../shared/api/client';
import {clockFrom} from '../reservations/api';

const record = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value);
const uuid = (value: unknown): value is string => typeof value === 'string' && /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i.test(value);
const date = (value: unknown): value is string => typeof value === 'string'
  && /^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value));
const amount = (value: unknown): value is string => typeof value === 'string'
  && /^(?:0|[1-9]\d{0,9})\.\d{2}$/.test(value) && /[1-9]/.test(value);
const paymentStatus = (value: unknown): value is PaymentStatus => value === 'pending' || value === 'succeeded' || value === 'failed';

function invalid(): never {throw new ApiError('invalid_debt_response', 'Не удалось прочитать данные об оплате. Обновите состояние.');}
function parseDebt(value: unknown): Debt {
  if (!record(value) || !uuid(value.id) || !uuid(value.rental_id) || !amount(value.amount)
    || !date(value.created_at) || !(value.payment_status === null || paymentStatus(value.payment_status))
    || !((value.status === 'open' && value.settled_at === null)
      || (value.status === 'paid' && date(value.settled_at) && Date.parse(value.settled_at) >= Date.parse(value.created_at)))) invalid();
  // Keep only public fields used by this screen. Never retain adapter data or keys from a reply.
  return {id: value.id, rental_id: value.rental_id, amount: value.amount, status: value.status as Debt['status'],
    created_at: value.created_at, settled_at: value.settled_at as string | null, payment_status: value.payment_status as Debt['payment_status']};
}
const path = (id: string) => {
  if (!uuid(id)) invalid();
  return `/api/debts/${encodeURIComponent(id)}/`;
};

export async function getDebts(): Promise<Debt[]> {
  const data = await api<unknown>('/api/debts/');
  if (!Array.isArray(data)) invalid();
  const debts = data.map(parseDebt);
  if (new Set(debts.map(item => item.id)).size !== debts.length
    || new Set(debts.map(item => item.rental_id)).size !== debts.length) invalid();
  return debts;
}
export async function getDebt(id: string): Promise<Debt> {
  const debt = parseDebt(await api<unknown>(path(id)));
  if (debt.id !== id) invalid();
  return debt;
}
export async function settleDebt(id: string, key: string): Promise<Settlement> {
  const data = await api<unknown>(`${path(id)}settle/`, 'POST', {idempotency_key: key});
  if (!record(data) || !record(data.payment)) invalid();
  const debt = parseDebt(data.debt);
  const p = data.payment;
  if (debt.id !== id || !uuid(p.id) || !amount(p.amount) || p.amount !== debt.amount || !paymentStatus(p.status)
    || !date(p.created_at) || !(p.status === 'pending' ? p.resolved_at === null
      : date(p.resolved_at) && Date.parse(p.resolved_at) >= Date.parse(p.created_at))) invalid();
  return {debt, payment: {id: p.id, amount: p.amount, status: p.status,
    created_at: p.created_at, resolved_at: p.resolved_at as string | null}};
}

export function debtError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Сессия завершилась. Войдите снова.';
    if (error.status === 403) return 'Доступ не подтверждён. Проверьте сессию или обновите страницу.';
    if (error.status === 404) return 'Долг недоступен. Обновите список.';
    if (error.code === 'invalid_debt_response') return error.message;
  }
  // Raw error messages may contain financial/provider details; use a fixed safe message.
  return 'Не удалось обновить данные об оплате. Повторите проверку.';
}

export async function getRentals() {
  let metadata: ApiMetadata | undefined;
  const rentals = await api<Rental[]>('/api/rentals/', 'GET', undefined, value => {metadata = value;});
  if (!Array.isArray(rentals)) invalid();
  return {rentals, clock: clockFrom(metadata)};
}
