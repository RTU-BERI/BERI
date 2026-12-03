import {expect, test} from '@playwright/test';
import {customer, mockReservations, reservation} from './reservations-fixtures';
import {mockContracts, openCheckout} from './contracts-fixtures';
import {product} from './product-fixtures';

// AC-P6 replaces the ordinary booking entry. The legacy API/operation tests
// below keep the old contract covered without restoring that production entry.
test('mocked: anonymous login restores product and pickup into contract checkout', async ({page}) => {
  await mockContracts(page, undefined, {anonymous: true});
  await page.route('**/api/auth/login/', r => r.fulfill({json: {authenticated: true, user: customer}}));
  await page.goto('/products/1?pickup_point=11'); await page.getByRole('link', {name: 'Войти для оформления'}).click();
  await page.getByLabel('Телефон', {exact: true}).fill(customer.phone); await page.getByLabel('Пароль', {exact: true}).fill('Synthetic-password9!');
  await page.getByRole('button', {name: 'Войти', exact: true}).click(); await expect(page).toHaveURL(/\/products\/1\?pickup_point=11$/);
  await expect(page.getByText('Итого:', {exact: false})).toContainText('3012,00');
});
test('mocked: missing pickup and tariff cannot create; employee has no customer action', async ({page}) => {
  await mockContracts(page); await page.goto('/products/1');
  await expect(page.getByRole('button', {name: 'Создать договор', exact: true})).toHaveCount(0);
  await page.route('**/api/products/1/', r => r.fulfill({json: {...product, tariff: null}}));
  await page.goto('/products/1?pickup_point=11'); await expect(page.getByText('Оформление недоступно: нет действующего тарифа.')).toBeVisible();
  await page.route('**/api/auth/me/', r => r.fulfill({json: {authenticated: true, user: {...customer, account_type: 'employee'}}}));
  await page.reload(); await expect(page.getByRole('alert')).toContainText('только клиентам');
});
for (const state of ['active', 'cancelled', 'expired', 'fulfilled'] as const) test(`legacy API: creation replay preserves ${state}, numeric IDs and server dates`, async ({page}) => {
  await mockReservations(page); await page.goto('/login');
  await page.route('**/api/reservations/', r => {const input = r.request().postDataJSON(); expect(r.request().headers()['x-csrftoken']).toBe('synthetic-csrf'); return r.fulfill({status: 201, json: reservation({id: input.request_id, status: state})});});
  const result = await page.evaluate(async () => {const path='/src/features/reservations/api.ts'; const {createReservation}=await import(path); return (await createReservation({product_id:1,pickup_point_id:11,request_id:crypto.randomUUID()})).reservation;});
  expect(result.status).toBe(state); expect(typeof result.product_id).toBe('number'); expect(result.expires_at).toBeTruthy();
});
for (const detail of ['В этом пункте выдачи нет свободных экземпляров.', 'Экземпляр уже закреплён за другой бронью.', 'UUID запроса уже использован.', 'Срок бронирования истёк.']) test(`legacy API: safe conflict mapping ${detail}`, async ({page}) => {
  await mockReservations(page); await page.goto('/login'); await page.route('**/api/reservations/', r => r.fulfill({status:409,json:{detail}}));
  const message = await page.evaluate(async () => {const path='/src/features/reservations/api.ts'; const {createReservation,reservationError}=await import(path); try{await createReservation({product_id:1,pickup_point_id:11,request_id:crypto.randomUUID()});}catch(e){return reservationError(e);}});
  expect(message).toContain(detail.startsWith('В этом') || detail.startsWith('Экземпляр') ? 'уже забронирован' : detail);
});
for (const failure of ['network','server','invalid']) test(`legacy operations: ${failure} exact retry and double-submit deduplication`, async ({page}) => {
  await mockReservations(page); await page.goto('/login'); const inputs: unknown[]=[];
  await page.route('**/api/reservations/', r => {inputs.push(r.request().postDataJSON()); if(inputs.length===1)return failure==='network'?r.abort():r.fulfill({status:failure==='server'?503:201,json:{id:'broken'}}); return r.fulfill({status:201,json:reservation({id:r.request().postDataJSON().request_id})});});
  const result=await page.evaluate(async()=>{const path='/src/features/reservations/operations.ts'; const m=await import(path); const op=m.beginOperation('legacy-test',1,11); try{await m.sendOperation(op);}catch{} const a=m.sendOperation(op),b=m.sendOperation(op); const [x,y]=await Promise.all([a,b]); return {same:x.reservation.id===y.reservation.id,input:op.input};});
  expect(result.same).toBe(true); expect(inputs).toHaveLength(2); expect(inputs[1]).toEqual(inputs[0]);
});
test('legacy operations: route reuse retains target; clearing account forgets operation', async ({page}) => {
  await mockReservations(page); await page.goto('/login');
  const result=await page.evaluate(async()=>{const path='/src/features/reservations/operations.ts';const m=await import(path);const first=m.beginOperation('legacy-test',1,11);const second=m.beginOperation('legacy-test',2,22);const same=first===second;m.clearReservationOperations();return {same,remaining:!!m.getOperation('legacy-test')};});
  expect(result).toEqual({same:true,remaining:false});
});
test('mocked: keyboard checkout preserves button and pickup styles', async ({page}) => {
  await mockContracts(page); await openCheckout(page); await page.getByLabel('Выберите пункт выдачи', {exact:true}).focus(); await page.keyboard.press('Tab'); await expect(page.getByLabel('Срок аренды, дней')).toBeFocused();
  await expect(page.getByRole('button',{name:'Рассчитать стоимость снова'})).toHaveCSS('background-color','rgb(35, 76, 63)');
});
test('mocked: login ignores external return URL and keeps account page', async ({page}) => {
  await mockReservations(page,[],{anonymous:true}); await page.route('**/api/auth/login/',r=>r.fulfill({json:{authenticated:true,user:customer}}));
  await page.addInitScript(()=>{if(location.pathname==='/login')history.replaceState({usr:{returnTo:'https://example.com/'},key:'test',idx:0},'',location.href);});
  await page.goto('/login');await page.getByLabel('Телефон',{exact:true}).fill(customer.phone);await page.getByLabel('Пароль',{exact:true}).fill('Synthetic-password9!');await page.getByRole('button',{name:'Войти',exact:true}).click();await expect(page.getByRole('heading',{name:'Вы вошли'})).toBeVisible();await expect(page).toHaveURL('http://localhost:5173/login');
});
