import {expect, test} from '@playwright/test';
import type {Page} from '@playwright/test';

// Моки проверяют поведение страницы; настоящая интеграция — в отдельном live-spec.
const rentalId = 'e861eb44-346a-4f35-b0ca-5a1dca6a5f8a';
const detailPath = `/employee/rentals/${rentalId}`;
const summary = {id: rentalId, product_item_id: 17, product_name: 'Учебная дрель', pickup_point_id: 3,
  status: 'active', started_at: '2026-11-29T08:00:00Z'};
const components = [{id: 101, name: 'Кейс', quantity: 1}, {id: 102, name: 'Кабель', quantity: 2}];
const employee = {id: 'employee-fixture', account_type: 'employee', phone: 'synthetic', phone_verified: false};
const healthy = {condition_ok: true, completeness_ok: true, comment: null, problems: []};

async function mockReturn(page: Page) {
  const state = {status: 'active', result: null as Record<string, unknown> | null,
    posts: [] as Record<string, unknown>[]};
  await page.route('**/api/auth/me/', route => route.fulfill({json: {authenticated: true, user: employee}}));
  await page.route('**/api/auth/csrf/', route => route.fulfill({json: {detail: 'csrf_ready'}}));
  await page.route('**/api/employee/rentals/**', route => {
    const request = route.request();
    if (request.method() === 'POST') {
      const input = request.postDataJSON();
      state.posts.push(input);
      state.status = 'completed';
      state.result = {id: rentalId, product_item_id: 17, status: 'completed', ended_at: '2026-11-29T08:37:30Z',
        final_amount: '78.44', item_status: input.condition_ok && input.completeness_ok ? 'available' : 'unavailable',
        inspection: {...input, id: 55, inspected_at: '2026-11-29T08:37:30Z'}};
      return route.fulfill({status: 201, json: state.result});
    }
    if (new URL(request.url()).pathname === '/api/employee/rentals/') {
      return route.fulfill({json: state.status === 'active' ? [{...summary, customer_phone: 'PRIVATE_CUSTOMER'}] : []});
    }
    return route.fulfill({json: {...summary, status: state.status, components, return_result: state.result,
      ended_at: state.result?.ended_at ?? null, final_amount: state.result?.final_amount ?? null}});
  });
  return state;
}

async function healthyReview(page: Page) {
  await page.getByRole('radio', {name: 'Исправно', exact: true}).check();
  await page.getByRole('radio', {name: 'Полный комплект', exact: true}).check();
  await page.getByRole('button', {name: 'Проверить введённое'}).click();
  await expect(page.getByRole('heading', {name: 'Проверьте данные перед возвратом'})).toBeVisible();
}

test('mocked return: list loading, find, reload and UUID route', async ({page}) => {
  await mockReturn(page);
  let release!: () => void;
  const pending = new Promise<void>(resolve => {release = resolve;});
  await page.route('**/api/employee/rentals/', async route => {await pending; await route.fallback();});
  await page.goto('/employee/rentals');
  await expect(page.getByText('Загрузка аренд…')).toBeVisible();
  release();
  await expect(page.getByRole('cell').filter({hasText: 'Учебная дрель'})).toBeVisible();
  await expect(page.getByText('PRIVATE_CUSTOMER')).toHaveCount(0);
  await page.getByLabel('Найти по номеру аренды или названию').fill('несуществующее');
  await expect(page.getByText('Аренды не найдены.')).toBeVisible();
  await page.getByLabel('Найти по номеру аренды или названию').fill('дрель');
  await page.getByRole('link', {name: 'Оформить возврат'}).click();
  await expect(page).toHaveURL(new RegExp(rentalId));
  await page.reload();
  await expect(page.getByRole('heading', {name: 'Возвратный осмотр'})).toBeVisible();
});

test('mocked return: empty list, failed GET and retry are distinct', async ({page}) => {
  await mockReturn(page);
  await page.route('**/api/employee/rentals/', route => route.fulfill({json: []}));
  await page.goto('/employee/rentals');
  await expect(page.getByText('Активных аренд в вашем пункте выдачи нет.')).toBeVisible();
  await page.route('**/api/employee/rentals/', route => route.fulfill({status: 503, json: {}}));
  await page.getByRole('button', {name: 'Обновить аренды'}).click();
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(page.getByText('Активных аренд в вашем пункте выдачи нет.')).toHaveCount(0);
  await page.unroute('**/api/employee/rentals/');
  await page.getByRole('button', {name: 'Обновить аренды'}).click();
  await expect(page.getByRole('link', {name: 'Оформить возврат'})).toBeVisible();
});

