import {uuid} from './api';
import type {CreateInput} from './api';

type Operation = {key: string; state: 'unknown' | 'pending' | 'failed' | 'succeeded'; updated: number; paymentId?: string};
const prefix = 'beri:academic:v1:';
let account: string | null = null;
let epoch = 0;
const creations = new Map<string, CreateInput>();
export const rememberedCreation = (customer: string) => creations.get(customer) ?? null;
export function rememberCreation(customer: string, input: CreateInput) {creations.set(customer, input);}
// sessionStorage survives reload in this tab, but contains no party data or tokens.
function read(key: string): Operation | null {
  try {
    const raw = sessionStorage.getItem(prefix + key); if (!raw) return null;
    const v = JSON.parse(raw);
    if (!uuid(v.key) || !['unknown', 'pending', 'failed', 'succeeded'].includes(v.state)
      || typeof v.updated !== 'number' || (v.paymentId !== undefined && !uuid(v.paymentId))) return null;
    return v;
  } catch {return null;}
}
function write(key: string, value: Operation) {
  try {
    const keys = Object.keys(sessionStorage).filter(k => k.startsWith(prefix));
    // Never evict unresolved operations: refusing a new write is safer than losing a key.
    if (!sessionStorage.getItem(prefix + key) && keys.length >= 100) throw new Error('storage full');
    sessionStorage.setItem(prefix + key, JSON.stringify(value));
  } catch {throw new Error('Не удалось сохранить ключ операции в этой вкладке. Разрешите sessionStorage и повторите.');}
}
export function synchronizeContractAccount(next: string | null) {
  if (account !== next) {++epoch; account = next;}
  for (const customer of creations.keys()) if (customer !== next) creations.delete(customer);
  try {for (const key of Object.keys(sessionStorage)) {
    if (key.startsWith(prefix) && (next === null || !key.startsWith(`${prefix}${next}:`))) sessionStorage.removeItem(key);
  }} catch {/* New writes fail closed with an actionable message in checkout/payment. */}
}
export const operationEpoch = () => epoch;
export function paymentOperation(customer: string, contract: string) {return read(`${customer}:pay:${contract}`);}
export function savePayment(customer: string, contract: string, operation: Operation, generation: number) {
  if (generation === epoch && account === customer) write(`${customer}:pay:${contract}`, operation);
}
export function beginPayment(customer: string, contract: string, mayStart: boolean): Operation {
  const previous = paymentOperation(customer, contract);
  if (previous && ['unknown', 'pending'].includes(previous.state)) return previous;
  if (previous?.state === 'succeeded') throw new Error('Оплата уже подтверждена. Обновите договор.');
  if (!mayStart) throw new Error('Сначала обновите состояние договора и платежей.');
  const operation: Operation = {key: crypto.randomUUID(), state: 'unknown', updated: Date.now()};
  write(`${customer}:pay:${contract}`, operation); return operation;
}
export function unfinishedCreation(customer: string) {return read(`${customer}:create`);}
export function markCreation(customer: string, key: string) {write(`${customer}:create`, {key, state: 'unknown', updated: Date.now()});}
export function clearCreation(customer: string, generation: number) {
  if (generation === epoch && account === customer) {sessionStorage.removeItem(`${prefix}${customer}:create`); creations.delete(customer);}
}
