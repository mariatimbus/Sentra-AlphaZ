import { chromium, expect } from '@playwright/test'
import { readFile, mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'

const root = resolve(import.meta.dirname, '../../..')
const manifest = JSON.parse(await readFile(resolve(root, '.local/demo-accounts.json'), 'utf8'))
const account = manifest.accounts.find(a => a.role === 'volunteer')
const profile = resolve(root, '.local/photo-qa-browser')
await mkdir(profile, { recursive: true, mode: 0o700 })
const context = await chromium.launchPersistentContext(profile, { channel: 'chromium', headless: true, viewport: { width: 390, height: 844 } })
const page = await context.newPage()
page.setDefaultTimeout(30_000)
const payloads = []
page.on('request', request => { if (request.method() !== 'GET') payloads.push(request.postData() ?? '') })
page.on('pageerror', error => console.log(`Browser error: ${error.message}`))
try {
  await page.goto(`${process.env.DEMO_URL || 'http://127.0.0.1:4173'}/app`)
  await expect(page.getByLabel('Email', { exact: true }).or(page.getByRole('button', { name: 'Report incident', exact: true }))).toBeVisible()
  if (await page.getByLabel('Email', { exact: true }).isVisible()) {
    await page.getByLabel('Email', { exact: true }).fill(account.email)
    await page.getByLabel('Password', { exact: true }).fill(account.password)
    await page.getByRole('button', { name: 'Continue', exact: true }).click()
    await page.getByLabel('Wristband code', { exact: true }).fill(account.wristbandToken)
    await page.getByRole('button', { name: 'Verify', exact: true }).click()
  }
  await page.getByRole('button', { name: 'Report incident', exact: true }).click()
  await page.exposeFunction('photoProgress', value => console.log(value))
  await page.evaluate(() => {
    let last = 0
    new MutationObserver(() => {
      const text = document.querySelector('.photo-report [role="status"]')?.textContent
      if (text && Date.now() - last > 10_000) { last = Date.now(); window.photoProgress(text) }
    }).observe(document.querySelector('.photo-report'), { subtree: true, childList: true, characterData: true })
  })
  for (const [file, fire] of [[process.env.FACE_FIXTURE || '/private/tmp/sentra-vision-portrait.jpg', false], [process.env.FIRE_FIXTURE || '/private/tmp/sentra-vision-fire.jpg', true]]) {
    await page.getByLabel('Incident photo', { exact: true }).setInputFiles(file)
    await expect(page.getByAltText('Local photo after automatic face obscuring')).toBeVisible({ timeout: 90_000 })
    await expect(page.getByText('Face detection was unavailable', { exact: false })).toHaveCount(0)
    if (!fire) {
      expect(Number(await page.getByAltText('Local photo after automatic face obscuring').getAttribute('data-face-regions'))).toBeGreaterThan(0)
      await page.getByAltText('Local photo after automatic face obscuring').screenshot({ path: resolve(root, '.local/photo-portrait-redacted.png') })
    }
    await expect(page.locator('.photo-review input')).toBeEnabled({ timeout: 30 * 60_000 })
    await expect(page.locator('.photo-report .form-err')).toHaveCount(0)
    const status = await page.locator('.photo-report [role="status"]').textContent()
    console.log(`Real model result (${fire ? 'fire' : 'portrait'}): ${status}`)
    if (fire) {
      await expect(page.locator('.report-form').getByLabel('Category', { exact: true })).toHaveValue('fire_safety')
      await expect(page.locator('.report-form').getByLabel('Priority', { exact: true })).toHaveValue('critical')
      await expect(page.locator('.report-form').getByLabel('What happened', { exact: true })).toHaveValue(/Possible fire/)
    }
    await expect(page.getByRole('button', { name: 'Create', exact: true })).toBeDisabled()
  }
  await page.getByRole('checkbox', { name: /I checked the photo/ }).check()
  await page.screenshot({ path: resolve(root, '.local/photo-report-smoke.png') })
  await expect(page.getByText(/^simulation$/i).first()).toBeVisible()
  await page.getByRole('button', { name: 'Create', exact: true }).click()
  await expect(page.locator('.report-form')).toHaveCount(0)
  await expect(page.locator('.detail')).toContainText('Possible fire or smoke observed in a photograph.')
  expect(payloads.some(body => body.includes('data:image') || body.includes('filename='))).toBe(false)
  console.log('Verified real on-device models, fire autofill, review gate and no photo upload. Screenshot: .local/photo-report-smoke.png')
} finally { await context.close() }
