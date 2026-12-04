import {expect, test} from '@playwright/test';
import {mockReservations, reservation} from './reservations-fixtures';
import {mockDebts, rental} from './rentals-fixtures';
import {contractId, mockContracts, openCheckout} from './contracts-fixtures';

test('mocked AC-FINAL: linked reservation has contract navigation, no legacy cancel or expiry', async ({page}) => {
  await mockReservations(page, [reservation({contract_id: contractId, expires_at: new Date(Date.now() - 3600000).toISOString()})]);
  await page.goto('/my-reservations');
  await expect(page.getByRole('link', {name: 'договором аренды'})).toHaveAttribute('href', `/my-contracts/${contractId}`);
  await expect(page.getByRole('button', {name: 'Отменить бронирование', exact: true})).toHaveCount(0);
  await expect(page.getByText('Срок действия', {exact: true})).toHaveCount(0);
});
for (const status of ['active','completed'] as const) test(`mocked AC-FINAL: ${status} contract rental hides legacy postpayment`, async ({page}) => {
  await mockDebts(page);
  await page.route('**/api/rentals/', r => r.fulfill({json: [rental({contract_id: contractId, status,
    ...(status === 'completed' ? {ended_at: new Date().toISOString(),final_amount:'600.00'} : {})})]}));
  await page.goto('/my-rentals');
  await expect(page.getByRole('link', {name: 'договоре аренды'})).toHaveAttribute('href', `/my-contracts/${contractId}`);
  await expect(page.getByRole('heading', {name: 'Тестовая оплата', exact: true})).toHaveCount(0);
  await expect(page.getByText('Будет определена после возврата', {exact: true})).toHaveCount(0);
});
test('mocked AC-FINAL: Moscow display does not depend on device timezone', async ({page}) => {
  await mockReservations(page);await page.goto('/catalog');
  const values = await page.evaluate(async () => {
    const reservationPath = '/src/features/reservations/api.ts';const employeePath = '/src/features/employee/api.ts';
    const a = await import(reservationPath);const b = await import(employeePath);
    return [a.formatReservationDate('2026-12-04T10:00:00Z'),b.displayTime('2026-12-04T10:00:00Z')];
  });
  for (const value of values) {expect(value).toContain('13:00');expect(value).toMatch(/GMT\+3|МСК/);}
});
test('mocked AC-FINAL: stale unselected address suggestions expire before selection', async ({page}) => {
  await page.clock.install();await mockContracts(page);await openCheckout(page);
  await page.getByLabel('ФИО', {exact: true}).fill('Учебный Клиент');await page.getByLabel('Адрес', {exact: true}).fill('Москва');
  await page.clock.runFor(400);
  await expect(page.getByRole('button', {name: 'Москва, учебный адрес', exact: true})).toBeVisible();
  await page.clock.fastForward(900001);
  await expect(page.getByRole('button', {name: 'Москва, учебный адрес', exact: true})).toHaveCount(0);
  await expect(page.getByRole('alert')).toContainText('Срок подтверждения адреса истёк');
});
test('mocked AC-FINAL: paid problematic item explains attention without cancellation consent', async ({page}) => {
  await mockContracts(page, undefined, {employee:true});const reservationId='c6050000-0000-4000-8000-000000000001';
  await page.route('**/api/employee/reservations/*/inspections/', r=>r.fulfill({json:{reservation_id:reservationId,reservation_status:'active',assigned_product_item_id:1,expected_assignment_id:1,expires_at:'2099-12-03T10:00:00Z',
    contract_id:contractId,contract_status:'paid',contract_current_end_at:'2099-12-04T10:00:00Z',contract_can_issue:true,contract_requires_attention:false,inspections:[]}}));
  await page.goto(`/employee/reservations/${reservationId}`);await page.getByLabel('Обнаружена проблема состояния', {exact:true}).check();
  await expect(page.getByText(/оплаченный договор потребует ручного разбора/)).toBeVisible();
  await expect(page.getByLabel(/Если свободной замены нет, отменить бронь/)).toHaveCount(0);
});
