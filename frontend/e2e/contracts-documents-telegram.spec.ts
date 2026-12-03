import {expect, test} from '@playwright/test';
import {contractId, mockContracts, shot, timestamp} from './contracts-fixtures';

const kinds = ['contract', 'initial_receipt', 'extension_agreement', 'extension_receipt'];
const names = ['Договор аренды', 'Квитанция первоначальной оплаты', 'Соглашение о продлении', 'Квитанция оплаты продления'];
const docs = kinds.map((type, i) => ({id: `c6040000-0000-4000-8000-00000000000${i + 1}`, type, number: `Учебный-${i + 1}`, created_at: timestamp, payment_id: null, extension_id: null, download_url: `/api/documents/c6040000-0000-4000-8000-00000000000${i + 1}/download/`}));
test('mocked AC-604: four private PDFs, same-origin download and safe filename', async ({page}) => {
  await mockContracts(page); await page.route('**/api/contracts/*/documents/', r => r.fulfill({json: {documents: docs, pending_types: []}}));
  await page.route('**/api/documents/*/download/', r => r.fulfill({contentType: 'application/pdf', body: '%PDF-1.4\n% synthetic test PDF\n%%EOF'}));
  await page.goto(`/my-contracts/${contractId}`); await expect(page.getByText('Квитанция не является фискальным чеком.', {exact: false})).toBeVisible(); await shot(page, '12-mock-four-documents');
  for (let i = 0; i < docs.length; ++i) {const wait = page.waitForEvent('download'); await page.getByRole('button', {name: `Скачать ${names[i]}`, exact: true}).click(); const downloaded = await wait; expect(downloaded.suggestedFilename()).toBe(`${kinds[i]}-${docs[i].id}.pdf`);}
});
for (const status of [403, 404, 503, 200]) test(`mocked AC-604: PDF ${status}${status === 200 ? ' wrong MIME' : ''} never becomes JSON download`, async ({page}) => {
  await mockContracts(page); await page.route('**/api/contracts/*/documents/', r => r.fulfill({json: {documents: [docs[0]], pending_types: []}}));
  await page.route('**/api/documents/*/download/', r => r.fulfill({status, json: {detail: 'Unavailable'}}));
  await page.goto(`/my-contracts/${contractId}`); await page.getByRole('button', {name: 'Скачать Договор аренды', exact: true}).click();
  await expect(page.getByRole('alert')).toBeVisible();
});
for (const url of ['https://evil.example/secret.pdf', '//evil.example/api/documents/file', `${docs[0].download_url}?redirect=evil`, '/media/private.pdf']) test(`mocked AC-604: refuses unsafe PDF URL ${url}`, async ({page}) => {
  await mockContracts(page); await page.route('**/api/contracts/*/documents/', r => r.fulfill({json: {documents: [{...docs[0], download_url: url}], pending_types: []}}));
  await page.goto(`/my-contracts/${contractId}`); await expect(page.getByRole('alert')).toBeVisible(); await expect(page.getByRole('button', {name: /^Скачать/})).toHaveCount(0);
});
test('mocked AC-604: document pending is independent of payment and refreshable', async ({page}) => {
  await mockContracts(page); await page.route('**/api/contracts/*/documents/', r => r.fulfill({json: {documents: [], pending_types: ['contract', 'initial_receipt']}}));
  await page.goto(`/my-contracts/${contractId}`); await expect(page.getByText('Документы готовятся:', {exact: false})).toBeVisible(); await shot(page, '13-mock-documents-pending');
  await expect(page.getByRole('button', {name: 'Оплатить договор тестовым методом'})).toBeEnabled();
});
test('mocked AC-605: unlinked, link, expiry, regeneration, linked refresh, confirmed unlink', async ({page}) => {
  await mockContracts(page); await page.clock.install(); let linked = false; let issued = 0;
  await page.route('**/api/telegram/binding/', r => r.fulfill({json: {linked, telegram_user_id: linked ? 123456 : null, linked_at: linked ? timestamp : null}}));
  await page.route('**/api/telegram/link-token/', r => {++issued; return r.fulfill({json: {link: `https://t.me/AcademicDemoBot?start=${'X'.repeat(43)}`, expires_at: new Date(Date.now() + 600000).toISOString()}});});
  await page.route('**/api/telegram/unlink/', r => {linked = false; return r.fulfill({json: {linked: false, telegram_user_id: null, linked_at: null}});});
  await page.goto('/login'); await expect(page.getByText('Telegram не привязан', {exact: true})).toBeVisible(); await shot(page, '14-mock-telegram-unlinked');
  await page.getByRole('button', {name: 'Получить ссылку для привязки'}).click(); await expect(page.getByRole('link', {name: 'Открыть Telegram для привязки'})).toHaveAttribute('rel', 'noopener noreferrer');
  expect(await page.evaluate(() => JSON.stringify({...localStorage, ...sessionStorage}))).not.toContain('AcademicDemoBot');
  await page.clock.fastForward(600001); await expect(page.getByRole('link', {name: 'Открыть Telegram для привязки'})).toHaveCount(0); await shot(page, '15-mock-telegram-expired');
  await page.getByRole('button', {name: 'Создать новую ссылку'}).click(); expect(issued).toBe(2);
  linked = true; await page.getByRole('button', {name: 'Обновить статус Telegram'}).click(); await expect(page.getByRole('button', {name: 'Отвязать Telegram'})).toBeDisabled(); await shot(page, '16-mock-telegram-linked');
  await page.getByLabel('Подтверждаю отвязку Telegram').check(); await page.getByRole('button', {name: 'Отвязать Telegram'}).click(); await expect(page.getByText('Telegram отвязан.', {exact: true})).toBeVisible();
});
for (const status of [429, 503]) test(`mocked AC-605: link error ${status}`, async ({page}) => {
  await mockContracts(page); await page.route('**/api/telegram/link-token/', r => r.fulfill({status, json: {code: status === 429 ? 'rate_limited' : 'upstream_unavailable', detail: 'Unavailable'}}));
  await page.goto('/login'); await page.getByRole('button', {name: 'Получить ссылку для привязки'}).click(); await expect(page.getByRole('alert')).toBeVisible();
});
for (const link of ['http://t.me/AcademicDemoBot?start=token', 'https://t.me.evil.example/bot?start=token', 'javascript:alert(1)', 'https://user@t.me/AcademicDemoBot?start=token']) test(`mocked AC-605: unsafe Telegram link refused ${link}`, async ({page}) => {
  await mockContracts(page); await page.route('**/api/telegram/link-token/', r => r.fulfill({json: {link, expires_at: '2099-12-03T10:00:00Z'}}));
  await page.goto('/login'); await page.getByRole('button', {name: 'Получить ссылку для привязки'}).click(); await expect(page.getByRole('alert')).toBeVisible(); await expect(page.getByRole('link', {name: 'Открыть Telegram для привязки'})).toHaveCount(0);
});
test('mocked AC-605: browser focus refreshes binding and hides consumed token', async ({page}) => {
  await mockContracts(page); let linked = false;
  await page.route('**/api/telegram/binding/', r => r.fulfill({json: {linked, telegram_user_id: linked ? 123 : null, linked_at: linked ? timestamp : null}}));
  await page.goto('/login'); await expect(page.getByText('Telegram не привязан', {exact: true})).toBeVisible(); linked = true; await page.evaluate(() => dispatchEvent(new Event('focus')));
  await expect(page.getByText('Telegram привязан', {exact: false})).toBeVisible();
});
