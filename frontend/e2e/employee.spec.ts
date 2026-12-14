import {expect, test} from '@playwright/test';
import type {Page} from '@playwright/test';

const bookingId = '89258494-44bb-4ead-a4d1-2fec836b0411';
const employee = {id: '59e3321d-8f5d-4170-8f98-086bf4441061', account_type: 'employee', phone: 'private-phone', phone_verified: true};
const listUrl = '/employee/reservations';
const detailUrl = `${listUrl}/${bookingId}`;

async function fixture(page: Page) {
  const state = {
    reservation_status: 'active', assigned_product_item_id: 11 as number | null,
    expected_assignment_id: 71 as number | null,
    inspections: [] as {id: number; product_item_id: number; condition_ok: boolean; completeness_ok: boolean; comment: string | null; inspected_at: string; problems: {problem_type: string; description: string}[]}[],
    posts: [] as {path: string; data: Record<string, unknown>}[],
  };
  await page.route('**/api/auth/me/', route => route.fulfill({json: {authenticated: true, user: employee}}));
  await page.route('**/api/auth/csrf/', route => route.fulfill({json: {detail: 'csrf_ready'}}));
  await page.route('**/api/employee/reservations/**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() === 'GET') {
      if (path === '/api/employee/reservations/') {
        return route.fulfill({json: [{id: bookingId, product_id: 5, pickup_point_id: 3,
          assigned_product_item_id: state.assigned_product_item_id, status: state.reservation_status,
          expires_at: '2026-12-01T12:00:00Z', customer_phone: 'DO-NOT-DISPLAY-CUSTOMER'}]});
      }
      return route.fulfill({json: {reservation_id: bookingId, expires_at: '2026-12-01T12:00:00Z', ...state}});
    }
    const data = request.postDataJSON();
    state.posts.push({path, data});
    if (path.endsWith('/issue/')) {
      state.reservation_status = 'fulfilled';
      state.expected_assignment_id = null;
      return route.fulfill({status: 201, json: {id: '84a864e4-0229-4090-a55a-a6e13aa04bb4', status: 'active',
        started_at: '2026-11-20T12:00:00Z', payment_method_id: 'DO-NOT-DISPLAY-PAYMENT'}});
    }
    state.inspections.push({id: state.inspections.length + 1, product_item_id: state.assigned_product_item_id!,
      condition_ok: data.condition_ok, completeness_ok: data.completeness_ok,
      comment: data.comment, problems: data.problems, inspected_at: '2026-11-20T11:59:00Z'});
    if (path.endsWith('/replace/')) {
      state.assigned_product_item_id = 12;
      state.expected_assignment_id = 72;
    }
    return route.fulfill({json: {reservation_status: state.reservation_status}});
  });
  return state;
}

async function inspect(page: Page) {
  await page.getByLabel('Комплектность проверена и соответствует').check();
  await page.getByLabel('Состояние проверено, проблем нет').check();
  await page.getByRole('button', {name: 'Сохранить положительный осмотр'}).click();
  await expect(page.getByText('Положительный осмотр текущего экземпляра сохранён.')).toBeVisible();
}

async function problem(page: Page) {
  await page.getByLabel('Обнаружена проблема состояния', {exact: true}).check();
  await page.getByLabel('Комплектность проверена и соответствует').check();
  await page.getByLabel('Описание проблемы').fill('Трещина корпуса');
  await page.getByLabel('Причина замены (до 30 символов)').fill('Повреждение корпуса');
}

test('mocked employee: automatic replacement, new inspection and new assignment for issue', async ({page}) => {
  const state = await fixture(page);
  await page.goto(detailUrl);
  await problem(page);
  await page.getByRole('button', {name: 'Зафиксировать проблему и заменить'}).click();
  await expect(page.getByRole('definition').filter({hasText: '№12'})).toBeVisible();
  expect(state.posts[0].data).toEqual({expected_assignment_id: 71, condition_ok: false, completeness_ok: true,
    comment: null, problems: [{problem_type: 'damage', description: 'Трещина корпуса'}], reason: 'Повреждение корпуса'});
  await expect(page.getByRole('button', {name: 'Подтвердить выдачу'})).toHaveCount(0);
  await inspect(page);
  await page.getByLabel('Подтверждаю фактическую передачу товара клиенту').check();
  await page.getByRole('button', {name: 'Подтвердить выдачу'}).click();
  await expect(page.getByRole('heading', {name: 'Аренда началась'})).toBeVisible();
  expect(state.posts[1].data.expected_assignment_id).toBe(72);
  expect(state.posts[2].data).toEqual({expected_assignment_id: 72});
  await expect(page.getByText('Трещина корпуса', {exact: true})).toBeVisible();
});
