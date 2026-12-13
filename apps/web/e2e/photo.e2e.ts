import { expect, test } from '@playwright/test'
import { existsSync, readFileSync } from 'node:fs'

const credentials = new URL('../../../.local/demo-accounts.json', import.meta.url)
test('face detector failure obscures the whole photo and never uploads it', async ({ page }) => {
  test.skip(!existsSync(credentials), 'Local demo credentials required for staff login.')
  const { accounts } = JSON.parse(readFileSync(credentials, 'utf8'))
  const account = accounts.find((a: { role: string }) => a.role === 'volunteer')
  const sent: string[] = []
  page.on('request', request => { if (request.method() !== 'GET') sent.push(request.postData() ?? '') })
  await page.route('**/vision/blaze-face.tflite', route => route.abort())
  await page.goto('/app')
  await page.getByLabel('Email', { exact: true }).fill(account.email)
  await page.getByLabel('Password', { exact: true }).fill(account.password)
  await page.getByRole('button', { name: 'Continue', exact: true }).click()
  await page.getByLabel('Wristband code', { exact: true }).fill(account.wristbandToken)
  await page.getByRole('button', { name: 'Verify', exact: true }).click()
  await page.getByRole('button', { name: 'Report incident', exact: true }).click()
  const source = await page.evaluate(() => {
    const canvas = document.createElement('canvas'); canvas.width = canvas.height = 256
    const ctx = canvas.getContext('2d')!
    for (let x = 0; x < 256; x += 8) { ctx.fillStyle = x % 16 ? '#ff0000' : '#00ff00'; ctx.fillRect(x, 0, 8, 256) }
    return canvas.toDataURL('image/png').split(',')[1]
  })
  await page.getByLabel('Incident photo', { exact: true }).setInputFiles({ name: 'privacy-check.png', mimeType: 'image/png', buffer: Buffer.from(source, 'base64') })
  await expect(page.getByText('Face detection was unavailable, so the entire image was obscured.', { exact: false })).toBeVisible({ timeout: 60_000 })
  const preview = page.getByAltText('Local photo after automatic face obscuring')
  await expect(preview).toBeVisible()
  expect(await preview.getAttribute('src')).toMatch(/^data:image\/jpeg;base64,/)
  await expect(page.getByRole('button', { name: 'Create', exact: true })).toBeDisabled()
  await page.locator('.report-form').getByLabel('Category', { exact: true }).selectOption('infrastructure')
  await page.locator('.report-form').getByLabel('Priority', { exact: true }).selectOption('urgent')
  await page.locator('.report-form').getByLabel('What happened', { exact: true }).fill('Privacy fallback test: a spill needs inspection.')
  await page.getByRole('checkbox', { name: /I checked the photo/ }).check()
  await expect(page.getByRole('button', { name: 'Create', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: 'Obscure entire photo', exact: true }).click()
  await expect(page.getByRole('checkbox', { name: /I checked the photo/ })).not.toBeChecked()
  await page.getByRole('checkbox', { name: /I checked the photo/ }).check()
  await expect(page.getByRole('link', { name: 'Save protected copy' })).toBeVisible()
  await page.getByRole('button', { name: 'Create', exact: true }).click()
  await expect(page.locator('.report-form')).toHaveCount(0)
  await expect(page.locator('.detail')).toContainText('Privacy fallback test: a spill needs inspection.')
  expect(sent.some(body => body.includes('data:image') || body.includes(source))).toBe(false)
})
