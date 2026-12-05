import {expect, test} from '@playwright/test';
import {readFileSync} from 'node:fs';
import type {BrowserContext} from '@playwright/test';

type Credentials = {accounts: Record<string,{phone:string;password:string}>;scenarios:Record<string,string>};
const path=process.env.BERI_DEMO_CREDENTIALS;
const fixture:Credentials|null=path?JSON.parse(readFileSync(path,'utf8')):null;
test.skip(process.env.BERI_DEMO_LIVE!=='1'||!fixture,'Requires seeded isolated academic DB and private operator credentials.');
async function login(context:BrowserContext,role:string){
  expect(process.env.BERI_LIVE_ISOLATED).toBe('1');
  await context.request.get('/api/auth/csrf/');
  const csrf=(await context.cookies()).find(c=>c.name==='csrftoken')!.value;
  const response=await context.request.post('/api/auth/login/',{data:{phone:fixture!.accounts[role].phone,password:fixture!.accounts[role].password},headers:{'X-CSRFToken':csrf,Origin:'http://localhost:5173'}});
  expect(response.status()).toBe(200);
}

test('live demo: all30 local images, six categories and physical stock',async({page,request})=>{
  const rows=await(await request.get('/api/products/')).json();
  const demo=rows.filter((r:{image_url?:string})=>r.image_url?.startsWith('/demo-products/'));
  expect(demo).toHaveLength(30);expect(new Set(demo.map((r:{image_url:string})=>r.image_url)).size).toBe(30);
  await page.goto('/catalog');
  await expect.poll(()=>page.locator('img[src^="/demo-products/"]').evaluateAll(images=>images.filter(i=>(i as HTMLImageElement).complete&&(i as HTMLImageElement).naturalWidth>0).length)).toBe(30);
  for(let id=8801000;id<8801006;id++){
    await page.getByLabel('Категория',{exact:true}).selectOption(String(id));await expect(page.getByRole('article')).toHaveCount(5);
  }
  await page.getByRole('button',{name:'Сбросить'}).click();
  await page.locator('article a[href="/products/8802000"]').click();
  await expect(page.getByRole('heading',{name:'Ноутбук 14″ для работы',exact:true})).toBeVisible();
  await page.getByLabel('Выберите пункт выдачи',{exact:true}).selectOption('8803000');
  await expect(page.getByText(/Свободных экземпляров:/)).toBeVisible();
  const stock=await(await request.get('/api/products/8802028/availability/')).json();
  expect(stock.pickup_points.every((p:{available_count:number})=>p.available_count===0)).toBe(true);
});

test('live demo: own history, private PDFs and foreign-owner refusal',async({page,context,browser})=>{
  await login(context,'customer-1');await page.goto('/my-contracts');
  const list=await(await context.request.get('/api/contracts/')).json();
  for(const label of ['await-pay','paid-ready','telegram-live','telegram-reserve','completed-01','cancelled-1'])
    expect(list.some((r:{id:string})=>r.id===fixture!.scenarios[label])).toBe(true);
  // Only read reserve readiness. Never extend/pay/return the teacher's reserve in automation.
  const reserve=await(await context.request.get(`/api/contracts/${fixture!.scenarios['telegram-reserve']}/`)).json();
  expect(reserve.status).toBe('active');expect(reserve.can_extend).toBe(true);
  const completed=fixture!.scenarios['completed-01'];await page.goto(`/my-contracts/${completed}`);
  await expect(page.getByRole('button',{name:/^Скачать /})).toHaveCount(4);
  const documents=await(await context.request.get(`/api/contracts/${completed}/documents/`)).json();
  for(const document of documents.documents){
    const response=await context.request.get(document.download_url);
    expect(response.status()).toBe(200);expect(response.headers()['content-type']).toBe('application/pdf');
    expect((await response.body()).subarray(0,5).toString()).toBe('%PDF-');
  }
  const other=await browser.newContext({baseURL:'http://localhost:5173'});
  try{await login(other,'customer-2');expect((await other.request.get(`/api/contracts/${completed}/`)).status()).toBe(404);
    expect((await other.request.get(documents.documents[0].download_url)).status()).toBe(404);
  }finally{await other.close();}
});

test('live demo: actual Admin is read-only and employee remains in own point',async({page,context,browser})=>{
  await page.goto('http://localhost:8000/admin/login/');
  await page.locator('#id_username').fill(fixture!.accounts.administrator.phone);
  await page.locator('#id_password').fill(fixture!.accounts.administrator.password);
  await page.locator('input[type="submit"]').click();await expect(page).toHaveURL('http://localhost:8000/admin/');
  for(const model of ['contracts/rentalcontract','contract_payments/contractpayment','documents/rentaldocument','inventory/productitem','rentals/rental'])
    expect((await context.request.get(`http://localhost:8000/admin/${model}/`)).status()).toBe(200);
  const csrf=(await context.cookies()).find(c=>c.name==='csrftoken')!.value;
  expect((await context.request.post('http://localhost:8000/admin/contracts/rentalcontract/',{data:{action:'delete_selected'},headers:{'X-CSRFToken':csrf,Origin:'http://localhost:8000'}})).status()).toBe(403);
  const own=await browser.newContext({baseURL:'http://localhost:5173'});
  const foreign=await browser.newContext({baseURL:'http://localhost:5173'});
  const customer=await browser.newContext({baseURL:'http://localhost:5173'});
  try{
    await login(own,'employee-1');await login(foreign,'employee-3');await login(customer,'customer-1');
    const contract=await(await customer.request.get(`/api/contracts/${fixture!.scenarios['paid-ready']}/`)).json();
    const url=`/api/employee/reservations/${contract.reservation_id}/inspections/`;
    expect((await own.request.get(url)).status()).toBe(200);expect([403,404]).toContain((await foreign.request.get(url)).status());
    expect([403,404]).toContain((await own.request.get(`/api/contracts/${contract.id}/`)).status());
  }finally{await own.close();await foreign.close();await customer.close();}
});
