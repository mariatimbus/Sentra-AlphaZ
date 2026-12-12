import { chromium, expect } from '@playwright/test'
import { readFile } from 'node:fs/promises'

const manifest = JSON.parse(await readFile(new URL('../../../.local/demo-accounts.json', import.meta.url), 'utf8'))
const browser = await chromium.launch({ channel: 'chromium' })
try {
  for (const role of ['admin', 'volunteer']) {
    const account = manifest.accounts.find(a => a.role === role)
    const other = manifest.accounts.find(a => a.id !== account.id)
    const context = await browser.newContext()
    try {
      const page = await context.newPage()
      page.setDefaultTimeout(30_000)
      await page.goto(`${process.env.DEMO_URL || 'https://sentra-command-center.vercel.app'}/app`)
      await page.getByLabel('Email', { exact: true }).fill(account.email)
      await page.getByLabel('Password', { exact: true }).fill(account.password)
      await page.getByRole('button', { name: 'Continue', exact: true }).click()
      const code = page.getByLabel('Wristband code', { exact: true })
      await code.fill(other.wristbandToken)
      await page.getByRole('button', { name: 'Verify', exact: true }).click()
      await expect(page.getByRole('alert')).toContainText('This wristband is not yours')
      await code.fill(account.wristbandToken)
      await page.getByRole('button', { name: 'Verify', exact: true }).click()
      await expect(page.getByRole('tab', { name: 'Map', exact: true })).toBeVisible()
      const adminTab = page.getByRole('tab', { name: 'Admin', exact: true })
      if (role === 'admin') await expect(adminTab).toBeVisible()
      else await expect(adminTab).toHaveCount(0)
      await page.getByRole('tab', { name: 'Wristbands', exact: true }).click()
      await expect(page.getByText(role === 'admin' ? 'Admin · read & write' : 'Volunteer · read only', { exact: true })).toBeVisible()
      if (role === 'volunteer') await expect(page.getByRole('heading', { name: /Write a wristband/ })).toHaveCount(0)
      page.on('dialog', dialog => dialog.accept())
      await page.getByRole('button', { name: /^Signed in as/ }).click()
      await expect(page.getByRole('button', { name: 'Continue', exact: true })).toBeVisible()
      console.log(`Verified public UI: ${role} — login, wrong tag rejected, own tag accepted, role controls and logout.`)
    } finally { await context.close() }
  }
} finally { await browser.close() }
