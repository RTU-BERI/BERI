import {api, ApiError} from '../../shared/api/client';
import type {Debt, PaymentStatus, Rental, RentalPayment, Settlement} from './types';
import type {ApiMetadata} from '../../shared/api/client';
import type {Clock} from '../reservations/types';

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

function parsePayment(value: unknown): RentalPayment {
  if (!record(value) || !uuid(value.id) || !amount(value.amount) || !paymentStatus(value.status)
    || !date(value.created_at) || !(value.status === 'pending' ? value.resolved_at === null
      : date(value.resolved_at) && Date.parse(value.resolved_at) >= Date.parse(value.created_at))) invalid();
  return {id: value.id, amount: value.amount, status: value.status, created_at: value.created_at,
    resolved_at: value.resolved_at as string | null};
}
function parseRental(value: unknown): Rental {
  const id = (v: unknown) => typeof v === 'number' && Number.isSafeInteger(v) && v > 0;
  if (!record(value) || !uuid(value.id) || !(value.contract_id === undefined || value.contract_id === null || uuid(value.contract_id)) || !uuid(value.reservation_id) || !id(value.product_id) || !id(value.pickup_point_id)
    || !date(value.started_at) || !amount(value.hourly_rate_applied) || !Array.isArray(value.payments)
    || !(value.final_amount === null || value.final_amount === '0.00' || amount(value.final_amount))
    || !(value.status === 'active' ? value.ended_at === null && value.final_amount === null
      : value.status === 'completed' && date(value.ended_at) && Date.parse(value.ended_at) >= Date.parse(value.started_at))) invalid();
  const payments = value.payments.map(parsePayment);
  if (new Set(payments.map(p => p.id)).size !== payments.length
    || payments.some((p, index) => index > 0 && Date.parse(p.created_at) < Date.parse(payments[index - 1].created_at))) invalid();
  const debt = value.debt === null ? null : parseDebt(value.debt);
  if (debt && debt.rental_id !== value.id) invalid();
  return {contract_id: value.contract_id as string | null | undefined ?? null, id: value.id, reservation_id: value.reservation_id, product_id: value.product_id as number, pickup_point_id: value.pickup_point_id as number,
    status: value.status as Rental['status'], started_at: value.started_at, ended_at: value.ended_at as string | null,
    hourly_rate_applied: value.hourly_rate_applied, final_amount: value.final_amount as string | null, payments, debt};
}
export async function getRentals(): Promise<{rentals: Rental[]; clock: Clock}> {
  let metadata: ApiMetadata | undefined;
  const data = await api<unknown>('/api/rentals/', 'GET', undefined, value => {metadata = value;});
  if (!Array.isArray(data)) invalid();
  const rentals = data.map(parseRental);
  if (new Set(rentals.map(rental => rental.id)).size !== rentals.length) invalid();
  const clock: Clock = metadata?.serverDate !== null && metadata?.serverDate !== undefined
    ? {epoch: metadata.serverDate + metadata.roundTripMs / 2, monotonic: metadata.receivedAt, source: 'server'}
    : {epoch: Date.now(), monotonic: performance.now(), source: 'device'};
  return {rentals, clock};
}
export async function getRental(id: string): Promise<Rental> {
  if (!uuid(id)) invalid();
  const rental = parseRental(await api<unknown>(`/api/rentals/${id}/`));
  if (rental.id !== id) invalid();
  return rental;
}
