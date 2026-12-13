import { expect, test } from '@playwright/test'

test.use({ viewport: { width: 393, height: 852 }, hasTouch: true })

test('login remains scrollable when the keyboard leaves a short viewport', async ({ page }) => {
  await page.setViewportSize({ width: 393, height: 360 })
  await page.goto('/app')
  const gate = page.locator('.gate')
  await expect(page.getByRole('button', { name: 'Look around as a guest' })).toBeVisible()
  const dimensions = await gate.evaluate(el => ({ height: el.clientHeight, content: el.scrollHeight }))
  expect(dimensions.height).toBeLessThanOrEqual(360)
  expect(dimensions.content).toBeGreaterThan(dimensions.height)
  await gate.evaluate(el => el.scrollTo(0, el.scrollHeight))
  await expect(page.getByRole('button', { name: 'Look around as a guest' })).toBeInViewport()
})

test('the incident handle follows a finger and snaps open and closed', async ({ page, context }) => {
  await page.goto('/app')
  await page.getByRole('button', { name: 'Look around as a guest' }).click()
  const handle = page.locator('.sheet-handle')
  const panel = page.locator('.panel')
  await expect(handle).toBeVisible()
  const cdp = await context.newCDPSession(page)
  const swipe = async (delta: number) => {
    const box = (await handle.boundingBox())!
    const x = box.x + box.width / 2, y = box.y + 20
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] })
    for (let step = 1; step <= 8; step++) {
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x, y: y + delta * step / 8 }] })
    }
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
  }
  await swipe(-170)
  await expect(panel).toHaveClass(/is-up/)
  await expect(handle).toHaveAttribute('aria-expanded', 'true')
  await expect.poll(() => panel.evaluate(el => Math.round(el.getBoundingClientRect().bottom))).toBe(852)
  await swipe(170)
  await expect(panel).not.toHaveClass(/is-up/)
  await handle.click()
  await expect(panel).toHaveClass(/is-up/)
})
