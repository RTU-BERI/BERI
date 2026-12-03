import {api} from '../../shared/api/client';
import {amount, date, invalid, record, uuid} from '../contracts/api';
export type Address = {value: string; fias_id: string | null; address_token: string};
export type Organization = {id: string; inn: string; kpp: string; ogrn: string; name: string; legal_address: string};
export async function addresses(query: string): Promise<Address[]> {
  const v = await api<unknown>(`/api/integrations/addresses/?query=${encodeURIComponent(query)}`);
  if (!record(v) || !Array.isArray(v.suggestions)) invalid();
  for (const row of v.suggestions) if (!record(row) || typeof row.value !== 'string' || typeof row.address_token !== 'string'
    || !(row.fias_id === null || typeof row.fias_id === 'string')) invalid();
  return v.suggestions as Address[];
}
export async function organizations(inn: string): Promise<Organization[]> {
  const v = await api<unknown>(`/api/integrations/organizations/?inn=${encodeURIComponent(inn)}`);
  if (!record(v) || !Array.isArray(v.organizations)) invalid();
  for (const row of v.organizations) if (!record(row) || !uuid(row.id)
    || !['inn', 'kpp', 'ogrn', 'name', 'legal_address'].every(k => typeof row[k] === 'string')) invalid();
  return v.organizations as Organization[];
}
export type Rates = {rate_date: string; stale: boolean; equivalents: {USD: string; EUR: string}; rates: {currency: string; nominal: number; value_rub: string}[]};
export async function exchangeRates(rubles: string): Promise<Rates> {
  const v = await api<unknown>(`/api/integrations/exchange-rates/?amount=${encodeURIComponent(rubles)}`);
  if (!record(v) || v.amount_rub !== rubles || typeof v.rate_date !== 'string' || !Number.isFinite(Date.parse(v.rate_date))
    || typeof v.stale !== 'boolean' || !record(v.equivalents) || !amount(v.equivalents.USD) || !amount(v.equivalents.EUR) || !Array.isArray(v.rates)) invalid();
  for (const row of v.rates) if (!record(row) || !['USD', 'EUR'].includes(String(row.currency)) || !Number.isSafeInteger(row.nominal)
    || Number(row.nominal) < 1 || typeof row.value_rub !== 'string' || !/^\d+\.\d+$/.test(row.value_rub)) invalid();
  return v as Rates;
}
