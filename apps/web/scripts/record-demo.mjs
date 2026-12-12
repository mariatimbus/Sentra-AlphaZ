import { chromium } from '@playwright/test'
import { readFile, mkdir, copyFile, unlink } from 'node:fs/promises'
import { resolve } from 'node:path'
import { spawnSync } from 'node:child_process'

const baseURL = process.env.DEMO_URL || 'http://127.0.0.1:4173'
const output = resolve('../../docs/demo')
await mkdir(output, { recursive: true })
const browser = await chromium.launch({ channel: 'chromium', args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] })
const context = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1, recordVideo: { dir: output, size: { width: 1920, height: 1080 } } })
// Select the existing read-only guest mode on both frames before React initializes.
await context.addInitScript(() => sessionStorage.setItem('sentra:guest', '1'))
const page = await context.newPage()
page.setDefaultTimeout(30_000)
await page.route('**/__demo', async route => route.fulfill({ contentType: 'text/html', body: await readFile('../../scripts/demo/two-phones.html', 'utf8') }))
await page.goto(`${baseURL}/__demo`)
const first = page.frameLocator('#phone1'), second = page.frameLocator('#phone2')
await first.getByRole('tab', { name: 'Map', exact: true }).waitFor()
await second.getByRole('tab', { name: 'Map', exact: true }).waitFor()
await second.getByRole('tab', { name: /^Chat/ }).click()
await second.locator('.channels button').first().click()
await first.locator('canvas').waitFor()
await page.waitForTimeout(3000)
await page.screenshot({ path: `${output}/two-phones-poster.png` })
const start = Date.now()
const scene = async (title, caption, step) => page.evaluate(({title,caption,step}) => {
  document.querySelector('#title').innerHTML = title
  document.querySelector('#caption').textContent = caption
  document.querySelector('#step').textContent = step
}, {title,caption,step})
await page.waitForTimeout(5000)
await scene('Vezi locul.<br>Înțelegi situația.', 'Harta 3D păstrează incidentele și echipa în contextul festivalului.', '02 / 04 — HARTA FESTIVALULUI')
await first.locator('canvas').hover()
await page.waitForTimeout(5000)
await first.locator('.sheet-handle').click()
await scene('Incidentele,<br>la îndemână.', 'Deschide detaliile unui incident direct de pe telefon. Datele din această prezentare sunt simulate.', '03 / 04 — DETALII INCIDENT')
await page.waitForTimeout(6500)
await second.getByRole('button', { name: 'Back to channels' }).click()
await second.locator('.channels button').nth(1).click()
await scene('Rămâi aproape<br>de echipă.', 'Canale de departament și conversații accesibile pe telefon. În modul guest, mesajele pot fi doar citite.', '04 / 04 — CHAT DE ECHIPĂ')
await page.waitForTimeout(6500)
await first.locator('.sheet-handle').click()
await scene('SENTRA.<br>Pregătiți să ajutați.', 'Explorează demonstrația pe sentra-command-center.vercel.app', 'SENTRA / DEMO CU DOUĂ TELEFOANE')
await page.waitForTimeout(4500)
const duration = (Date.now() - start) / 1000
const video = page.video()
await context.close()
const source = await video.path()
await browser.close()
const result = spawnSync(process.env.FFMPEG || 'ffmpeg', ['-y', '-sseof', `-${duration}`, '-i', source, '-an', '-c:v', 'libx264', '-preset', 'fast', '-crf', '20', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', `${output}/sentra-two-phones.mp4`], { stdio: 'inherit' })
if (result.status !== 0) throw new Error('Video encoding failed')
await mkdir('public/demo', { recursive: true })
await copyFile(`${output}/sentra-two-phones.mp4`, 'public/demo/sentra-two-phones.mp4')
await copyFile(`${output}/two-phones-poster.png`, 'public/demo/two-phones-poster.png')
await unlink(source)
console.log(`Demo saved to ${output}/sentra-two-phones.mp4`)
