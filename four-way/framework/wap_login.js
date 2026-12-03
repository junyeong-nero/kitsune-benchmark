// UI login for Aside's REPL (no cookie or CDP access). Port of webarena-pro-core autologin flows.
// The runner prepends `const SITE, BASE, CRED;` and attaches `page` to the tab.
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(check, ms = 20000) {
  for (const end = Date.now() + ms; Date.now() < end; await wait(250)) if (await check()) return;
  throw new Error(`login check timed out for ${SITE}`);
}
const path = async () => new URL(await page.url()).pathname;
const authOk = () => page.evaluate(async () => (await fetch('/api/auth/check', { credentials: 'include' })).ok);
// [login page, first form field, fill+submit, logged-in check]
const FLOWS = {
  'flight-search': [BASE, () => page.getByPlaceholder('Passkey'), async () => {
    await page.getByPlaceholder('Passkey').fill(CRED.passkey);
    await page.getByRole('button', { name: 'Continue' }).click();
  }, authOk],
  jobportal: [`${BASE}/accounts/login/`, () => page.getByLabel('Username or Email'), async () => {
    await page.locator(`input[name="user_type"][value="${CRED.user_type}"]`).check();
    await page.getByLabel('Username or Email').fill(CRED.username);
    await page.getByLabel('Password').fill(CRED.password);
    await page.getByLabel('Remember me').check();
    await page.getByRole('button', { name: 'Sign In' }).click();
  }, async () => (await path()).startsWith('/dashboard/')],
  thunderbird: [BASE, () => page.locator('#rcmloginuser'), async () => {
    await page.locator('#rcmloginuser').fill(CRED.username);
    await page.locator('#rcmloginpwd').fill(CRED.password);
    await page.locator('#rcmloginsubmit').click();
  }, async () => (await page.locator('#rcmloginuser').count()) === 0],
  travelmap: [`${BASE}/login`, () => page.getByPlaceholder('name@example.com'), async () => {
    await page.getByPlaceholder('name@example.com').fill(CRED.username);
    await page.getByPlaceholder('Enter your password').fill(CRED.password);
    await page.getByRole('button', { name: 'Sign In' }).click();
  }, async () => (await path()) !== '/login'],
  'x-lite': [`${BASE}/login`, () => page.locator('[data-test="login-username"]'), async () => {
    await page.locator('[data-test="login-username"]').fill(CRED.username);
    await page.locator('[data-test="login-password"]').fill(CRED.password);
    await page.locator('[data-test="login-submit"]').click();
  }, async () => !(await path()).startsWith('/login')],
  'minerva-lite': [`${BASE}/login`, () => page.locator('[data-test="login-student-id"]'), async () => {
    await page.locator('[data-test="login-student-id"]').fill(CRED.username);
    await page.locator('[data-test="login-password"]').fill(CRED.password);
    await page.locator('[data-test="login-submit"]').click();
  }, async () => !(await path()).startsWith('/login')],
  'password-manager': [BASE, () => page.getByPlaceholder('Enter your username'), async () => {
    await page.getByPlaceholder('Enter your username').fill(CRED.username);
    await page.getByPlaceholder('Enter your master password').fill(CRED.password);
    await page.getByRole('button', { name: 'Log in' }).click();
  }, async () => (await page.getByPlaceholder('Enter your master password').count()) === 0],
  pipedrive: [`${BASE}/login`, () => page.getByLabel('Email'), async () => {
    await page.getByLabel('Email').fill(CRED.username);
    await page.getByLabel('Password').fill(CRED.password);
    await page.getByRole('button', { name: 'Sign in' }).click();
  }, async () => (await path()) !== '/login'],
  acidwave: [BASE, () => page.getByText('CLICK_TO_LOGIN'), async () => {
    if ((await page.locator('input[name="username"]').count()) === 0) await page.getByText('CLICK_TO_LOGIN').click();
    await until(async () => (await page.locator('input[name="username"]').count()) > 0);
    await page.locator('input[name="username"]').fill(CRED.username);
    await page.locator('input[name="password"]').fill(CRED.password);
    await page.locator('input[name="password"]').press('Enter');
  }, () => page.evaluate(() => localStorage.getItem('acidwave_current_user') !== null)],
  mydrive: [`${BASE}/login`, () => page.locator('input[type="email"], input[name="email"]'), async () => {
    await page.locator('input[type="email"], input[name="email"]').first().fill(CRED.username);
    await page.locator('input[type="password"], input[name="password"]').first().fill(CRED.password);
    await page.getByRole('button', { name: /Log in|Sign in/ }).first().click();
  }, async () => (await path()).startsWith('/drive')],
  'erp-next': [`${BASE}/login?redirect-to=/app/home`, () => page.locator('input[name="usr"], #login_email'), async () => {
    await page.locator('input[name="usr"], #login_email').first().fill(CRED.username);
    await page.locator('input[name="pwd"], #login_password').first().fill(CRED.password);
    await page.getByRole('button', { name: 'Login' }).first().click();
  }, async () => (await path()).startsWith('/app')],
  firefly: [`${BASE}/login`, () => page.locator('input[name="email"]'), async () => {
    await page.locator('input[name="email"]').fill(CRED.username);
    await page.locator('input[name="password"]').fill(CRED.password);
    await page.locator('button[type="submit"]').click();
  }, async () => (await path()) !== '/login'],
  metabase: [`${BASE}/auth/login`, () => page.getByPlaceholder('nicetoseeyou@email.com'), async () => {
    await page.getByPlaceholder('nicetoseeyou@email.com').fill(CRED.username);
    await page.getByPlaceholder('Shhh...').fill(CRED.password);
    await page.getByRole('button', { name: 'Sign in' }).click();
  }, async () => !(await path()).startsWith('/auth/')],
  penpot: [`${BASE}/#/auth/login`, () => page.locator('input[type="email"], input[name="email"], #email'), async () => {
    await page.locator('input[type="email"], input[name="email"], #email').first().fill(CRED.username);
    await page.locator('input[type="password"], input[name="password"], #password').first().fill(CRED.password);
    await page.locator('button[type="submit"]').first().click();
  }, async () => new URL(await page.url()).hash.includes('/dashboard')],
  mattermost: [`${BASE}/login`, () => page.locator('#input_loginId'), async () => {
    await page.locator('#input_loginId').fill(CRED.username);
    await page.locator('#input_password-input').fill(CRED.password);
    await page.locator('#saveSetting').click();
  }, async () => !/^\/(login|landing)/.test(await path())],
  notion: [`${BASE}/login`, () => page.locator('input[type="email"]'), async () => {
    await page.locator('input[type="email"]').fill(CRED.username);
    await page.locator('input[type="password"]').fill(CRED.password);
    await page.getByRole('button', { name: 'Enter workspace' }).click();
  }, async () => (await path()).startsWith('/app')],
  nextcloud: [`${BASE}/login`, () => page.getByLabel('Account name or email'), async () => {
    await page.getByLabel('Account name or email').fill(CRED.username);
    await page.getByLabel('Password', { exact: true }).fill(CRED.password);
    await page.getByRole('button', { name: 'Log in', exact: true }).click();
  }, async () => (await path()).startsWith('/apps/')],
  peppermint: [`${BASE}/auth/login`, () => page.getByLabel('Email address'), async () => {
    await page.getByLabel('Email address').fill(CRED.username);
    await page.getByLabel('Password').fill(CRED.password);
    await page.getByRole('button', { name: 'Sign In' }).click();
  }, async () => (await path()) !== '/auth/login'],
};
const [loginUrl, field, submit, loggedIn] = FLOWS[SITE];
await page.goto(loginUrl);
await wait(1000);
if ((await field().count()) > 0) await submit();
await until(loggedIn);
console.log(`LOGIN_OK ${SITE} ${await page.url()}`);
