import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { chromium, expect } from '../../frontend/node_modules/@playwright/test/index.mjs';
import { createServer } from '../../frontend/node_modules/vite/dist/node/index.js';

const root = fileURLToPath(new URL('../../frontend/', import.meta.url));
const patients = [
  { patient_id: 1, patient_name: 'First Patient' },
  { patient_id: 2, patient_name: 'Second Patient' },
];
const start = '2026-12-02T12:00:00Z';
const end = '2026-12-09T12:00:00Z';

function dashboard(params) {
  const patientId = Number(params.get('trend_patient_id') || 1);
  const patient = patients.find(item => item.patient_id === patientId);
  const points = { recorded_at: end, numeric_value: patientId === 1 ? 98 : 95, systolic: 120, diastolic: 80 };
  const series = { ...patient, from_at: start, to_at: end, thresholds: [], readings: [points] };
  return {
    clinician: { first_name: 'Test', last_name: 'Clinician' },
    trend_patients: patients,
    trend_patient_id: patientId,
    trend_window: params.get('trend_window') || '7d',
    monitoring_trends: {
      spo2: { ...series, canonical_unit: '%', thresholds: [{ low_limit: 92, high_limit: 100 }] },
      blood_pressure: { ...series, canonical_unit: 'mmHg' },
    },
    monitoring_adherence: {
      from_date: params.get('adherence_from') || '2026-12-01',
      to_date: params.get('adherence_to') || '2026-12-09',
    },
  };
}

test('monitoring patient and window survive racing requests, refresh and adherence changes', async () => {
  const server = await createServer({ root, server: { host: '127.0.0.1', port: 0, proxy: {} } });
  let browser;
  try {
    await server.listen();
    const origin = server.resolvedUrls.local[0].replace(/\/$/, '');
    browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 980, height: 900 } });
    const requests = [];
    let release;
    const delayed = new Promise(resolve => { release = resolve; });
    await page.addInitScript(() => {
      const claims = btoa(JSON.stringify({ role: 'CLINICIAN', sub: '1', exp: Date.now() / 1000 + 3600 }));
      sessionStorage.setItem('vitanex.session.v1', JSON.stringify({
        role: 'CLINICIAN', clinician_id: 1, access_token: `mock.${claims}.mock`,
      }));
    });
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) return route.abort();
      if (!url.pathname.startsWith('/api/')) return route.continue();
      if (url.pathname === '/api/clinicians/me') {
        return route.fulfill({ json: { clinician_id: 1, account_status: 'ACTIVE' } });
      }
      if (url.pathname === '/api/clinicians/me/dashboard') {
        requests.push(url.searchParams);
        if (url.searchParams.get('trend_patient_id') === '2' && !url.searchParams.has('trend_window')) {
          await delayed;
        }
        return route.fulfill({ json: dashboard(url.searchParams) });
      }
      return route.fulfill({ json: {} });
    });
    await page.goto(`${origin}/clinician`);
    const patient = page.getByLabel('Assigned patient');
    const window = page.getByLabel('Reading window');
    const charts = page.locator('.cp-trend-card');
    const refresh = page.getByRole('button', { name: 'Refresh', exact: true });
    await expect(patient).toHaveValue('1');
    await expect(window).toHaveValue('7d');
    await expect(charts.getByText('First Patient')).toHaveCount(2);
    const oxygen = charts.filter({ has: page.getByRole('heading', { name: /Oxygen saturation/ }) });
    await expect(oxygen.getByText('100%', { exact: true })).toBeVisible();
    await expect(oxygen.getByText(/Configured limits.*92 %.*100 %/)).toBeVisible();
    const ticks = (await oxygen.locator('svg text').allTextContents()).filter(value => /^\d+%$/.test(value));
    expect(Math.max(...ticks.map(value => Number.parseInt(value, 10)))).toBe(100);

    const slowRequest = page.waitForRequest(request => request.url().includes('trend_patient_id=2'));
    await patient.selectOption('2');
    await slowRequest;
    await expect(charts.getByText('First Patient')).toHaveCount(0);
    await window.selectOption('24h');
    await expect(charts.getByText('Second Patient')).toHaveCount(2);
    release();
    await expect(window).toHaveValue('24h');

    const refreshResponse = page.waitForResponse(response =>
      response.url().includes('trend_patient_id=2') && response.url().includes('trend_window=24h'));
    await refresh.click();
    await refreshResponse;
    await expect(patient).toHaveValue('2');

    await page.getByLabel('From date').fill('2026-12-03');
    const adherenceResponse = page.waitForResponse(response => response.url().includes('adherence_from=2026-12-03'));
    await page.getByRole('button', { name: 'Apply dates' }).click();
    await adherenceResponse;
    const last = requests.at(-1);
    expect(last.get('trend_patient_id')).toBe('2');
    expect(last.get('trend_window')).toBe('24h');
    await expect(charts.getByText('Second Patient')).toHaveCount(2);
  } finally {
    await browser?.close();
    await server.close();
  }
});
