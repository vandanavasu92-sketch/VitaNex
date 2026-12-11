import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { chromium, expect } from '../../frontend/node_modules/@playwright/test/index.mjs';
import { createServer } from '../../frontend/node_modules/vite/dist/node/index.js';

const root = fileURLToPath(new URL('../../frontend/', import.meta.url));
const types = [
  ['Blood Pressure', 'mmHg'], ['Heart Rate', 'bpm'], ['SpO₂', '%'],
  ['Blood Glucose', 'mg/dL'], ['Body Temperature', 'C'], ['Body Weight', 'kg'],
  ['Respiratory Rate', 'breaths/min'], ['Steps', 'steps/day'], ['Sleep', 'minutes/session'],
].map(([vital_name, canonical_unit], index) => ({ vital_type_id: index + 1, vital_name, canonical_unit }));

const trendDates = [
  '2026-12-08T12:00:00Z',
  '2026-12-08T08:00:00Z',
  '2026-12-01T08:00:00Z',
  '2026-11-23T08:00:00Z',
  '2026-11-22T08:00:00Z',
];

function recentReadings(id, submitted) {
  const dates = id === 4
    ? ['08', '07', '06', '05', '04'].map(day => `2026-12-${day}T12:00:00Z`)
    : [1, 2].includes(id) ? trendDates : trendDates.slice(0, 2);
  return dates.map((recorded_at, index) => ({
    reading_id: 10 - index,
    recorded_at,
    numeric_value: id === 4 && index === 2 ? null : {
      2: (submitted ? 83 : 78) + index, 3: 96, 4: 98, 5: 37, 6: 72, 7: 16,
    }[id],
    ...(id === 1 ? { systolic: 121 + index, diastolic: 79 + index } : {}),
    ...(id === 4 && index === 2 ? { raw_value: 'HI' } : {}),
    ...(id === 8 ? { total_steps: 7200, activity_date: recorded_at.slice(0, 10) } : {}),
    ...(id === 9 ? { duration_minutes: 420, sleep_end: recorded_at } : {}),
  }));
}

