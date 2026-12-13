import { expect, test, type Page, type Route } from '@playwright/test'
import { existsSync, readFileSync } from 'node:fs'

const manifest = new URL('../../../.local/demo-accounts.json', import.meta.url)
const event = '00000000-0000-0000-0000-000000000001'
test.use({ viewport: { width: 393, height: 852 } })

async function login(page: Page) {
  const { accounts } = JSON.parse(readFileSync(manifest, 'utf8'))
  const account = accounts.find((a: { role: string }) => a.role === 'volunteer')
  await page.goto('/app')
  await page.getByLabel('Email', { exact: true }).fill(account.email)
  await page.getByLabel('Password', { exact: true }).fill(account.password)
  await page.getByRole('button', { name: 'Continue', exact: true }).click()
  await page.getByLabel('Wristband code', { exact: true }).fill(account.wristbandToken)
  const loaded = page.waitForResponse(r => r.url().includes('/api/me?') && r.status() === 200)
  await page.getByRole('button', { name: 'Verify', exact: true }).click()
  await loaded
  return account.id as string
}
const openTransmission = async (page: Page) => {
  await page.getByRole('button', { name: 'Tools', exact: true }).click()
  await page.getByRole('button', { name: 'Transmission', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Transmission', exact: true })).toBeVisible()
}

for (const kind of ['incident', 'message'] as const) test(`${kind} survives restart during a lost path and reaches the real hub once`, async ({ page, request }) => {
  test.skip(!existsSync(manifest), 'Provisioned local demo accounts are required.')
  const owner = await login(page)
  const endpoint = kind === 'incident' ? '/api/incidents' : '/api/messages'
  const matches = `**${endpoint}`
  const unavailable = async (route: Route) => route.request().method() === 'POST' ? route.abort('internetdisconnected') : route.continue()
  await page.route(matches, unavailable)
  const text = `LOCAL TRANSMISSION CHECK ${kind} ${Date.now()}`
  if (kind === 'incident') {
    await page.getByRole('button', { name: 'Report incident', exact: true }).click()
    await page.locator('.report-form').getByLabel('Category', { exact: true }).selectOption('infrastructure')
    await page.locator('.report-form').getByLabel('Priority', { exact: true }).selectOption('urgent')
    await page.getByLabel('What happened', { exact: true }).fill(text)
    await page.getByRole('button', { name: 'Create', exact: true }).click()
    await expect(page.locator('.report-form')).toHaveCount(0)
  } else {
    await page.getByRole('tab', { name: /^Chat/ }).click()
    await page.locator('.channels button').first().click()
    await page.getByRole('textbox', { name: 'Message', exact: true }).fill(text)
    await page.getByRole('button', { name: 'Send', exact: true }).click()
  }
  const saved = () => page.evaluate(({ owner, text }) => {
    const data = JSON.parse(localStorage.getItem(`sentra:transmissions:v1:${encodeURIComponent(owner)}`) ?? '[]')
    return data.find((p: { body: { description?: string; body?: string } }) => (p.body.description ?? p.body.body) === text)
  }, { owner, text })
  await expect.poll(async () => (await saved())?.state).toBe('queued')
  const id = (await saved()).id as string
  await page.reload()
  await openTransmission(page)
  await expect(page.getByRole('region', { name: 'Transmission', exact: true }).getByText(text, { exact: true })).toBeVisible()
  expect((await saved()).id).toBe(id)
  expect((await saved()).state).toBe('queued')
  if (kind === 'incident') await page.screenshot({ path: '/private/tmp/sentra-transmission-iphone.png' })
  await page.unroute(matches, unavailable)
  const accepted = page.waitForResponse(r => new URL(r.url()).pathname === endpoint && r.request().method() === 'POST' && r.ok() && r.request().postDataJSON().id === id)
  await page.getByRole('button', { name: 'Try connection', exact: true }).click()
  const response = await accepted
  expect((await response.json()).id).toBe(id)
  await expect.poll(async () => (await saved())?.state).toBe('sent')
  const authorization = response.request().headers().authorization
  const hub = new URL(response.url()).origin
  if (kind === 'incident') {
    const rows = await request.get(`${hub}/api/incidents?event_id=${event}`, { headers: { authorization } })
    expect(rows.ok()).toBe(true)
    expect((await rows.json()).filter((r: { id: string }) => r.id === id)).toHaveLength(1)
  }
  await expect(page.getByRole('region', { name: 'Transmission' }).getByText(/Accepted by hub/).first()).toBeVisible()
})
