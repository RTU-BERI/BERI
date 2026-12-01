import type {Page} from '@playwright/test';
import type {Debt, Rental, Settlement} from '../src/features/rentals/types';
import {mockReservations} from './reservations-fixtures';

export const debtId = '20ac1849-631e-468f-8f9e-74a5423aa001';
export function rental(overrides: Partial<Rental> = {}): Rental {
  return {id: '30ac1849-631e-468f-8f9e-74a5423aa001', reservation_id: '10ac1849-631e-468f-8f9e-74a5423aa001',
    product_id: 1, pickup_point_id: 11, status: 'active', started_at: new Date(Date.now() - 90 * 60000).toISOString(),
    ended_at: null, hourly_rate_applied: '125.50', final_amount: null, payments: [], debt: null, ...overrides};
}
export function debt(overrides: Partial<Debt> = {}): Debt {
  return {id: debtId, rental_id: '30ac1849-631e-468f-8f9e-74a5423aa001', amount: '125.50', status: 'open',
    created_at: '2026-12-01T08:00:00Z', settled_at: null, payment_status: 'failed', ...overrides};
}
export function settlement(current: Debt, status: Settlement['payment']['status']): Settlement {
  return {debt: current, payment: {id: '40ac1849-631e-468f-8f9e-74a5423aa001', amount: current.amount, status,
    created_at: '2026-12-01T08:10:00Z', resolved_at: status === 'pending' ? null : '2026-12-01T08:10:01Z'}};
}
export async function mockDebts(page: Page, records: Debt[] = [], options: {anonymous?: boolean; employee?: boolean} = {}) {
  await mockReservations(page, [], options);
  await page.route('**/api/rentals/', route => route.fulfill({json: []}));
  await page.route('**/api/debts/', route => route.fulfill({json: records}));
  await page.route(/\/api\/debts\/[\da-f-]+\/$/, route => {
    const found = records.find(item => route.request().url().endsWith(`/${item.id}/`));
    return route.fulfill(found ? {json: found} : {status: 404, json: {detail: 'Not found'}});
  });
}