test('mocked return: review, edit draft, confirm and server amount/result survive reload', async ({page}) => {
  const state = await mockReturn(page);
  await page.goto(detailPath);
  await healthyReview(page);
  expect(state.posts).toHaveLength(0);
  await page.getByRole('button', {name: 'Исправить до подтверждения'}).click();
  await page.getByLabel('Комментарий к возврату').fill('Комплект проверен');
  await page.getByRole('button', {name: 'Проверить введённое'}).click();
  await expect(page.getByText('Комплект проверен', {exact: true})).toBeVisible();
  await page.getByRole('button', {name: 'Подтвердить возврат', exact: true}).click();
  await expect(page.getByRole('heading', {name: 'Возврат оформлен'})).toBeVisible();
  await expect(page.getByText('Итоговая сумма: 78,44 ₽')).toBeVisible();
  await expect(page.getByText('Состояние вещи после возврата: Доступна для аренды')).toBeVisible();
  expect(state.posts).toEqual([{...healthy, comment: 'Комплект проверен'}]);
  await expect(page.getByRole('button', {name: 'Исправить до подтверждения'})).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('heading', {name: 'Возврат оформлен'})).toBeVisible();
  expect(state.posts).toHaveLength(1);
  await page.getByRole('link', {name: 'Вернуться к активным арендам'}).click();
  await expect(page.getByText('Активных аренд в вашем пункте выдачи нет.')).toBeVisible();
});

test('mocked return: damage and malfunction use real problem choices', async ({page}) => {
  const state = await mockReturn(page);
  await page.goto(detailPath);
  await page.getByRole('radio', {name: 'Есть повреждение или неисправность'}).check();
  await page.getByRole('radio', {name: 'Полный комплект', exact: true}).check();
  await page.getByRole('button', {name: 'Добавить проблему состояния'}).click();
  await page.getByLabel('Вид проблемы').selectOption('malfunction');
  await page.getByLabel('Описание проблемы').fill('Не включается');
  await page.getByRole('button', {name: 'Проверить введённое'}).click();
  await page.getByRole('button', {name: 'Подтвердить возврат', exact: true}).click();
  await expect(page.getByText('Состояние вещи после возврата: Недоступна для аренды')).toBeVisible();
  expect(state.posts).toEqual([{...healthy, condition_ok: false, problems: [{problem_type: 'malfunction', description: 'Не включается'}]}]);
});

test('mocked return: missing components use API IDs and aggregate quantity limits', async ({page}) => {
  const state = await mockReturn(page);
  await page.goto(detailPath);
  await page.getByRole('radio', {name: 'Исправно', exact: true}).check();
  await page.getByRole('radio', {name: 'Есть недостача', exact: true}).check();
  for (let index = 0; index < 2; index++) {
    await page.getByRole('button', {name: 'Добавить недостающую комплектующую'}).click();
    await page.getByLabel('Комплектующая', {exact: true}).nth(index).selectOption('102');
    await page.getByLabel('Недостающее количество').nth(index).fill(index === 0 ? '2' : '1');
    await page.getByLabel('Описание проблемы').nth(index).fill('Нет кабеля');
  }
  await page.getByRole('button', {name: 'Проверить введённое'}).click();
  await expect(page.getByRole('alert')).toContainText('превышает количество в комплекте (2)');
  expect(state.posts).toHaveLength(0);
  await page.getByRole('button', {name: 'Убрать проблему'}).last().click();
  await page.getByRole('button', {name: 'Проверить введённое'}).click();
  await expect(page.getByText('Нет кабеля — Кабель, 2 шт.', {exact: true})).toBeVisible();
  await page.getByRole('button', {name: 'Подтвердить возврат', exact: true}).click();
  await expect(page.getByRole('heading', {name: 'Возврат оформлен'})).toBeVisible();
  expect(state.posts[0]).toEqual({...healthy, completeness_ok: false, problems: [
    {problem_type: 'missing_component', description: 'Нет кабеля', product_component_id: 102, missing_quantity: 2},
  ]});
});