test('Add Reading renders measurement trends, handles gaps and refreshes after saving', async () => {
  const server = await createServer({ root, server: { host: '127.0.0.1', port: 0 } });
  let browser;
  try {
    await server.listen();
    const origin = server.resolvedUrls.local[0].replace(/\/$/, '');
    browser = await chromium.launch();
    const page = await browser.newPage({ locale: 'en-US', timezoneId: 'UTC' });
    await page.addInitScript(() => {
      const claims = btoa(JSON.stringify({ role: 'PATIENT', sub: '1', exp: Date.now() / 1000 + 3600 }));
      sessionStorage.setItem('vitanex.session.v1', JSON.stringify({
        role: 'PATIENT', patient_id: 1, access_token: `mock.${claims}.mock`,
      }));
    });

    let pauseOxygen = true;
    let releaseOxygen;
    const oxygenResponse = new Promise(resolve => { releaseOxygen = resolve; });
    let submitted;
    let heartRequests = 0;
    let oxygenHasReadings = false;
    await page.route('**/*', async route => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.origin !== origin) return route.abort();
      if (!url.pathname.startsWith('/api/')) return route.continue();
      if (url.pathname === '/api/patients/me') {
        return route.fulfill({ json: { patient_id: 1, account_status: 'ACTIVE' } });
      }
      if (url.pathname === '/api/vitals/types') return route.fulfill({ json: types });
      if (url.pathname === '/api/patients/me/devices') {
        return route.fulfill({ json: [{ device_id: 5, device_type: 'SMARTWATCH',
          device_name: 'Fixture watch', current_status: 'CONNECTED' }] });
      }
      if (url.pathname !== '/api/patients/me/vitals') return route.fulfill({ json: {} });
      if (request.method() === 'POST') {
        submitted = request.postDataJSON();
        return route.fulfill({ status: 201, json: { message: 'Vital reading created successfully' } });
      }
      expect(url.searchParams.get('limit')).toBe('5');
      expect(url.searchParams.get('valid_only')).toBe('true');
      const id = Number(url.searchParams.get('vital_type_id'));
      if (id === 3 && pauseOxygen) {
        pauseOxygen = false;
        await oxygenResponse;
      }
      if (id === 2) heartRequests += 1;
      return route.fulfill({ json: { items: id === 3 && !oxygenHasReadings ? [] : recentReadings(id, submitted) } });
    });

    await page.goto(`${origin}/patient/vitals/new`);
    const selection = page.getByLabel('Measurement type');
    const chart = page.locator('.vp-chart');
    const paths = chart.locator('path');
    // Each stroke starts again after the eight-day gap but continues across exactly seven days.
    const gapPath = /^M114 [\d.]+ L243 [\d.]+ M372 [\d.]+ L501 [\d.]+ L630 [\d.]+$/;
    await expect(selection).toHaveValue('1');
    await expect(chart.locator('circle')).toHaveCount(10);
    await expect(paths).toHaveCount(2);
    await expect(paths.nth(0)).toHaveAttribute('stroke', '#1F5F5B');
    await expect(paths.nth(1)).toHaveAttribute('stroke', '#64748b');
    await expect(paths.nth(0)).toHaveAttribute('d', gapPath);
    await expect(paths.nth(1)).toHaveAttribute('d', gapPath);
    expect(await paths.nth(0).getAttribute('d')).not.toBe(await paths.nth(1).getAttribute('d'));
    await expect(chart.locator('circle title').first()).toContainText('Systolic: 125 mmHg');
    await expect(chart.locator('circle title').last()).toContainText('Diastolic: 79 mmHg');
    await expect(chart.locator('text tspan')).toHaveText(['8:00:00 AM', '12:00:00 PM']);

    const oxygenRequest = page.waitForRequest(request => request.url().includes('vital_type_id=3'));
    await selection.selectOption('3');
    await oxygenRequest;
    await expect(chart).toHaveCount(0);
    await selection.selectOption('2');
    await expect(chart.locator('circle title').last()).toContainText('Heart Rate: 78 bpm');
    await expect(paths).toHaveCount(1);
    await expect(paths.first()).toHaveAttribute('d', gapPath);
    releaseOxygen();
    await expect(chart.locator('circle title').last()).toContainText('Heart Rate: 78 bpm');

    const heartRate = page.getByLabel('Heart Rate (bpm)', { exact: true });
    const submit = page.getByRole('button', { name: 'Submit reading' });
    await expect(heartRate).toHaveAttribute('min', '20');
    await expect(heartRate).toHaveAttribute('max', '300');
    await expect(heartRate).toHaveAttribute('step', '0.01');
    await expect(submit).toBeDisabled();
    await expect(page.getByText('Supported range: 20–300 bpm.')).toBeVisible();
    await heartRate.fill('500');
    await expect(heartRate).toHaveAttribute('aria-invalid', 'true');
    await expect(page.getByText('Measurement must be within the supported range of 20–300 bpm.')).toBeVisible();
    await expect(submit).toBeDisabled();
    expect(submitted).toBeUndefined();

    const source = page.getByLabel('Reading source');
    await source.selectOption('DEVICE');
    await page.getByLabel('Select device').selectOption('5');
    await expect(heartRate).toHaveAttribute('aria-invalid', 'true');
    await expect(submit).toBeDisabled();
    expect(submitted).toBeUndefined();
    await source.selectOption('MANUAL');
    await heartRate.fill('83');
    await expect(heartRate).not.toHaveAttribute('aria-invalid', 'true');
    await expect(submit).toBeEnabled();
    const requestCount = heartRequests;
    await page.getByRole('button', { name: 'Submit reading' }).click();
    await expect(chart.locator('circle title').last()).toContainText('Heart Rate: 83 bpm');
    await expect(paths.first()).toHaveAttribute('d', gapPath);
    expect(submitted.vital_type_id).toBe(2);
    expect(heartRequests).toBe(requestCount + 1);

    for (const vital of types.slice(2)) {
      await selection.selectOption(String(vital.vital_type_id));
      await expect(page.getByRole('heading', { name: `Your recent ${vital.vital_name} readings` })).toBeVisible();
      if (vital.vital_type_id === 3) {
        await expect(page.getByText('No valid SpO₂ readings available yet.')).toBeVisible();
        await expect(chart).toHaveCount(0);
      } else {
        await expect(chart.getByRole('img', { name: `Recent ${vital.vital_name} readings in ${vital.canonical_unit}` })).toBeVisible();
        if (vital.vital_type_id <= 7) {
          await expect(paths).toHaveCount(1);
          if (vital.vital_type_id === 4) {
            await expect(page.getByText('Device reported HI')).toBeVisible();
            await expect(chart.locator('circle')).toHaveCount(4);
            await expect(paths.first()).toHaveAttribute('d', /^M114 [\d.]+ L243 [\d.]+ M501 [\d.]+ L630 [\d.]+$/);
          } else {
            await expect(paths.first()).toHaveAttribute('d', /^M114 [\d.]+ L630 [\d.]+$/);
          }
        } else {
          await expect(chart.locator('circle')).toHaveCount(2);
          await expect(paths).toHaveCount(0);
        }
      }
    }

    oxygenHasReadings = true;
    await selection.selectOption('3');
    await expect(chart.getByRole('img', { name: 'Recent SpO₂ readings in %' })).toBeVisible();
    await expect(paths.first()).toHaveAttribute('d', /^M114 [\d.]+ L630 [\d.]+$/);
  } finally {
    await browser?.close();
    await server.close();
  }
});
