import {api, ApiError} from '../../shared/api/client';

export const record = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
export const uuid = (v: unknown): v is string => typeof v === 'string' && /^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/.test(v);
export const date = (v: unknown): v is string => typeof v === 'string' && /^\d{4}-\d{2}-\d{2}T.*Z$/.test(v) && Number.isFinite(Date.parse(v));
export const amount = (v: unknown): v is string => typeof v === 'string' && /^(?:0|[1-9]\d{0,9})\.\d{2}$/.test(v);
const id = (v: unknown): v is number => typeof v === 'number' && Number.isSafeInteger(v) && v > 0;
export function invalid(): never {throw new ApiError('invalid_response', 'Сервер вернул неполные данные. Обновите состояние.');}
const nullableDate = (v: unknown) => v === null || date(v);
const nullableUuid = (v: unknown) => v === null || uuid(v);
const statuses = ['awaiting_payment', 'payment_pending', 'paid', 'active', 'completed', 'cancelled'];
export type Terms = {product_id: number; pickup_point_id: number; duration_days: number};
export type Quote = Terms & {hourly_rate_applied: string; initial_amount: string; currency: 'RUB'; available_count: number};
export type CreateInput = Terms & {party_type: 'individual' | 'organization'; party_input: Record<string, unknown>; creation_key: string; expected_initial_amount: string};
export type Contract = {
  id: string; number: string; status: string; product_id: number; pickup_point_id: number;
  reservation_id: string; rental_id: string | null; original_duration_days: number;
  planned_start_at: string; planned_end_at: string; current_end_at: string; created_at: string;
  hourly_rate_applied: string; initial_amount: string; total_paid_amount: string; currency: 'RUB';
  party_type: 'individual' | 'organization'; party_snapshot: Record<string, unknown>;
  item_snapshot: {product_name: string; pickup_point_name: string; pickup_point_address: string};
  requires_attention: boolean; attention_reason: string; pending_kind: string;
  can_pay: boolean; can_cancel: boolean; can_extend: boolean; is_overdue: boolean;
};
export function readContract(v: unknown): Contract {
  if (!record(v) || !uuid(v.id) || typeof v.number !== 'string' || !statuses.includes(String(v.status))
    || !id(v.product_id) || !id(v.pickup_point_id) || !uuid(v.reservation_id) || !nullableUuid(v.rental_id)
    || !id(v.original_duration_days) || v.original_duration_days > 365
    || !['planned_start_at', 'planned_end_at', 'current_end_at', 'created_at'].every(k => date(v[k]))
    || !['hourly_rate_applied', 'initial_amount', 'total_paid_amount'].every(k => amount(v[k])) || v.currency !== 'RUB'
    || !['individual', 'organization'].includes(String(v.party_type)) || !record(v.party_snapshot) || !record(v.item_snapshot)
    || !['product_name', 'pickup_point_name', 'pickup_point_address'].every(k => typeof (v.item_snapshot as Record<string, unknown>)[k] === 'string')
    || !['requires_attention', 'can_pay', 'can_cancel', 'can_extend', 'is_overdue'].every(k => typeof v[k] === 'boolean')
    || typeof v.attention_reason !== 'string' || !(v.pending_kind === null || typeof v.pending_kind === 'string')) invalid();
  // Only public fields needed by the screen; never retain lessor/provider metadata.
  const {id: ident, number, status, product_id, pickup_point_id, reservation_id, rental_id, original_duration_days,
    planned_start_at, planned_end_at, current_end_at, created_at, hourly_rate_applied, initial_amount, total_paid_amount,
    party_type, party_snapshot, requires_attention, attention_reason, can_pay, can_cancel, can_extend, is_overdue} = v;
  return {id: ident, number, status, product_id, pickup_point_id, reservation_id, rental_id, original_duration_days,
    planned_start_at, planned_end_at, current_end_at, created_at, hourly_rate_applied, initial_amount, total_paid_amount,
    currency: 'RUB', party_type, party_snapshot, item_snapshot: v.item_snapshot, requires_attention, attention_reason,
    pending_kind: v.pending_kind ?? '', can_pay, can_cancel, can_extend, is_overdue} as Contract;
}
export async function quoteContract(terms: Terms): Promise<Quote> {
  const v = await api<unknown>('/api/contracts/quote/', 'POST', terms);
  if (!record(v) || Object.entries(terms).some(([k, value]) => v[k] !== value) || !amount(v.hourly_rate_applied)
    || !amount(v.initial_amount) || v.currency !== 'RUB' || !Number.isSafeInteger(v.available_count) || Number(v.available_count) < 0) invalid();
  return v as Quote;
}
export async function createContract(input: CreateInput) {return readContract(await api('/api/contracts/', 'POST', input));}
export async function listContracts() {
  const v = await api<unknown>('/api/contracts/'); if (!Array.isArray(v)) invalid(); return v.map(readContract);
}
const path = (ident: string) => {if (!uuid(ident)) invalid(); return `/api/contracts/${ident}/`;};
export async function getContract(ident: string) {const v = readContract(await api(path(ident))); if (v.id !== ident) invalid(); return v;}
export async function cancelContract(ident: string) {const v = readContract(await api(`${path(ident)}cancel/`, 'POST', {})); if (v.id !== ident) invalid(); return v;}
export type Payment = {id: string; contract_id: string; extension_id: string | null; purpose: string; amount: string; currency: 'RUB'; status: 'pending' | 'failed' | 'succeeded'; created_at: string; resolved_at: string | null};
function readPayment(v: unknown, contractId: string): Payment {
  if (!record(v) || !uuid(v.id) || v.contract_id !== contractId || !nullableUuid(v.extension_id) || !['initial', 'extension'].includes(String(v.purpose))
    || !amount(v.amount) || v.currency !== 'RUB' || !['pending', 'failed', 'succeeded'].includes(String(v.status)) || !date(v.created_at) || !nullableDate(v.resolved_at)) invalid();
  return {id: v.id, contract_id: contractId, extension_id: v.extension_id, purpose: v.purpose, amount: v.amount,
    currency: 'RUB', status: v.status, created_at: v.created_at, resolved_at: v.resolved_at} as Payment;
}
export async function payContract(ident: string, key: string) {return readPayment(await api(`${path(ident)}pay/`, 'POST', {idempotency_key: key}), ident);}
export async function getPayments(ident: string) {
  const v = await api<unknown>(`${path(ident)}payments/`); if (!Array.isArray(v)) invalid(); return v.map(row => readPayment(row, ident));
}
export type Extension = {id: string; old_end_at: string; new_end_at: string; duration_days: number; amount: string; status: string; created_at: string; resolved_at: string | null; applied_at: string | null};
export async function getExtensions(ident: string): Promise<Extension[]> {
  const v = await api<unknown>(`${path(ident)}extensions/`); if (!Array.isArray(v)) invalid();
  for (const row of v) if (!record(row) || !uuid(row.id) || row.contract_id !== ident || !date(row.old_end_at) || !date(row.new_end_at)
    || !date(row.created_at) || !nullableDate(row.resolved_at) || !nullableDate(row.applied_at) || !amount(row.amount)
    || !id(row.duration_days) || !['pending', 'succeeded', 'failed'].includes(String(row.status))) invalid();
  return v as Extension[];
}
export const labels: Record<string, string> = {awaiting_payment: 'Ожидает оплаты', payment_pending: 'Ожидание результата оплаты', paid: 'Оплачен, ожидает выдачи', active: 'Активен', completed: 'Завершён', cancelled: 'Отменён', pending: 'Ожидание результата', succeeded: 'Оплата подтверждена', failed: 'Оплата отклонена'};
export const moscowTime = (v: string) => new Date(v).toLocaleString('ru-RU', {timeZone: 'Europe/Moscow'}) + ' МСК';
export const money = (v: string) => v.replace('.', ',') + ' ₽';
export function contractError(e: unknown): string {
  if (!(e instanceof ApiError)) return 'Не удалось получить подтверждение. Обновите данные перед следующим действием.';
  if (e.code === 'stale_quote') return 'Цена изменилась. Рассчитайте стоимость снова и подтвердите новые условия.';
  if (e.code === 'no_availability') return 'Свободных экземпляров больше нет. Обновите расчёт или выберите другой пункт выдачи.';
  if (e.code === 'idempotency_conflict') return 'Параметры операции не совпадают. Сначала проверьте список договоров.';
  return ({400: 'Проверьте поля и заново выберите подтверждённый адрес или организацию.', 401: 'Сессия завершилась. Войдите снова.',
    403: 'Доступ не подтверждён. Проверьте вход и обновите страницу для проверки CSRF.', 404: 'Договор не найден или недоступен вашему аккаунту.',
    409: 'Состояние изменилось. Обновите данные перед следующим действием.', 429: 'Слишком много запросов. Повторите позднее.',
    503: 'Сервис временно недоступен. Проверьте состояние операции перед повтором.'} as Record<number, string>)[e.status]
    ?? 'Подтверждение сервера не получено. Проверьте состояние операции перед повтором.';
}