test('mocked return: required selections, description and component choice are validated', async ({page}) => {
  const state = await mockReturn(page);
  await page.goto(detailPath);
  await page.getByRole('button', {name: 'Проверить введённое'}).click();
  await expect(page.getByRole('alert')).toContainText('Укажите состояние вещи');
  await page.getByRole('radio', {name: 'Есть повреждение или неисправность'}).check();
  await page.getByRole('radio', {name: 'Полный комплект', exact: true}).check();
  await page.getByRole('button', {name: 'Проверить введённое'}).click();
  await expect(page.getByRole('alert')).toContainText('Добавьте и опишите');
  await page.getByRole('button', {name: 'Добавить проблему состояния'}).click();
  await page.getByLabel('Описание проблемы').fill('   ');
  await page.getByRole('button', {name: 'Проверить введённое'}).click();
  await expect(page.getByRole('alert')).toContainText('описание каждой проблемы');
  expect(state.posts).toHaveLength(0);
});

test('mocked return: synchronous guard blocks a double confirmation', async ({page}) => {
  const state = await mockReturn(page);
  await page.goto(detailPath);
  await healthyReview(page);
  let release!: () => void;
  const pending = new Promise<void>(resolve => {release = resolve;});
  await page.route('**/return/', async route => {await pending; await route.fallback();});
  const confirm = page.getByRole('button', {name: 'Подтвердить возврат', exact: true});
  await confirm.evaluate(button => {(button as HTMLButtonElement).click(); (button as HTMLButtonElement).click();});
  await expect(page.getByText('Сохраняем возврат…')).toBeVisible();
  await expect(confirm).toBeDisabled();
  await expect(page.getByRole('button', {name: 'Исправить до подтверждения'})).toBeDisabled();
  release();
  await expect(page.getByRole('heading', {name: 'Возврат оформлен'})).toBeVisible();
  expect(state.posts).toHaveLength(1);
});

test('mocked return: lost response is not success until a GET confirms completed state', async ({page}) => {
  const state = await mockReturn(page);
  let postCount = 0;
  await page.route('**/return/', route => {
    postCount++;
    state.status = 'completed';
    state.result = {id: rentalId, product_item_id: 17, status: 'completed', ended_at: '2026-11-29T08:37:30Z',
      final_amount: '78.44', item_status: 'available', inspection: {...healthy, id: 55, inspected_at: '2026-11-29T08:37:30Z'}};
    return route.abort();
  });
  await page.goto(detailPath);
  await healthyReview(page);
  await page.getByRole('button', {name: 'Подтвердить возврат', exact: true}).click();
  await expect(page.getByRole('alert')).toContainText('Результат возврата пока неизвестен');
  await expect(page.getByRole('heading', {name: 'Возврат оформлен'})).toHaveCount(0);
  await expect(page.getByRole('button', {name: 'Подтвердить возврат', exact: true})).toBeDisabled();
  await page.getByRole('button', {name: 'Обновить данные'}).click();
  await expect(page.getByRole('heading', {name: 'Возврат оформлен'})).toBeVisible();
  expect(postCount).toBe(1);
});

for (const status of [400, 403, 404, 409]) {
  test(`mocked return: POST ${status} requires refresh and does not show success`, async ({page}) => {
    await mockReturn(page);
    await page.route('**/return/', route => route.fulfill({status, json: {detail: 'Сервер отклонил возврат'}}));
    await page.goto(detailPath);
    await healthyReview(page);
    await page.getByRole('button', {name: 'Подтвердить возврат', exact: true}).click();
    await expect(page.getByRole('alert')).toContainText('Обновить данные');
    await expect(page.getByRole('heading', {name: 'Возврат оформлен'})).toHaveCount(0);
    await expect(page.getByRole('button', {name: 'Подтвердить возврат', exact: true})).toBeDisabled();
    await page.getByRole('button', {name: 'Обновить данные'}).click();
    await expect(page.getByRole('heading', {name: 'Возвратный осмотр'})).toBeVisible();
  });
}

test('mocked return: malformed read response is an error, not empty or usable data', async ({page}) => {
  await mockReturn(page);
  await page.route('**/api/employee/rentals/', route => route.fulfill({json: {results: []}}));
  await page.goto('/employee/rentals');
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(page.getByText('Активных аренд в вашем пункте выдачи нет.')).toHaveCount(0);
});

test('mocked return: customer cannot mount the employee screen', async ({page}) => {
  await mockReturn(page);
  await page.route('**/api/auth/me/', route => route.fulfill({json: {authenticated: true, user: {...employee, account_type: 'customer'}}}));
  await page.goto('/employee/rentals');
  await expect(page.getByRole('heading', {name: 'Доступ только сотрудникам'})).toBeVisible();
  await expect(page.getByRole('link', {name: 'Возврат товаров →'})).toHaveCount(0);
});
