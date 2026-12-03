import {expect, type Page} from '@playwright/test';
import {mockReservations} from './reservations-fixtures';
import type {Contract} from '../src/features/contracts/api';

export const contractId = 'c6010000-0000-4000-8000-000000000001';
export const orgId = 'c6020000-0000-4000-8000-000000000001';
export const paymentId = 'c6030000-0000-4000-8000-000000000001';
export const timestamp = '2026-12-03T10:00:00Z';
export function contract(overrides: Partial<Contract> = {}): Contract {
  return {id: contractId, number: 'AC-УЧЕБНЫЙ-001', status: 'awaiting_payment', product_id: 1, pickup_point_id: 11,
    reservation_id: 'c6010000-0000-4000-8000-000000000002', rental_id: null, original_duration_days: 1,
    planned_start_at: timestamp, planned_end_at: '2026-12-04T10:00:00Z', current_end_at: '2026-12-04T10:00:00Z', created_at: timestamp,
    hourly_rate_applied: '125.50', initial_amount: '3012.00', total_paid_amount: '0.00', currency: 'RUB',
    party_type: 'individual', party_snapshot: {full_name: 'Учебный Клиент', phone: '+12025550188', address: {value: 'Учебный адрес'}},
    item_snapshot: {product_name: 'Учебная дрель', pickup_point_name: 'Учебный ПВ №1', pickup_point_address: 'Учебный адрес №1'},
    requires_attention: false, attention_reason: '', pending_kind: '', can_pay: true, can_cancel: true, can_extend: false, is_overdue: false, ...overrides};
}
export const payment = (status = 'succeeded') => ({id: paymentId, contract_id: contractId, extension_id: null, purpose: 'initial', amount: '3012.00', currency: 'RUB', status, created_at: timestamp, resolved_at: status === 'pending' ? null : timestamp, extension: null, contract_status: status === 'succeeded' ? 'paid' : 'awaiting_payment', current_end_at: '2026-12-04T10:00:00Z'});
export const organization = {id: orgId, inn: '0000000000', kpp: '000001001', ogrn: '1000000000000', name: 'Учебная организация', legal_address: 'Москва, учебный юридический адрес', source: 'dadata', fetched_at: timestamp};
export async function mockContracts(page: Page, initial = contract(), options: {anonymous?: boolean; employee?: boolean} = {}) {
  await mockReservations(page, [], options);
  await page.route('**/api/contracts/quote/', route => {const t = route.request().postDataJSON(); return route.fulfill({json: {...t, hourly_rate_applied: '125.50', initial_amount: t.duration_days === 2 ? '6024.00' : '3012.00', currency: 'RUB', available_count: t.pickup_point_id === 11 ? 3 : 0}});});
  await page.route('**/api/integrations/exchange-rates/?*', route => route.fulfill({json: {amount_rub: new URL(route.request().url()).searchParams.get('amount'), rate_date: '2026-12-03', stale: false, equivalents: {USD: '33.47', EUR: '30.12'}, rates: [{currency: 'USD', nominal: 1, value_rub: '90.00000000'}, {currency: 'EUR', nominal: 1, value_rub: '100.00000000'}]}}));
  await page.route('**/api/integrations/addresses/?*', route => route.fulfill({json: {suggestions: [{value: 'Москва, учебный адрес', fias_id: null, address_token: 'synthetic-signed-address'}]}}));
  await page.route('**/api/integrations/organizations/?*', route => route.fulfill({json: {organizations: [organization]}}));
  await page.route('**/api/contracts/', route => route.fulfill({status: route.request().method() === 'POST' ? 201 : 200, json: route.request().method() === 'POST' ? initial : [initial]}));
  await page.route(`**/api/contracts/${contractId}/`, route => route.fulfill({json: initial}));
  await page.route('**/api/contracts/*/payments/', route => route.fulfill({json: []}));
  await page.route('**/api/contracts/*/extensions/', route => route.fulfill({json: []}));
  await page.route('**/api/contracts/*/documents/', route => route.fulfill({json: {documents: [], pending_types: []}}));
  await page.route('**/api/telegram/binding/', route => route.fulfill({json: {linked: false, telegram_user_id: null, linked_at: null}}));
}
export async function openCheckout(page: Page) {
  await page.goto('/products/1?pickup_point=11');
  await expect(page.getByText('Итого:', {exact: false})).toContainText('3012,00');
}
export async function fillIndividual(page: Page, captureAddress = false) {
  await page.getByLabel('ФИО', {exact: true}).fill('Учебный Клиент');
  await page.getByLabel('Адрес', {exact: true}).fill('Москва');
  if (captureAddress) {await expect(page.getByRole('button', {name: 'Москва, учебный адрес', exact: true})).toBeVisible(); await shot(page, '28-mock-address-suggestions');}
  await page.getByRole('button', {name: 'Москва, учебный адрес', exact: true}).click();
  await page.getByLabel('Подтверждаю срок, цену и условия договора').check();
}
export async function shot(page: Page, name: string) {
  const root = process.env.BERI_AC_SCREENSHOTS;
  if (root) await page.screenshot({path: `${root}/${name}.png`, fullPage: true});
}
