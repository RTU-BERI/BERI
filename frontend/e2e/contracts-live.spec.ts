import {expect, test} from '@playwright/test';
import {execFileSync} from 'node:child_process';
import {createHash, randomUUID} from 'node:crypto';
import {shot} from './contracts-fixtures';

// Opt-in real HTTP only. Synthetic address is prepared by the test operator with
// the existing server signer. This does NOT verify a live DaData interaction.
test('live AC-P6: real Django/PostgreSQL contract, pay, four PDFs, issue, extension, return, ownership', async ({page, context}) => {
  test.skip(process.env.BERI_AC_LIVE !== '1', 'Requires an explicitly isolated academic database and synthetic fixture.');
  test.setTimeout(120000);
  expect(process.env.BERI_LIVE_ISOLATED).toBe('1');
  const phone = process.env.BERI_AC_PHONE!; const password = process.env.BERI_AC_PASSWORD!;
  const employeePhone = process.env.BERI_AC_EMPLOYEE_PHONE!; const otherPhone = process.env.BERI_AC_OTHER_PHONE!;
  const product = Number(process.env.BERI_AC_PRODUCT); const point = Number(process.env.BERI_AC_POINT); const otherPoint = Number(process.env.BERI_AC_OTHER_POINT);
  expect(phone && password && employeePhone && otherPhone && process.env.BERI_AC_ADDRESS_TOKEN).toBeTruthy();
  const csrf = async () => (await context.cookies()).find(c => c.name === 'csrftoken')!.value;
  const post = async (url: string, data: unknown) => context.request.post(url, {data, headers: {'X-CSRFToken': await csrf()}});
  const login = async (number: string) => {
    await page.goto('/login');
    await expect(page.getByRole('heading', {name: /^(Вы вошли|Войти в БЕРИ)$/})).toBeVisible();
    if (await page.getByRole('button', {name: 'Выйти', exact: true}).count()) {await page.getByRole('button', {name: 'Выйти', exact: true}).click(); await expect(page.getByRole('heading', {name: 'Войти в БЕРИ'})).toBeVisible();}
    await page.getByLabel('Телефон', {exact: true}).fill(number); await page.getByLabel('Пароль', {exact: true}).fill(password);
    await page.getByRole('button', {name: 'Войти', exact: true}).click(); await expect(page.getByRole('heading', {name: 'Вы вошли'})).toBeVisible();
  };
  for (const url of ['/api/products/', `/api/products/${product}/`, '/api/pickup-points/', `/api/products/${product}/availability/`]) expect((await context.request.get(url)).status()).toBe(200);
  await login(phone); await page.goto('/catalog'); await shot(page, '20-live-catalog');
  await page.getByRole('link', {name: 'AC-P6 · Учебная дрель', exact: true}).click(); await page.getByLabel('Выберите пункт выдачи', {exact: true}).selectOption(String(point));
  await expect(page.getByText('Итого:', {exact: false})).toContainText('300,00'); await shot(page, '21-live-product-quote');
  await page.getByLabel('Выберите пункт выдачи', {exact: true}).selectOption(String(otherPoint)); await expect(page.getByText('Нет свободных экземпляров.', {exact: false})).toBeVisible();
  await page.getByLabel('Выберите пункт выдачи', {exact: true}).selectOption(String(point));
  const quote = await post('/api/contracts/quote/', {product_id: product, pickup_point_id: point, duration_days: 1}); expect(quote.status()).toBe(200);
  const input = {product_id: product, pickup_point_id: point, duration_days: 1, party_type: 'individual', party_input: {full_name: 'Учебный Клиент AC-P6', address_token: process.env.BERI_AC_ADDRESS_TOKEN}, creation_key: randomUUID(), expected_initial_amount: (await quote.json()).initial_amount};
  const created = await post('/api/contracts/', input); expect(created.status()).toBe(201); const contract = await created.json();
  const repeated = await post('/api/contracts/', input); expect(repeated.status()).toBe(200); expect((await repeated.json()).id).toBe(contract.id);
  await page.goto(`/my-contracts/${contract.id}`); await page.getByRole('button', {name: 'Оплатить договор тестовым методом'}).click();
  await expect(page.getByText('Оплачен, ожидает выдачи', {exact: true})).toBeVisible(); await shot(page, '22-live-paid-contract');
  const generate = () => execFileSync(process.env.BERI_AC_PYTHON!, [process.env.BERI_AC_MANAGE!, 'generate_contract_documents'], {encoding: 'utf8', windowsHide: true});
  generate(); await page.getByRole('button', {name: 'Обновить данные договора'}).click(); await expect(page.getByRole('button', {name: 'Скачать Договор аренды', exact: true})).toBeVisible();
  const firstDocuments = await (await context.request.get(`/api/contracts/${contract.id}/documents/`)).json(); expect(firstDocuments.documents).toHaveLength(2);
  const pdf = await context.request.get(firstDocuments.documents[0].download_url); expect(pdf.headers()['content-type']).toBe('application/pdf');
  const originalHash = createHash('sha256').update(await pdf.body()).digest('hex'); expect((await pdf.body()).subarray(0, 5).toString()).toBe('%PDF-');
  await login(employeePhone); await page.goto(`/employee/reservations/${contract.reservation_id}`);
  await page.getByLabel('Комплектность проверена и соответствует').check(); await page.getByLabel('Состояние проверено, проблем нет').check(); await page.getByRole('button', {name: 'Сохранить положительный осмотр'}).click();
  await expect(page.getByText('Положительный осмотр текущего экземпляра сохранён.')).toBeVisible();
  await page.getByLabel('Подтверждаю фактическую передачу товара клиенту').check(); await page.getByRole('button', {name: 'Подтвердить выдачу'}).click(); await expect(page.getByRole('heading', {name: 'Аренда началась', exact: true})).toBeVisible(); await shot(page, '23-live-issued');
  await login(phone); const active = await (await context.request.get(`/api/contracts/${contract.id}/`)).json(); expect(active.status).toBe('active');
  // Integration API check only: the website deliberately has no WEB extension action.
  const extension = await post(`/api/contracts/${contract.id}/extensions/`, {expected_current_end_at: active.current_end_at, idempotency_key: randomUUID()}); expect(extension.status()).toBe(200); expect((await extension.json()).status).toBe('succeeded');
  generate(); await page.goto(`/my-contracts/${contract.id}`); await expect(page.getByRole('button', {name: /^Скачать /})).toHaveCount(4); await shot(page, '24-live-four-pdfs-history');
  const allDocuments = await (await context.request.get(`/api/contracts/${contract.id}/documents/`)).json(); expect(allDocuments.documents).toHaveLength(4);
  const oldPdf = await context.request.get(firstDocuments.documents[0].download_url); expect(createHash('sha256').update(await oldPdf.body()).digest('hex')).toBe(originalHash);
  const bindings = await context.request.get('/api/telegram/binding/'); expect(bindings.status()).toBe(200);
  const unavailableLink = await post('/api/telegram/link-token/', {}); expect(unavailableLink.status()).toBe(503);
  expect((await post('/api/telegram/unlink/', {})).status()).toBe(200);
  expect((await context.request.post(`/api/contracts/${contract.id}/pay/`, {data: {idempotency_key: randomUUID()}})).status()).toBe(403);
  await login(employeePhone); await page.goto(`/employee/rentals/${active.rental_id}`);
  await page.getByRole('radio', {name: 'Исправно', exact: true}).check(); await page.getByRole('radio', {name: 'Полный комплект', exact: true}).check();
  await page.getByRole('button', {name: 'Проверить введённое'}).click(); await page.getByRole('button', {name: 'Подтвердить возврат', exact: true}).click(); await expect(page.getByRole('heading', {name: 'Возврат оформлен', exact: true})).toBeVisible(); await shot(page, '25-live-return');
  await login(phone); await page.goto(`/my-contracts/${contract.id}`); await expect(page.getByText('Завершён', {exact: true})).toBeVisible(); await expect(page.getByRole('button', {name: /^Оплатить/})).toHaveCount(0);
  const history = await (await context.request.get(`/api/contracts/${contract.id}/payments/`)).json(); expect(history).toHaveLength(2);
  const ended = await (await context.request.get(`/api/contracts/${contract.id}/`)).json(); expect(ended.total_paid_amount).toBe('600.00');
  const rental = await (await context.request.get(`/api/rentals/${active.rental_id}/`)).json(); expect(rental.final_amount).toBe('600.00'); expect(rental.payments).toHaveLength(0);
  await login(otherPhone); expect((await context.request.get(`/api/contracts/${contract.id}/`)).status()).toBe(404); expect((await context.request.get(firstDocuments.documents[0].download_url)).status()).toBe(404);
  await page.goto('/products/999999999'); await expect(page.getByRole('heading', {name: 'Товар не найден'})).toBeVisible(); await shot(page, '26-live-not-found');
});
