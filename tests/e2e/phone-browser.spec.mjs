import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { fileURLToPath } from 'node:url';
import { test, expect } from '@playwright/test';
import jsQR from 'jsqr';

let server;
let panel;
let stderr;

test.beforeAll(async () => {
  const { DECKY_TEST_ZIP, MICYOU_SOURCE, PYTHON = 'python3' } = process.env;
  if (!DECKY_TEST_ZIP || !MICYOU_SOURCE) throw new Error('Set DECKY_TEST_ZIP and MICYOU_SOURCE');
  server = spawn(PYTHON, ['-B', fileURLToPath(new URL('./serve_fixture.py', import.meta.url)),
    DECKY_TEST_ZIP, MICYOU_SOURCE], { stdio: ['ignore', 'pipe', 'pipe'] });
  stderr = '';
  server.stderr.on('data', data => { stderr = (stderr + data).slice(-4096); });
  panel = await new Promise((resolve, reject) => {
    let output = '';
    const timer = setTimeout(() => reject(new Error(`Fixture startup timed out: ${stderr}`)), 10_000);
    const done = (error, value) => {
      clearTimeout(timer);
      if (error) reject(error);
      else resolve(value);
    };
    server.once('error', done);
    server.once('exit', code => done(new Error(`Fixture exited (${code}): ${stderr}`)));
    server.stdout.on('data', chunk => {
      output += chunk;
      if (output.includes('\n')) {
        const address = output.trim();
        if (/^http:\/\/127\.0\.0\.1:\d+$/.test(address)) done(null, address);
        else done(new Error(`Invalid fixture endpoint: ${address}`));
      }
    });
  });
});

test.afterAll(async () => {
  if (!server?.pid || server.exitCode !== null || server.signalCode !== null) return;
  const stopped = once(server, 'exit');
  server.kill('SIGINT');
  const timer = setTimeout(() => server.kill('SIGKILL'), 4_000);
  try { await stopped; } finally { clearTimeout(timer); }
});

async function decodeQr(qr) {
  const { pixels, width, height } = await qr.evaluate(async node => {
    const img = new Image();
    const xml = new XMLSerializer().serializeToString(node);
    img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(xml)}`;
    await img.decode();
    const rect = node.getBoundingClientRect();
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(rect.width);
    canvas.height = Math.round(rect.height);
    const context = canvas.getContext('2d');
    context.drawImage(img, 0, 0, canvas.width, canvas.height);
    const image = context.getImageData(0, 0, canvas.width, canvas.height);
    return { pixels: Array.from(image.data), width: image.width, height: image.height };
  });
  return jsQR(Uint8ClampedArray.from(pixels), width, height, { inversionAttempts: 'dontInvert' })?.data;
}

test('Phone browser: a route timeout does not hide the QR; scanning opens English; Stop removes it', async ({ browser, page }) => {
  const errors = [];
  page.on('pageerror', err => errors.push(err.message));
  await page.goto(panel);
  const qr = page.getByLabel('QR code for Phone browser', { exact: true });
  await page.getByRole('button', { name: 'Phone browser', exact: true }).click();
  await expect(page.getByText('Start the server to show the Phone browser QR code.')).toBeVisible();
  await expect(qr).toHaveCount(0);
  await page.getByRole('button', { name: 'Start server', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Stop server', exact: true })).toBeVisible();
  await expect(qr).toBeVisible({ timeout: 8_000 });

  const scanned = await decodeQr(qr);
  expect(scanned).toMatch(/^https:\/\/127\.0\.0\.1:\d+\/\?lang=en$/);
  await expect(page.getByText(scanned, { exact: true })).toBeVisible();
  const phone = await browser.newContext({ locale: 'zh-CN', ignoreHTTPSErrors: true });
  try {
    const phonePage = await phone.newPage();
    phonePage.on('pageerror', err => errors.push(err.message));
    const base = new URL('/', scanned).href;
    const response = await phonePage.goto(base);
    expect(response.status()).toBe(200);
    await expect(phonePage.locator('html')).toHaveAttribute('lang', 'zh');
    await phonePage.evaluate(() => localStorage.setItem('micyou-web-language', 'zh'));
    const scannedResponse = await phonePage.goto(scanned);
    expect(scannedResponse.status()).toBe(200);
    await expect(phonePage.locator('html')).toHaveAttribute('lang', 'en');
    await expect(phonePage.getByRole('button', { name: 'Tap to connect', exact: true })).toBeVisible();
    expect(await phonePage.evaluate(() => localStorage.getItem('micyou-web-language'))).toBe('zh');
    await phonePage.reload();
    await expect(phonePage.locator('html')).toHaveAttribute('lang', 'en');
  } finally {
    await phone.close();
  }
  await page.getByRole('button', { name: 'Stop server', exact: true }).click();
  await expect(qr).toHaveCount(0);
  await expect(page.getByText(scanned, { exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Start server', exact: true })).toBeEnabled();
  expect(errors).toEqual([]);
});
