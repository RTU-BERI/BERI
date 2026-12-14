import type {Page} from '@playwright/test';

const product = {
  id: 1, name: 'Учебная дрель', category: {id: 1, name: 'Инструменты'}, status: 'fixture-status',
  description: 'Учебное описание.', image_url: null, brand: 'Учебный бренд', model: 'Д-1',
  attributes: [{name: 'Мощность', unit: 'Вт', value_number: '750.000000', value_text: null, value_boolean: null}],
  components: [{name: 'Кейс', quantity: 1}],
  tariff: {hourly_rate: '125.50', valid_from: '2026-10-01T00:00:00Z', valid_to: null},
};
const customer = {id: 'd294c03e-d99e-4a29-a7bc-62c0b3bb0818', phone: '+12025550188',
  account_type: 'customer', phone_verified: true};

export async function mockCustomer(page: Page) {
  await page.route('**/api/auth/me/', route => route.fulfill({json: {authenticated: true, user: customer}}));
  await page.route('**/api/auth/csrf/', async route => {
    await page.context().addCookies([{name: 'csrftoken', value: 'synthetic-csrf', url: new URL(route.request().url()).origin}]);
    await route.fulfill({json: {detail: 'csrf_ready'}});
  });
  await page.route('**/api/notifications/unread-count/', route => route.fulfill({json: {unread_count: 0}}));
  await page.route('**/api/categories/', route => route.fulfill({json: [product.category]}));
  await page.route(/\/api\/products\/(?:\?.*)?$/, route => route.fulfill({json: [{...product, category: product.category.id}]}));
  await page.route('**/api/products/1/', route => route.fulfill({json: product}));
  await page.route('**/api/products/1/availability/', route => route.fulfill({
    json: {product_id: 1, pickup_points: [{pickup_point_id: 11, available_count: 3}]},
  }));
  await page.route('**/api/pickup-points/', route => route.fulfill({
    json: [{id: 11, name: 'Учебный ПВ №1', address: 'Учебный адрес №1', status: 'fixture-status'}],
  }));
}
