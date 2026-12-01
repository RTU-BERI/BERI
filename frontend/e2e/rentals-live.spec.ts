import {readFileSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {expect, test} from '@playwright/test';
import type {BrowserContext, Page} from '@playwright/test';

type Fixture = {password: string; users: Record<string, string>; rentals: Record<string, {id: string; debt_id: string}>};
const fixturePath = process.env.BERI_RENTALS_LIVE_FIXTURE;
const fixture: Fixture | null = fixturePath ? JSON.parse(readFileSync(fixturePath, 'utf8')) : null;
test.skip(!fixture, 'Requires a NEW private S3-P6 PostgreSQL and synthetic manifest outside Git.');

async function login(context: BrowserContext, role = 'customer') {
  expect(process.env.BERI_LIVE_ISOLATED).toBe('1');
  await context.request.get('/api/auth/csrf/');
  const token = (await context.cookies()).find(cookie => cookie.name === 'csrftoken')!.value;
  const response = await context.request.post('/api/auth/login/', {data: {phone: fixture!.users[role], password: fixture!.password},
    headers: {'X-CSRFToken': token, Origin: 'http://localhost:5173'}});
  expect(response.status()).toBe(200);
}
async function browserLogin(page: Page) {
  await page.goto('/my-rentals');
  await page.getByRole('link', {name: 'Войти в аккаунт'}).click();
  await page.getByLabel('Телефон', {exact: true}).fill(fixture!.users.customer);
  await page.getByLabel('Пароль', {exact: true}).fill(fixture!.password);
  await page.getByRole('button', {name: 'Войти', exact: true}).click();
  await expect(page).toHaveURL(/\/my-rentals$/);
}

test('real Django/PostgreSQL: login, own debts, pending, full sandbox payment, reload and no double send', async ({page, context}) => {
  await browserLogin(page);
  const debts = await (await context.request.get('/api/debts/')).json();
  expect(debts.some((row: {id: string}) => row.id === fixture!.rentals.foreign.debt_id)).toBe(false);
  const paid = page.getByRole('article', {name: `Долг ${fixture!.rentals.pay.debt_id}`, exact: true});
  const pending = page.getByRole('article', {name: `Долг ${fixture!.rentals.pending.debt_id}`, exact: true});
  await expect(pending).toContainText('Ожидается результат');
  await expect(pending.getByRole('button', {name: 'Погасить полностью', exact: true})).toHaveCount(0);
  await paid.getByRole('button', {name: 'Погасить полностью', exact: true}).click();
  await expect(paid.getByRole('button', {name: 'Не оплачивать', exact: true})).toBeFocused();
  await page.screenshot({path: 'test-results/rentals-live-confirm.png', fullPage: true});
  let posts = 0;
  page.on('request', request => {if (request.url().endsWith(`/debts/${fixture!.rentals.pay.debt_id}/settle/`)) posts++;});
  await paid.getByRole('button', {name: 'Подтвердить полное погашение'}).evaluate(button => {
    (button as HTMLButtonElement).click(); (button as HTMLButtonElement).click();
  });
  await expect(paid).toContainText('Тестовая оплата подтверждена сервером.');
  await expect(paid).toContainText('Состояние долга проверено');
  expect(posts).toBe(1);
  const saved = await (await context.request.get(`/api/debts/${fixture!.rentals.pay.debt_id}/`)).json();
  expect(saved.status).toBe('paid'); expect(saved.payment_status).toBe('succeeded');
  await page.reload();
  await expect(paid).toContainText('Погашен');
  await page.screenshot({path: 'test-results/rentals-live-desktop.png', fullPage: true});
});

test('real HTTP: ownership, anonymous/employee, CSRF, exact keys, pending replay and concurrent settlement', async ({browser}) => {
  const owner = await browser.newContext({baseURL: 'http://localhost:5173'});
  const other = await browser.newContext({baseURL: 'http://localhost:5173'});
  const staff = await browser.newContext({baseURL: 'http://localhost:5173'});
  const anonymous = await browser.newContext({baseURL: 'http://localhost:5173'});
  try {
    await login(owner); await login(other, 'foreign'); await login(staff, 'employee');
    const ownId = fixture!.rentals.concurrent.debt_id;
    const token = (await owner.cookies()).find(cookie => cookie.name === 'csrftoken')!.value;
    const headers = {'X-CSRFToken': token, Origin: 'http://localhost:5173'};
    expect((await anonymous.request.get('/api/debts/')).status()).toBe(403);
    expect((await staff.request.get('/api/debts/')).status()).toBe(403);
    expect((await other.request.get(`/api/debts/${ownId}/`)).status()).toBe(404);
    expect((await other.request.get(`/api/employee/rentals/${fixture!.rentals.concurrent.id}/`)).status()).toBe(403);
    expect((await owner.request.get(`/api/rentals/${fixture!.rentals.foreign.id}/`)).status()).toBe(404);
    expect((await staff.request.get('/api/rentals/')).status()).toBe(403);
    expect((await owner.request.post(`/api/debts/${ownId}/settle/`, {data: {idempotency_key: 'no-csrf'}})).status()).toBe(403);
    const otherToken = (await other.cookies()).find(cookie => cookie.name === 'csrftoken')!.value;
    expect((await other.request.post(`/api/debts/${ownId}/settle/`, {data: {idempotency_key: 'foreign'},
      headers: {'X-CSRFToken': otherToken, Origin: 'http://localhost:5173'}})).status()).toBe(404);
    expect((await owner.request.post(`/api/debts/${ownId}/settle/`, {data: {idempotency_key: 'amount', amount: '1.00'}, headers})).status()).toBe(400);
    const pendingId = fixture!.rentals.pending.debt_id;
    const pending = await owner.request.post(`/api/debts/${pendingId}/settle/`, {data: {idempotency_key: 's3p6-settle-pending'}, headers});
    expect(pending.status()).toBe(202); expect((await pending.json()).payment.status).toBe('pending');
    expect((await owner.request.post(`/api/debts/${pendingId}/settle/`, {data: {idempotency_key: 'new-while-pending'}, headers})).status()).toBe(409);
    const send = () => owner.request.post(`/api/debts/${ownId}/settle/`, {data: {idempotency_key: 's3p6-concurrent-key'}, headers});
    const replies = await Promise.all([send(), send()]);
    expect(replies.every(reply => [200, 202].includes(reply.status()))).toBe(true);
    const replay = await send(); const result = await replay.json();
    expect(replay.status()).toBe(200); expect(result.debt.status).toBe('paid');
    const successfulIds = await Promise.all(replies.map(async reply => (await reply.json()).payment.id));
    expect(new Set([...successfulIds, result.payment.id]).size).toBe(1);
    const serialized = JSON.stringify(result);
    for (const forbidden of ['external_id', 'failure_message', 'idempotency_key', 'payment_method']) expect(serialized).not.toContain(forbidden);
  } finally {await Promise.all([owner.close(), other.close(), staff.close(), anonymous.close()]);}
});

test('real lifecycle: own active rental, employee UI return, server cost, initial sandbox decline, debt and full settlement', async ({page, context, browser}) => {
  test.skip(!process.env.BERI_LIVE_PYTHON, 'Requires the configured Python runtime for the trusted synthetic initial-payment setup.');
  await browserLogin(page);
  const rentalId = fixture!.rentals.active.id;
  const ownRental = page.getByRole('article', {name: `Аренда ${rentalId}`, exact: true});
  await expect(ownRental).toContainText('Статус аренды: Активна');
  const employee = await browser.newContext({baseURL: 'http://localhost:5173'});
  let finalAmount: string;
  try {
    await login(employee, 'employee');
    const desk = await employee.newPage();
    await desk.goto(`/employee/rentals/${rentalId}`);
    await desk.getByRole('radio', {name: 'Исправно', exact: true}).check();
    await desk.getByRole('radio', {name: 'Полный комплект', exact: true}).check();
    await desk.getByRole('button', {name: 'Проверить введённое'}).click();
    const reply = desk.waitForResponse(response => response.url().endsWith(`/rentals/${rentalId}/return/`) && response.request().method() === 'POST');
    await desk.getByRole('button', {name: 'Подтвердить возврат', exact: true}).click();
    const returned = await reply;
    expect(returned.status()).toBe(201);
    const result = await returned.json(); finalAmount = result.final_amount;
    expect(result.status).toBe('completed'); expect(typeof finalAmount).toBe('string');
  } finally {await employee.close();}
  // Return intentionally has no initial-payment HTTP side effect. Exercise its
  // existing trusted service as synthetic setup, never fabricate a Django reply.
  execFileSync(process.env.BERI_LIVE_PYTHON!, ['manage.py', 'shell', '-c',
    "exec(open('../frontend/e2e/rentals_live_decline.py', encoding='utf-8').read())"],
    {cwd: fileURLToPath(new URL('../../backend', import.meta.url)), env: process.env, timeout: 20000, encoding: 'utf8'});
  await page.getByRole('button', {name: 'Обновить аренды', exact: true}).click();
  await expect(ownRental).toContainText('Статус аренды: Завершена');
  await expect(ownRental).toContainText('Тестовая оплата отклонена');
  const serverRental = await (await context.request.get(`/api/rentals/${rentalId}/`)).json();
  expect(serverRental.final_amount).toBe(finalAmount!);
  expect(serverRental.hourly_rate_applied).toBe('125.50');
  expect(serverRental.debt.status).toBe('open');
  await page.getByRole('button', {name: 'Обновить список долгов'}).click();
  const debtCard = page.getByRole('article', {name: `Долг ${serverRental.debt.id}`, exact: true});
  await debtCard.getByRole('button', {name: 'Погасить полностью', exact: true}).click();
  await page.screenshot({path: 'test-results/rentals-live-confirm.png', fullPage: true});
  await debtCard.getByRole('button', {name: 'Подтвердить полное погашение'}).click();
  await expect(debtCard).toContainText('Погашен');
  await expect(ownRental).toContainText('Тестовая оплата подтверждена сервером.');
  await expect(ownRental).toContainText('Долг: Погашен');
  const after = await (await context.request.get(`/api/rentals/${rentalId}/`)).json();
  expect(after.status).toBe('completed'); expect(after.final_amount).toBe(finalAmount!);
  expect(after.payments.map((p: {status: string}) => p.status)).toEqual(['failed', 'succeeded']);
  await page.screenshot({path: 'test-results/rental-history-live-desktop.png', fullPage: true});
});
