import { expect, test, type Page } from '@playwright/test'
import { existsSync, readFileSync } from 'node:fs'

const manifest = new URL('../../../.local/demo-accounts.json', import.meta.url)

async function enterChat(page: Page, account: { email: string; password: string; wristbandToken: string }) {
  await page.goto('/app')
  await page.getByLabel('Email', { exact: true }).fill(account.email)
  await page.getByLabel('Password', { exact: true }).fill(account.password)
  await page.getByRole('button', { name: 'Continue', exact: true }).click()
  await page.getByLabel('Wristband code', { exact: true }).fill(account.wristbandToken)
  const loaded = page.waitForResponse(r => r.url().includes('/api/me?') && r.ok())
  const eventLoaded = page.waitForResponse(r => new URL(r.url()).pathname === '/api/events/00000000-0000-0000-0000-000000000001' && r.ok())
  await page.getByRole('button', { name: 'Verify', exact: true }).click()
  await loaded
  await page.getByRole('tab', { name: /^Chat/ }).click()
  const general = page.locator('.channels').getByRole('button', { name: /^general\b/i })
  await expect(general).toBeVisible({ timeout: 5000 })
  await general.click()
  await expect(page.getByPlaceholder('Message #general', { exact: true })).toBeVisible()
  const event = await (await eventLoaded).json()
  return event.channels.find((c: { name: string }) => c.name === 'general').id as string
}

test('two phone accounts can exchange a General message in real time after a cold start', async ({ browser }) => {
  test.skip(!existsSync(manifest), 'Provisioned local demo accounts required.')
  const { accounts } = JSON.parse(readFileSync(manifest, 'utf8'))
  const medical = accounts.find((a: { email: string }) => a.email === 'user.medical@demo.sentra.test')
  const security = accounts.find((a: { email: string }) => a.email === 'user.security@demo.sentra.test')
  const sender = await browser.newContext({ viewport: { width: 393, height: 852 } })
  const receiver = await browser.newContext({ viewport: { width: 393, height: 852 } })
  try {
    const first = await sender.newPage(), second = await receiver.newPage()
    const [generalId, sameGeneralId] = await Promise.all([enterChat(first, medical), enterChat(second, security)])
    expect(sameGeneralId).toBe(generalId)
    await second.getByRole('button', { name: 'Back to channels', exact: true }).click()
    await second.getByRole('navigation', { name: 'Servers', exact: true }).getByRole('button', { name: 'Security', exact: true }).click()
    await second.locator('.channels').getByRole('button', { name: /^general\b/i }).click()
    const text = `LOCAL GENERAL CHAT CHECK ${Date.now()}`
    const receipt = first.waitForResponse(r => new URL(r.url()).pathname === '/api/messages' && r.request().method() === 'POST' && r.ok())
    await first.getByPlaceholder('Message #general', { exact: true }).fill(text)
    await first.getByRole('button', { name: 'Send', exact: true }).click()
    const response = await receipt
    expect(response.request().postDataJSON().channel_id).toBe(generalId)
    await expect(second.locator('.msgs').getByText(text, { exact: true })).toBeVisible({ timeout: 10000 })
    await expect(first.getByPlaceholder('Message #general', { exact: true })).toHaveValue('')
    await first.getByRole('button', { name: 'Back to channels', exact: true }).click()
    await first.locator('.channels').getByRole('button', { name: /^announcements\b/i }).click()
    await expect(first.getByRole('textbox', { name: 'Message', exact: true })).toBeDisabled()
    await first.getByRole('button', { name: 'Back to channels', exact: true }).click()
    await first.locator('.channels').getByRole('button', { name: /^general\b/i }).click()
    await expect(first.getByPlaceholder('Message #general', { exact: true })).toBeEnabled()
    await first.screenshot({ path: '/private/tmp/sentra-general-chat-iphone.png' })
  } finally { await sender.close(); await receiver.close() }
})
