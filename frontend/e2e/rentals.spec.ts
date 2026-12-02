import {expect, test} from '@playwright/test';
import type {Page} from '@playwright/test';
import {customer} from './reservations-fixtures';
import {debt, debtId, mockDebts, settlement} from './rentals-fixtures';

const card = (page: Page) => page.getByRole('article', {name: `Долг ${debtId}`, exact: true});
const confirm = async (page: Page, repeat = false) => {
  await card(page).getByRole('button', {name: repeat ? 'Повторить запрос погашения' : 'Погасить полностью', exact: true}).click();
  await card(page).getByRole('button', {name: 'Подтвердить полное погашение', exact: true}).click();
};

test('own debts: distinct payment/debt states, precision, honest rental dependency and navigation', async ({page}) => {
  const rows = [debt({amount: '9999999999.99'}), ...(['pending', 'succeeded', null] as const).map((status, i) => debt({
    id: `20ac1849-631e-468f-8f9e-74a5423aa00${i + 2}`, rental_id: `30ac1849-631e-468f-8f9e-74a5423aa00${i + 2}`,
    payment_status: status, ...(status === 'succeeded' ? {status: 'paid', settled_at: '2026-12-01T08:10:01Z'} : {}),
  }))];
  await mockDebts(page, rows);
  const requests: string[] = [];
  page.on('request', request => {if (request.url().includes('/api/')) requests.push(request.url());});
  await page.goto('/catalog');
  await page.getByRole('navigation', {name: 'Основная навигация'}).getByRole('link', {name: 'Мои аренды', exact: true}).click();
  await expect(page.getByRole('heading', {name: 'Мои аренды', exact: true})).toBeVisible();
  await expect(page.getByRole('article')).toHaveCount(4);
  await expect(card(page)).toContainText('9\u00a0999\u00a0999\u00a0999,99 ₽');
  await expect(page.getByRole('heading', {name: 'У вас пока нет аренд'})).toBeVisible();
  await expect(page.getByText(/Ожидается результат тестовой оплаты/)).toBeVisible();
  await expect(page.getByText('Тестовая оплата подтверждена сервером.')).toBeVisible();
  await expect(page.getByText('Сведения о результате оплаты недоступны.')).toBeVisible();
  await expect(page.getByRole('button', {name: 'Погасить полностью', exact: true})).toHaveCount(1);
  expect(requests.some(url => /api\/(?:employee|payments)\//.test(url))).toBe(false);
  await page.screenshot({path: 'test-results/rentals-desktop.png', fullPage: true});
});

test('loading, empty list, error and explicit retry', async ({page}) => {
  await mockDebts(page);
  let release!: () => void;
  const delayed = new Promise<void>(resolve => {release = resolve;});
  await page.route('**/api/debts/', async route => {await delayed; await route.fulfill({status: 500, json: {detail: 'sensitive adapter error'}});});
  await page.goto('/my-rentals');
  await expect(page.getByText('Загрузка долгов…')).toBeVisible();
  release();
  await expect(page.getByRole('alert')).toContainText('Не удалось обновить');
  await expect(page.locator('body')).not.toContainText('sensitive adapter error');
  await page.route('**/api/debts/', route => route.fulfill({json: []}));
  await page.getByRole('button', {name: 'Обновить список долгов'}).click();
  await expect(page.getByText(/Долгов нет/)).toBeVisible();
  await expect(page.getByRole('heading', {name: 'У вас пока нет аренд'})).toBeVisible();
});

for (const [label, invalid] of [
  ['number amount', [debt({amount: 125.5 as unknown as string})]],
  ['missing amount', [debt({amount: null as unknown as string})]],
  ['unknown status', [debt({payment_status: 'other' as never})]],
  ['duplicate debt', [debt(), debt()]],
  ['inconsistent dates', [debt({status: 'paid', settled_at: null})]],
  ['pagination without contract', {results: [debt()]}],
] as const) test(`reject invalid contract: ${label}`, async ({page}) => {
  await mockDebts(page);
  await page.route('**/api/debts/', route => route.fulfill({json: invalid}));
  await page.goto('/my-rentals');
  await expect(page.getByRole('alert')).toContainText('Не удалось прочитать');
  await expect(page.getByRole('article')).toHaveCount(0);
});

test('anonymous login returns to rentals; employee cannot request debts', async ({page}) => {
  await mockDebts(page, [], {anonymous: true});
  let reads = 0;
  page.on('request', request => {if (request.url().endsWith('/api/debts/')) reads++;});
  await page.route('**/api/auth/login/', route => route.fulfill({json: {authenticated: true, user: customer}}));
  await page.goto('/my-rentals');
  await page.getByRole('link', {name: 'Войти в аккаунт'}).click();
  await page.getByLabel('Телефон', {exact: true}).fill(customer.phone);
  await page.getByLabel('Пароль', {exact: true}).fill('synthetic-password');
  await page.getByRole('button', {name: 'Войти', exact: true}).click();
  await expect(page).toHaveURL(/\/my-rentals$/);
  await expect(page.getByText(/Долгов нет/)).toBeVisible();
  expect(reads).toBe(1);
  await page.route('**/api/auth/me/', route => route.fulfill({json: {authenticated: true, user: {...customer, account_type: 'employee'}}}));
  await page.reload();
  await expect(page.getByRole('alert')).toContainText('Раздел доступен только клиентам');
  expect(reads).toBe(1);
});

for (const status of ['pending', 'succeeded', 'failed'] as const) test(`settlement ${status}: single POST, confirmation, server refresh`, async ({page}) => {
  const rows = [debt()];
  await mockDebts(page, rows);
  let posts = 0;
  let release!: () => void;
  const delayed = new Promise<void>(resolve => {release = resolve;});
  await page.route(`**/api/debts/${debtId}/settle/`, async route => {
    posts++;
    expect(Object.keys(route.request().postDataJSON())).toEqual(['idempotency_key']);
    expect(route.request().headers()['x-csrftoken']).toBeTruthy();
    await delayed;
    rows[0] = debt({payment_status: status, ...(status === 'succeeded' ? {status: 'paid', settled_at: '2026-12-01T08:10:01Z'} : {})});
    await route.fulfill({status: status === 'pending' ? 202 : 200, json: settlement(rows[0], status)});
  });
  await page.goto('/my-rentals');
  await card(page).getByRole('button', {name: 'Погасить полностью', exact: true}).click();
  await expect(page.getByRole('button', {name: 'Не оплачивать', exact: true})).toBeFocused();
  const submit = page.getByRole('button', {name: 'Подтвердить полное погашение', exact: true});
  await submit.evaluate(button => {(button as HTMLButtonElement).click(); (button as HTMLButtonElement).click();});
  await expect(page.getByRole('button', {name: 'Обновить список долгов'})).toBeDisabled();
  await expect(page.getByText('Тестовая оплата подтверждена сервером.')).toHaveCount(0);
  release();
  await expect(card(page)).toContainText('Состояние долга проверено по данным сервера.');
  expect(posts).toBe(1);
  await expect(card(page).getByRole('button', {name: 'Погасить полностью', exact: true})).toHaveCount(status === 'failed' ? 1 : 0);
  await expect(card(page)).toContainText(status === 'pending' ? 'Ожидается результат' : status === 'succeeded' ? 'Погашен' : 'Открыт');
});

test('lost response: reconcile first, same key across navigation; new key only after definitive failed', async ({page}) => {
  await mockDebts(page, [debt()]);
  const keys: string[] = [];
  await page.route(`**/api/debts/${debtId}/settle/`, route => {
    keys.push(route.request().postDataJSON().idempotency_key);
    return keys.length === 1 ? route.abort() : route.fulfill({json: settlement(debt(), 'failed')});
  });
  await page.goto('/my-rentals'); await confirm(page);
  await expect(card(page)).toContainText('Исход предыдущего запроса неизвестен.');
  await page.getByRole('navigation', {name: 'Основная навигация'}).getByRole('link', {name: 'Каталог', exact: true}).click();
  await page.getByRole('navigation', {name: 'Основная навигация'}).getByRole('link', {name: 'Мои аренды', exact: true}).click();
  await confirm(page, true);
  await expect(card(page).getByRole('button', {name: 'Погасить полностью', exact: true})).toBeVisible();
  await confirm(page);
  await expect(card(page).getByRole('button', {name: 'Погасить полностью', exact: true})).toBeVisible();
  expect(keys).toHaveLength(3); expect(keys[1]).toBe(keys[0]); expect(keys[2]).not.toBe(keys[0]);
});

test('unknown response with server pending: no resend, GET reveals late success', async ({page}) => {
  const rows = [debt()]; await mockDebts(page, rows);
  let posts = 0;
  await page.route(`**/api/debts/${debtId}/settle/`, route => {
    posts++; rows[0] = debt({payment_status: 'pending'}); return route.abort();
  });
  await page.goto('/my-rentals'); await confirm(page);
  await expect(card(page)).toContainText('Ожидается результат');
  await expect(card(page).getByRole('button', {name: /Погасить полностью|Повторить запрос/})).toHaveCount(0);
  rows[0] = debt({payment_status: 'succeeded', status: 'paid', settled_at: '2026-12-01T08:10:01Z'});
  await card(page).getByRole('button', {name: 'Проверить состояние долга'}).click();
  await expect(card(page)).toContainText('Погашен'); expect(posts).toBe(1);
});

test('failed reconciliation blocks repayment even after validated POST', async ({page}) => {
  await mockDebts(page, [debt()]);
  await page.route(`**/api/debts/${debtId}/settle/`, route => route.fulfill({json: settlement(debt(), 'failed')}));
  await page.route(`**/api/debts/${debtId}/`, route => route.fulfill({status: 500, json: {detail: 'token secret'}}));
  await page.goto('/my-rentals'); await confirm(page);
  await expect(card(page).getByRole('alert')).toBeVisible();
  await expect(card(page).getByRole('button', {name: 'Погасить полностью', exact: true})).toHaveCount(0);
  await expect(card(page)).not.toContainText('token secret');
});

test('malformed settlement is unknown; historical failed replay cannot reopen a paid debt', async ({page}) => {
  const rows = [debt()]; await mockDebts(page, rows);
  let posts = 0;
  await page.route(`**/api/debts/${debtId}/settle/`, route => {
    posts++;
    if (posts === 1) return route.fulfill({json: {debt: rows[0], payment: {status: 'succeeded', external_id: 'sensitive'}}});
    rows[0] = debt({status: 'paid', payment_status: 'succeeded', settled_at: '2026-12-01T08:10:01Z'});
    return route.fulfill({json: settlement(rows[0], 'failed')});
  });
  await page.goto('/my-rentals'); await confirm(page);
  await expect(card(page)).toContainText('Исход предыдущего запроса неизвестен.');
  await expect(card(page)).not.toContainText('Тестовая оплата подтверждена');
  await confirm(page, true);
  await expect(card(page)).toContainText('Погашен');
  await expect(card(page)).toContainText('Тестовая оплата подтверждена сервером.');
  await expect(card(page).getByRole('button', {name: 'Погасить полностью', exact: true})).toHaveCount(0);
  await expect(card(page)).not.toContainText('sensitive');
});

test('in-flight operation survives route changes and stale GET cannot unlock a second send', async ({page}) => {
  await mockDebts(page, [debt()]);
  let release!: () => void; const delayed = new Promise<void>(resolve => {release = resolve;});
  let posts = 0;
  await page.route(`**/api/debts/${debtId}/settle/`, async route => {posts++; await delayed; await route.fulfill({json: settlement(debt(), 'failed')});});
  await page.goto('/my-rentals'); await confirm(page);
  await page.getByRole('navigation').getByRole('link', {name: 'Каталог', exact: true}).click();
  await page.getByRole('navigation').getByRole('link', {name: 'Мои аренды', exact: true}).click();
  await card(page).getByRole('button', {name: 'Проверить состояние долга'}).click();
  await expect(card(page).getByRole('button', {name: 'Погасить полностью', exact: true})).toHaveCount(0);
  release();
  expect(posts).toBe(1);
});

test('pending becomes a definitive failed only after GET, then user may confirm a new attempt', async ({page}) => {
  const rows = [debt()]; await mockDebts(page, rows);
  await page.route(`**/api/debts/${debtId}/settle/`, route => {
    rows[0] = debt({payment_status: 'pending'}); return route.fulfill({status: 202, json: settlement(rows[0], 'pending')});
  });
  await page.goto('/my-rentals'); await confirm(page);
  await expect(card(page)).toContainText('Ожидается результат');
  rows[0] = debt();
  await card(page).getByRole('button', {name: 'Проверить состояние долга'}).click();
  await expect(card(page).getByRole('button', {name: 'Погасить полностью', exact: true})).toBeVisible();
});

test('403 preserves session; expired session clears private list', async ({page}) => {
  await mockDebts(page, [debt()]);
  await page.route('**/api/debts/', route => route.fulfill({status: 403, json: {detail: 'forbidden'}}));
  await page.goto('/my-rentals');
  await expect(page.getByRole('alert')).toContainText('Доступ не подтверждён');
  await expect(page.getByRole('navigation').getByRole('link', {name: 'Мой аккаунт'})).toBeVisible();
  await page.route('**/api/auth/me/', route => route.fulfill({json: {authenticated: false, user: null}}));
  await page.getByRole('button', {name: 'Обновить список долгов'}).click();
  await expect(page.getByRole('link', {name: 'Войти в аккаунт'})).toBeVisible();
  await expect(page.getByRole('article')).toHaveCount(0);
});

test('late private list after account change cannot replace the new account', async ({page}) => {
  await mockDebts(page);
  let release!: () => void; const delayed = new Promise<void>(resolve => {release = resolve;});
  let reads = 0;
  await page.route('**/api/debts/', async route => {
    if (++reads === 1) {await delayed; await route.fulfill({json: [debt()]});}
    else await route.fulfill({json: []});
  });
  await page.goto('/my-rentals'); await expect(page.getByText('Загрузка долгов…')).toBeVisible();
  await page.route('**/api/auth/me/', route => route.fulfill({json: {authenticated: true, user: {...customer, id: 'another-account'}}}));
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect(page.getByText(/Долгов нет/)).toBeVisible();
  release();
  await expect(page.getByRole('article')).toHaveCount(0);
});

test('logout during payment hides late response and clears operation context', async ({page}) => {
  await mockDebts(page, [debt()]);
  let release!: () => void; const delayed = new Promise<void>(resolve => {release = resolve;});
  await page.route(`**/api/debts/${debtId}/settle/`, async route => {await delayed; await route.fulfill({json: settlement(debt(), 'failed')});});
  await page.route('**/api/auth/logout/', route => route.fulfill({status: 204}));
  await page.goto('/my-rentals'); await confirm(page);
  await page.getByRole('navigation').getByRole('link', {name: 'Мой аккаунт'}).click();
  await page.getByRole('button', {name: 'Выйти', exact: true}).click();
  release();
  await page.route('**/api/auth/me/', route => route.fulfill({json: {authenticated: false, user: null}}));
  await page.goto('/my-rentals');
  await expect(page.getByRole('link', {name: 'Войти в аккаунт'})).toBeVisible();
  await expect(page.getByRole('article')).toHaveCount(0);
});

test('keyboard confirmation and existing shared CSS remain consistent', async ({page}) => {
  await mockDebts(page, [debt()]);
  await page.goto('/catalog');
  const styles = () => page.evaluate(() => [document.querySelector('header')!, document.querySelector('footer')!, document.querySelector('.brand')!]
    .map(node => {const css = getComputedStyle(node); return [css.color, css.backgroundColor, css.fontFamily, css.fontSize, css.height];}));
  const before = await styles();
  const link = page.getByRole('navigation').getByRole('link', {name: 'Мои аренды', exact: true});
  await link.focus(); await page.keyboard.press('Enter');
  const pay = card(page).getByRole('button', {name: 'Погасить полностью', exact: true});
  await pay.focus(); await page.keyboard.press('Enter');
  const safe = page.getByRole('button', {name: 'Не оплачивать', exact: true});
  await expect(safe).toBeFocused();
  await page.keyboard.press('Tab'); await expect(page.getByRole('button', {name: 'Подтвердить полное погашение'})).toBeFocused();
  await page.keyboard.press('Shift+Tab'); await page.keyboard.press('Enter'); await expect(pay).toBeFocused();
  expect(await styles()).toEqual(before);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});
