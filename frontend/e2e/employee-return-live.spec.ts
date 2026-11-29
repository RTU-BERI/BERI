import {readFileSync} from 'node:fs';
import {expect, test} from '@playwright/test';
import type {BrowserContext, Page} from '@playwright/test';

type Fixture = {password: string; users: Record<string, string>; rentals: Record<string, {id: string; booking_id: string}>};
const fixturePath = process.env.BERI_RETURN_LIVE_FIXTURE;
test.skip(!fixturePath, 'Нужны приватные учебные данные отдельной PostgreSQL.');
const fixture: Fixture | null = fixturePath ? JSON.parse(readFileSync(fixturePath, 'utf8')) : null;

async function login(context: BrowserContext, role = 'employee') {
  expect(process.env.BERI_LIVE_ISOLATED, 'Нужна собственная изолированная учебная БД').toBe('1');
  await context.request.get('/api/auth/csrf/');
  const csrf = (await context.cookies()).find(cookie => cookie.name === 'csrftoken')!.value;
  const response = await context.request.post('/api/auth/login/', {
    headers: {'X-CSRFToken': csrf, Origin: 'http://localhost:5173'},
    data: {phone: fixture!.users[role], password: fixture!.password},
  });
  expect(response.status()).toBe(200);
}

async function goodReview(page: Page) {
  await page.getByRole('radio', {name: 'Исправно', exact: true}).check();
  await page.getByRole('radio', {name: 'Полный комплект', exact: true}).check();
  await page.getByRole('button', {name: 'Проверить введённое'}).click();
}

async function confirm(page: Page) {
  let posts = 0;
  page.on('request', request => {if (request.url().endsWith('/return/') && request.method() === 'POST') posts++;});
  const responsePromise = page.waitForResponse(response => response.url().endsWith('/return/') && response.request().method() === 'POST');
  await page.getByRole('button', {name: 'Подтвердить возврат', exact: true}).evaluate(button => {
    const target = button as HTMLButtonElement;
    target.click(); target.click();
  });
  const response = await responsePromise;
  expect(response.status()).toBe(201);
  const result = await response.json();
  expect(result.status).toBe('completed');
  await expect(page.getByRole('heading', {name: 'Возврат оформлен'})).toBeVisible();
  expect(posts).toBe(1);
  return result;
}

test('real return: find own active rental, edit before confirm, return and reload', async ({page, context}) => {
  await login(context);
  const id = fixture!.rentals.healthy.id;
  await page.goto('/employee/rentals');
  await page.getByRole('row').filter({hasText: id}).getByRole('link', {name: 'Оформить возврат'}).click();
  await goodReview(page);
  await page.getByRole('button', {name: 'Исправить до подтверждения'}).click();
  await page.getByLabel('Комментарий к возврату').fill('Проверено при возврате');
  await page.getByRole('button', {name: 'Проверить введённое'}).click();
  await page.screenshot({path: 'test-results/employee-return-review-live.png', fullPage: true});
  const result = await confirm(page);
  expect(result.item_status).toBe('available');
  await page.reload();
  await expect(page.getByRole('heading', {name: 'Возврат оформлен'})).toBeVisible();
  await expect(page.getByText('Состояние вещи после возврата: Доступна для аренды')).toBeVisible();
  await expect(page.getByRole('button', {name: 'Исправить до подтверждения'})).toHaveCount(0);
  await page.screenshot({path: 'test-results/employee-return-live.png', fullPage: true});
  await page.getByRole('link', {name: 'Вернуться к активным арендам'}).click();
  await expect(page.getByRole('table')).toBeVisible();
  await expect(page.getByRole('row').filter({hasText: id})).toHaveCount(0);
});

test('real return: damage quarantines item', async ({page, context}) => {
  await login(context);
  await page.goto(`/employee/rentals/${fixture!.rentals.damage.id}`);
  await page.getByRole('radio', {name: 'Есть повреждение или неисправность'}).check();
  await page.getByRole('radio', {name: 'Полный комплект', exact: true}).check();
  await page.getByRole('button', {name: 'Добавить проблему состояния'}).click();
  await page.getByLabel('Описание проблемы').fill('Трещина корпуса при возврате');
  await page.getByRole('button', {name: 'Проверить введённое'}).click();
  const result = await confirm(page);
  expect(result.item_status).toBe('unavailable');
  expect(result.inspection.problems[0].problem_type).toBe('damage');
});

