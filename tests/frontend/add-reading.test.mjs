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

test('Add Reading uses the selected vital, drops stale results and refreshes after saving', async () => {
  const server = await createServer({ root, server: { host: '127.0.0.1', port: 0 } });
  let browser;
  try {
    await server.listen();
    const origin = server.resolvedUrls.local[0].replace(/\/$/, '');
    browser = await chromium.launch();
    const page = await browser.newPage();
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
    await page.route('**/*', async route => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.origin !== origin) return route.abort();
      if (!url.pathname.startsWith('/api/')) return route.continue();
      if (url.pathname === '/api/patients/me') {
        return route.fulfill({ json: { patient_id: 1, account_status: 'ACTIVE' } });
      }
      if (url.pathname === '/api/vitals/types') return route.fulfill({ json: types });
      if (url.pathname === '/api/patients/me/devices') return route.fulfill({ json: [] });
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
      const latest = {
        reading_id: 10, recorded_at: '2026-12-08T12:00:00Z',
        numeric_value: { 2: submitted ? 83 : 78, 4: 98, 5: 37, 6: 72, 7: 16 }[id],
        ...(id === 1 ? { systolic: 121, diastolic: 79 } : {}),
        ...(id === 8 ? { total_steps: 7200, activity_date: '2026-12-08' } : {}),
        ...(id === 9 ? { duration_minutes: 420, sleep_end: '2026-12-08T08:00:00Z' } : {}),
      };
      const earlier = id === 4
        ? [{ reading_id: 9, recorded_at: '2026-12-07T12:00:00Z', raw_value: 'HI' }]
        : [];
      return route.fulfill({ json: { items: id === 3 ? [] : [latest, ...earlier] } });
    });

    await page.goto(`${origin}/patient/vitals/new`);
    const selection = page.getByLabel('Measurement type');
    const chart = page.locator('.vp-chart');
    await expect(selection).toHaveValue('1');
    await expect(chart.locator('circle title').first()).toContainText('Systolic: 121 mmHg');
    await expect(chart.locator('circle title').last()).toContainText('Diastolic: 79 mmHg');

    const oxygenRequest = page.waitForRequest(request => request.url().includes('vital_type_id=3'));
    await selection.selectOption('3');
    await oxygenRequest;
    await expect(chart).toHaveCount(0);
    await selection.selectOption('2');
    await expect(chart.locator('circle title')).toContainText('Heart Rate: 78 bpm');
    releaseOxygen();
    await expect(chart.locator('circle title')).toContainText('Heart Rate: 78 bpm');

    await page.getByLabel('Heart Rate (bpm)').fill('83');
    const requestCount = heartRequests;
    await page.getByRole('button', { name: 'Submit reading' }).click();
    await expect(chart.locator('circle title')).toContainText('Heart Rate: 83 bpm');
    expect(submitted.vital_type_id).toBe(2);
    expect(heartRequests).toBe(requestCount + 1);

    for (const vital of types.slice(2)) {
      await selection.selectOption(String(vital.vital_type_id));
      await expect(page.getByRole('heading', { name: `Your recent ${vital.vital_name} readings` })).toBeVisible();
      if (vital.vital_type_id === 3) {
        await expect(page.getByText('No valid SpO₂ readings available yet.')).toBeVisible();
      } else {
        await expect(chart.getByRole('img', { name: `Recent ${vital.vital_name} readings in ${vital.canonical_unit}` })).toBeVisible();
      }
      if (vital.vital_type_id === 4) await expect(page.getByText('Device reported HI')).toBeVisible();
    }
    await expect(chart.locator('polyline')).toHaveCount(0);
  } finally {
    await browser?.close();
    await server.close();
  }
});
