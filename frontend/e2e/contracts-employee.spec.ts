import {expect, test} from '@playwright/test';
import {contractId, mockContracts, shot, timestamp} from './contracts-fixtures';
const reservationId = 'c6050000-0000-4000-8000-000000000001';
for (const mode of ['unpaid', 'paid', 'legacy', 'malformed']) test(`mocked AC-605: employee issue ${mode}, preserves inspection checks`, async ({page}) => {
  await mockContracts(page, undefined, {employee: true}); let posted = 0;
  const fields = mode === 'legacy' ? {contract_id: null, contract_status: null, contract_current_end_at: null, contract_can_issue: null, contract_requires_attention: null}
    : {contract_id: contractId, contract_status: mode === 'paid' ? 'paid' : 'awaiting_payment', contract_current_end_at: '2026-12-04T10:00:00Z', contract_can_issue: mode === 'malformed' ? null : mode === 'paid', contract_requires_attention: false};
  await page.route('**/api/employee/reservations/*/inspections/', r => r.fulfill({json: {reservation_id: reservationId, reservation_status: 'active', assigned_product_item_id: 1, expected_assignment_id: 1, expires_at: '2099-12-03T10:00:00Z', ...fields,
    inspections: [{id: 1, product_item_id: 1, condition_ok: true, completeness_ok: true, comment: null, inspected_at: timestamp, problems: []}]}}));
  await page.route('**/api/employee/reservations/*/issue/', r => {++posted; return r.fulfill({status: 201, json: {id: 'c6050000-0000-4000-8000-000000000002', status: 'active', started_at: timestamp}});});
  await page.goto(`/employee/reservations/${reservationId}`);
  if (mode === 'malformed') {await expect(page.getByRole('alert')).toBeVisible(); expect(posted).toBe(0); return;}
  if (mode === 'unpaid') {await expect(page.getByRole('button', {name: 'Подтвердить выдачу'})).toBeDisabled(); await shot(page, '17-mock-employee-unpaid');}
  else {await expect(page.getByRole('button', {name: 'Подтвердить выдачу'})).toBeDisabled(); await page.getByLabel('Подтверждаю фактическую передачу товара клиенту').check(); await expect(page.getByRole('button', {name: 'Подтвердить выдачу'})).toBeEnabled(); if (mode === 'paid') await shot(page, '18-mock-employee-paid'); await page.getByRole('button', {name: 'Подтвердить выдачу'}).click(); await expect.poll(() => posted).toBe(1);}
});
test('mocked AC-605: return pending extension 409 requires refresh, never posts payment', async ({page}) => {
  await mockContracts(page, undefined, {employee: true}); let returns = 0; let payments = 0;
  page.on('request', r => {if (/\/pay\/|\/settle\//.test(r.url())) ++payments;});
  const rentalId = 'c6050000-0000-4000-8000-000000000002';
  await page.route('**/api/employee/rentals/*/', r => r.fulfill({json: {id: rentalId, product_item_id: 1, product_name: 'Учебная дрель', pickup_point_id: 11, status: 'active', started_at: timestamp, ended_at: null, final_amount: null, components: [], return_result: null,
    contract_id: contractId, contract_status: 'active', contract_current_end_at: '2026-12-04T10:00:00Z', contract_can_issue: false, contract_requires_attention: false}}));
  await page.route('**/api/employee/rentals/*/return/', r => {++returns; return r.fulfill({status: 409, json: {detail: 'Дождитесь результата продления.'}});});
  await page.goto(`/employee/rentals/${rentalId}`); await page.getByRole('radio', {name: 'Исправно', exact: true}).check(); await page.getByRole('radio', {name: 'Полный комплект', exact: true}).check();
  await page.getByRole('button', {name: 'Проверить введённое'}).click(); await shot(page, '19-mock-employee-return');
  await page.getByRole('button', {name: 'Подтвердить возврат', exact: true}).click(); await expect(page.getByRole('alert')).toContainText('Обновить данные'); await expect.poll(() => returns).toBe(1); expect(payments).toBe(0);
});