test('real return: component IDs and quantities are loaded from protected detail', async ({page, context}) => {
  await login(context);
  const id = fixture!.rentals.missing.id;
  const response = await context.request.get(`/api/employee/rentals/${id}/`);
  expect(response.status()).toBe(200);
  const detail = await response.json();
  const cable = detail.components.find((part: {name: string}) => part.name === 'Кабель');
  expect(cable).toBeTruthy();
  await page.goto(`/employee/rentals/${id}`);
  await page.getByRole('radio', {name: 'Исправно', exact: true}).check();
  await page.getByRole('radio', {name: 'Есть недостача', exact: true}).check();
  await page.getByRole('button', {name: 'Добавить недостающую комплектующую'}).click();
  await page.getByLabel('Комплектующая', {exact: true}).selectOption(String(cable.id));
  await page.getByLabel('Недостающее количество').fill(String(cable.quantity + 1));
  await page.getByLabel('Описание проблемы').fill('Нет кабеля');
  await page.getByRole('button', {name: 'Проверить введённое'}).click();
  await expect(page.getByRole('alert')).toContainText('превышает количество');
  await page.getByLabel('Недостающее количество').fill('1');
  await page.getByRole('button', {name: 'Проверить введённое'}).click();
  const result = await confirm(page);
  expect(result.item_status).toBe('unavailable');
  expect(result.inspection.problems[0].product_component_id).toBe(cable.id);
  expect(result.inspection.problems[0].missing_quantity).toBe(1);
});

test('real return: foreign point and missing read permissions are denied', async ({page, context, browser}) => {
  await login(context);
  const ownList = await context.request.get('/api/employee/rentals/');
  expect(ownList.status()).toBe(200);
  expect((await ownList.json()).some((rental: {id: string}) => rental.id === fixture!.rentals.foreign.id)).toBe(false);
  await page.goto(`/employee/rentals/${fixture!.rentals.foreign.id}`);
  await expect(page.getByRole('alert')).toContainText('Аренда не найдена');
  const restricted = await browser.newContext({baseURL: 'http://localhost:5173'});
  try {
    await login(restricted, 'restricted');
    const response = await restricted.request.get('/api/employee/rentals/');
    expect(response.status()).toBe(403);
  } finally {await restricted.close();}
  const customer = await browser.newContext({baseURL: 'http://localhost:5173'});
  try {
    await login(customer, 'customer');
    for (const suffix of ['', `${fixture!.rentals.foreign.id}/`]) {
      expect((await customer.request.get(`/api/employee/rentals/${suffix}`)).status()).toBe(403);
    }
    const customerPage = await customer.newPage();
    await customerPage.goto('/employee/rentals');
    await expect(customerPage.getByRole('heading', {name: 'Доступ только сотрудникам'})).toBeVisible();
  } finally {await customer.close();}
});

test('real return: another employee completes draft rental, 409 requires a GET', async ({page, context, browser}) => {
  await login(context);
  const id = fixture!.rentals.conflict.id;
  await page.goto(`/employee/rentals/${id}`);
  await goodReview(page);
  const colleague = await browser.newContext({baseURL: 'http://localhost:5173'});
  try {
    await login(colleague, 'colleague');
    const csrf = (await colleague.cookies()).find(cookie => cookie.name === 'csrftoken')!.value;
    const completed = await colleague.request.post(`/api/employee/rentals/${id}/return/`, {
      headers: {'X-CSRFToken': csrf, Origin: 'http://localhost:5173'},
      data: {condition_ok: true, completeness_ok: true, comment: 'Принял другой сотрудник', problems: []},
    });
    expect(completed.status()).toBe(201);
    await page.getByRole('button', {name: 'Подтвердить возврат', exact: true}).click();
    await expect(page.getByRole('alert')).toContainText('Состояние аренды изменилось');
    await expect(page.getByRole('heading', {name: 'Возврат оформлен'})).toHaveCount(0);
    await page.getByRole('button', {name: 'Обновить данные'}).click();
    await expect(page.getByRole('heading', {name: 'Возврат оформлен'})).toBeVisible();
  } finally {await colleague.close();}
});

test('hybrid return: real POST commits but intercepted response is lost', async ({page, context}) => {
  await login(context);
  await page.goto(`/employee/rentals/${fixture!.rentals.lost_response.id}`);
  let posts = 0;
  await page.route('**/return/', async route => {
    posts++;
    const response = await route.fetch();
    expect(response.status()).toBe(201);
    await route.abort();
  });
  await goodReview(page);
  await page.getByRole('button', {name: 'Подтвердить возврат', exact: true}).click();
  await expect(page.getByRole('alert')).toContainText('Результат возврата пока неизвестен');
  await expect(page.getByRole('heading', {name: 'Возврат оформлен'})).toHaveCount(0);
  await page.getByRole('button', {name: 'Обновить данные'}).click();
  await expect(page.getByRole('heading', {name: 'Возврат оформлен'})).toBeVisible();
  expect(posts).toBe(1);
});

test('real issuance regression: previous employee inspection and issue screen', async ({page, context}) => {
  await login(context);
  const bookingId = fixture!.rentals.s2_issue.booking_id;
  await page.goto(`/employee/reservations/${bookingId}`);
  await page.getByLabel('Комплектность проверена и соответствует').check();
  await page.getByLabel('Состояние проверено, проблем нет').check();
  await page.getByRole('button', {name: 'Сохранить положительный осмотр'}).click();
  await expect(page.getByText('Положительный осмотр текущего экземпляра сохранён.')).toBeVisible();
  await page.getByLabel('Подтверждаю фактическую передачу товара клиенту').check();
  await page.getByRole('button', {name: 'Подтвердить выдачу'}).click();
  await expect(page.getByRole('heading', {name: 'Аренда началась'})).toBeVisible();
});
