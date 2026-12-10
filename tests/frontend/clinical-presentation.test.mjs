import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { chromium, expect } from '../../frontend/node_modules/@playwright/test/index.mjs';
import { createServer } from '../../frontend/node_modules/vite/dist/node/index.js';
import { describeDeviceEvent, isSyncOverdue } from '../../frontend/shared/clinicalPresentation.js';
import { getNextOccurrence } from '../../frontend/shared/monitoringSchedule.js';

const root = fileURLToPath(new URL('../../frontend/', import.meta.url));
const instant = '2026-12-09T15:22:00Z';

test('device timeout, readable sync history and UTC schedule calculation', () => {
  const device = { current_status: 'LOW_BATTERY', last_sync_at: instant, sync_timeout_minutes: 60 };
  const exact = Date.parse(instant) + 3_600_000;
  expect(isSyncOverdue(device, exact)).toBe(false);
  expect(isSyncOverdue(device, exact + 1)).toBe(true);
  expect(isSyncOverdue({ ...device, current_status: 'DISCONNECTED' }, exact + 1)).toBe(false);
  expect(isSyncOverdue({ ...device, last_sync_at: null }, exact + 1)).toBe(false);
  expect(describeDeviceEvent({
    event_type: 'SYNC_SUCCESS', occurred_at: instant,
    event_details: { reading_count: 2, ingest_txid: 'internal' },
  }, () => '10:22 AM')).toBe('Synchronization succeeded at 10:22 AM. 2 readings received.');

  const plan = { start_date: '2026-12-01', end_date: '2026-12-09' };
  const interval = { frequency_type: 'INTERVAL', interval_minutes: 60, effective_from: '2026-12-09T16:01:00Z' };
  expect(getNextOccurrence(interval, plan, new Date(instant)).toISOString()).toBe('2026-12-09T17:00:00.000Z');
  const daily = { frequency_type: 'DAILY', scheduled_time: '08:00:00' };
  expect(getNextOccurrence(daily, plan, new Date(instant))).toBeNull();
  const weekly = { frequency_type: 'SPECIFIC_DAYS', scheduled_time: '18:00:00', days_of_week: [3] };
  expect(getNextOccurrence(weekly, plan, new Date(instant)).toISOString()).toBe('2026-12-09T18:00:00.000Z');
});

test('patient notifications use browser time and My Plan displays authorized plan metadata', async () => {
  const server = await createServer({ root, server: { host: '127.0.0.1', port: 0, proxy: {} } });
  let browser;
  try {
    await server.listen();
    const origin = server.resolvedUrls.local[0].replace(/\/$/, '');
    browser = await chromium.launch();
    const page = await browser.newPage({ locale: 'en-US', timezoneId: 'America/New_York' });
    await page.addInitScript(() => {
      const claims = btoa(JSON.stringify({ role: 'PATIENT', sub: '1', exp: Date.now() / 1000 + 3600 }));
      sessionStorage.setItem('vitanex.session.v1', JSON.stringify({
        role: 'PATIENT', patient_id: 1, access_token: `mock.${claims}.mock`,
      }));
    });
    const plan = {
      plan_id: 22, plan_name: 'Remote monitoring', status: 'ACTIVE', effective_status: 'ACTIVE',
      assigned_clinician_id: 7, assigned_clinician_name: 'Fixture Clinician', start_date: '2026-01-01', end_date: '2031-01-01',
    };
    const schedule = { plan_id: 22, vital_type_id: 2, vital_name: 'Heart Rate', frequency_type: 'DAILY', scheduled_time: '17:00:00', expected_source: 'DEVICE', device_id: 8, device_name: 'Fixture watch', schedule_status: 'ACTIVE' };
    let actualOccurrence = false;
    const linked = {
      notification_id: 3, title: 'Upcoming reading reminder', message: 'UTC fallback', notification_type: 'UPCOMING_READING',
      context: { kind: 'reading', label: 'Heart Rate', at: instant, original_message: 'Use your care team’s instructions.' },
      status: 'SENT', sent_at: instant, priority: 'LOW',
    };
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) return route.abort();
      if (!url.pathname.startsWith('/api/')) return route.continue();
      const responses = {
        '/api/patients/me': { patient_id: 1, account_status: 'ACTIVE', first_name: 'Fixture' },
        '/api/notifications': [
          { notification_id: 1, title: 'Follow-up', message: 'UTC fallback', notification_type: 'FOLLOWUP_DUE',
            context: { kind: 'followup', type: 'REMEASURE', label: 'Repeat measurement', at: instant }, status: 'SENT', sent_at: instant, priority: 'HIGH' },
          { notification_id: 2, title: 'Legacy reminder', message: 'Original reminder', notification_type: 'UPCOMING_READING',
            status: 'SENT', sent_at: instant, priority: 'NORMAL' },
          linked,
          { ...linked, notification_id: 4, context: { kind: 'reading', label: 'SpO₂', at: instant } },
        ],
        '/api/patients/me/monitoring-plan': plan,
        '/api/patients/me/monitoring-schedules': [schedule, { ...schedule, scheduled_time: '19:00:00' }],
        '/api/patients/me/dashboard': {
          patient: { first_name: 'Fixture' }, notifications: { unread_count: 4, recent: [linked] },
          monitoring_plan: plan, monitoring_schedules: [schedule],
          next_scheduled_reading: actualOccurrence ? { ...schedule, occurrence_id: 3, due_at: instant } : null,
          latest_vitals: [], recent_readings: [], open_followups: [], followup_summary: { open_count: 0 },
        },
      };
      return route.fulfill({ json: responses[url.pathname] ?? {} });
    });
    await page.goto(`${origin}/patient/notifications`);
    await expect(page.getByText(/Repeat Measurement\. Due .*10:22 AM/)).toBeVisible();
    await expect(page.getByText('Original reminder')).toBeVisible();
    await expect(page.getByText('UTC fallback')).toHaveCount(0);
    await expect(page.getByText('Follow-up due', { exact: true })).toBeVisible();
    await expect(page.getByText('Priority: High')).toHaveAttribute('data-tone', 'warning');
    await expect(page.getByText('Priority: Normal')).toHaveAttribute('data-tone', 'neutral');
    await expect(page.getByText('Priority: Low')).toHaveCount(2);
    await expect(page.getByText(/Heart Rate measurement scheduled for .*10:22 AM.*Use your care team/)).toBeVisible();
    await expect(page.getByText(/SpO₂ measurement scheduled for .*10:22 AM/)).toBeVisible();

    await page.goto(`${origin}/patient/monitoring-plan`);
    const overview = page.getByRole('region', { name: 'Remote monitoring' });
    await expect(overview.getByText('Fixture Clinician (#7)')).toBeVisible();
    await expect(overview.getByText('Active', { exact: true })).toHaveAttribute('data-tone', 'positive');
    await expect(overview.getByText('Jan 1, 2026', { exact: true })).toBeVisible();
    await expect(overview.getByText('Jan 1, 2031', { exact: true })).toBeVisible();
    await expect(page.getByText('Fixture watch (#8)')).toBeVisible();
    await expect(page.getByRole('columnheader', { name: 'Schedule (UTC)' })).toBeVisible();
    await expect(page.getByRole('columnheader', { name: 'Next check (UTC)' })).toBeVisible();
    const countColumns = () => overview.locator('dl').evaluate(element =>
      getComputedStyle(element).gridTemplateColumns.split(' ').length);
    expect(await countColumns()).toBe(2);
    expect(await overview.locator('dd').first().evaluate(element => getComputedStyle(element).marginInlineStart))
      .toBe('0px');
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await countColumns()).toBe(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
    plan.effective_status = 'EXPIRED';
    await page.reload();
    await expect(overview.getByText('Expired', { exact: true })).toHaveAttribute('data-tone', 'warning');
    plan.effective_status = 'ACTIVE';
    await expect(overview.getByText('1', { exact: true })).toBeVisible();
    await expect(page.getByText('Next checks are calculated from your plan in UTC.')).toBeVisible();
    await page.goto(`${origin}/patient/dashboard`);
    await expect(page.getByText('Next measurement (calculated from your schedule)')).toBeVisible();
    await expect(page.getByText(/Heart Rate measurement scheduled for .*10:22 AM/)).toBeVisible();
    actualOccurrence = true;
    await page.reload();
    await expect(page.getByText('Next scheduled reading', { exact: true })).toBeVisible();
    await expect(page.getByText('Next measurement (calculated from your schedule)')).toHaveCount(0);
  } finally {
    await browser?.close();
    await server.close();
  }
});

test('login hero artwork survives ordinary desktop widths and narrow layouts fit', async () => {
  const server = await createServer({ root, server: { host: '127.0.0.1', port: 0, proxy: {} } });
  let browser;
  try {
    await server.listen();
    const origin = server.resolvedUrls.local[0].replace(/\/$/, '');
    browser = await chromium.launch();
    const page = await browser.newPage();
    await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    for (const viewport of [{ width: 1440, height: 900 }, { width: 1100, height: 900 }, { width: 820, height: 900 }, { width: 390, height: 844 }]) {
      await page.setViewportSize(viewport);
      await page.goto(origin);
      await expect(page.locator('.auth-hero')).toBeVisible();
      expect(await page.locator('.auth-page').evaluate(element =>
        [element, element.querySelector('.auth-hero')].some(node =>
          getComputedStyle(node).backgroundImage.includes('login-connected-care')))).toBe(true);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(viewport.width);
    }
  } finally {
    await browser?.close();
    await server.close();
  }
});

test('schedule forms filter devices and the assigned patient directory keeps order across pages', async () => {
  const server = await createServer({ root, server: { host: '127.0.0.1', port: 0, proxy: {} } });
  let browser;
  try {
    await server.listen();
    const origin = server.resolvedUrls.local[0].replace(/\/$/, '');
    browser = await chromium.launch();
    const page = await browser.newPage();
    await page.addInitScript(() => {
      const claims = btoa(JSON.stringify({ role: 'CLINICIAN', sub: '1', exp: Date.now() / 1000 + 3600 }));
      sessionStorage.setItem('vitanex.session.v1', JSON.stringify({
        role: 'CLINICIAN', clinician_id: 1, access_token: `mock.${claims}.mock`,
      }));
    });
    const patients = Array.from({ length: 12 }, (_, index) => ({
      patient_id: 12 - index, first_name: String.fromCharCode(65 + index), last_name: 'Fixture', email: 'example@example.test',
    }));
    const plan = { patient_id: 12, plan_id: 22, plan_name: 'Remote monitoring', status: 'ACTIVE', clinician_id: 1 };
    const schedule = {
      schedule_id: 3, vital_type_id: 2, vital_name: 'Heart Rate', frequency_type: 'DAILY',
      scheduled_time: '17:00:00', expected_source: 'DEVICE', schedule_status: 'ACTIVE', device_id: 20,
    };
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) return route.abort();
      if (!url.pathname.startsWith('/api/')) return route.continue();
      const responses = {
        '/api/clinicians/me': { clinician_id: 1, account_status: 'ACTIVE' },
        '/api/clinicians/patients': patients,
        '/api/alerts': [
          { alert_id: 41, patient_id: 12, patient_name: 'A Fixture', vital_name: 'Blood Pressure',
            severity: 'HIGH', status: 'ACKNOWLEDGED', triggered_at: instant,
            last_triggered_at: '2026-12-09T15:22:40Z' },
          { alert_id: 42, patient_id: 12, patient_name: 'A Fixture', vital_name: 'Blood Pressure',
            severity: 'LOW', status: 'NEW', triggered_at: instant, last_triggered_at: instant },
        ],
        '/api/clinicians/patients/12/monitoring-plans': [plan],
        '/api/clinicians/patients/12/monitoring-plans/22/schedules': [schedule],
        '/api/clinicians/patients/12/devices': [
          { device_id: 20, device_type: 'SMARTWATCH', device_name: 'Fixture watch' },
          { device_id: 21, device_type: 'THERMOMETER', device_name: 'Fixture thermometer' },
        ],
        '/api/vitals/types': [
          { vital_type_id: 2, vital_name: 'Heart Rate' }, { vital_type_id: 5, vital_name: 'Body Temperature' },
          { vital_type_id: 1, vital_name: 'Blood Pressure' },
        ],
      };
      return route.fulfill({ json: responses[url.pathname] ?? [] });
    });
    await page.goto(`${origin}/clinician/patients`);
    await expect(page.getByText('A Fixture', { exact: true })).toBeVisible();
    await expect(page.getByText('K Fixture', { exact: true })).toHaveCount(0);
    await page.getByRole('button', { name: /next/i }).click();
    await expect(page.getByText('K Fixture', { exact: true })).toBeVisible();

    await page.goto(`${origin}/clinician/alerts`);
    const refreshedAlert = page.getByRole('row').filter({
      has: page.locator('a[href="/clinician/alerts/41"]'),
    });
    await expect(refreshedAlert.getByText(/First triggered.*3:22:00 PM UTC/)).toBeVisible();
    await expect(refreshedAlert.getByText(/Last triggered.*3:22:40 PM UTC/)).toBeVisible();
    await expect(page.getByText(/Last triggered/)).toHaveCount(1);
    await expect(refreshedAlert.getByRole('link', { name: 'View details' }))
      .toHaveAttribute('href', '/clinician/alerts/41');

    await page.goto(`${origin}/clinician/monitoring-plans?patient_id=12`);
    await page.getByRole('button', { name: 'Add schedule' }).click();
    const form = page.locator('form.cpm-form');
    const vital = form.getByLabel('Vital type');
    const source = form.getByLabel('Expected source');
    const device = form.getByLabel('Patient device');
    await vital.selectOption('2');
    await expect(device).toHaveCount(0);
    await source.selectOption('DEVICE');
    await expect(device.getByRole('option')).toHaveText(['Select device', 'Fixture watch (#20)']);
    await device.selectOption('20');
    await vital.selectOption('5');
    await expect(device).toHaveValue('');
    await expect(device.getByRole('option')).toHaveText(['Select device', 'Fixture thermometer (#21)']);
    await vital.selectOption('1');
    await expect(form.getByText('No compatible device is available for this measurement.')).toBeVisible();
    await form.getByRole('button', { name: 'Cancel' }).click();

    await page.getByRole('button', { name: 'View details' }).click();
    await page.getByRole('button', { name: 'Edit schedule' }).click();
    await expect(vital).toHaveValue('2');
    await expect(device).toHaveValue('20');
    await expect(device.getByRole('option')).toHaveText(['Select device', 'Fixture watch (#20)']);
    await source.selectOption('MANUAL');
    await expect(device).toHaveCount(0);
  } finally {
    await browser?.close();
    await server.close();
  }
});

test('clinician reminder times are UTC and both device views mark overdue synchronization', async () => {
  const server = await createServer({ root, server: { host: '127.0.0.1', port: 0, proxy: {} } });
  let browser;
  try {
    await server.listen();
    const origin = server.resolvedUrls.local[0].replace(/\/$/, '');
    browser = await chromium.launch();
    const device = {
      device_id: 8, device_name: 'Fixture watch', device_type: 'SMARTWATCH', device_identifier: 'fixture-watch',
      current_status: 'CONNECTED', sync_timeout_minutes: 60, last_sync_at: '2020-01-01T15:22:00Z',
    };
    const reminders = [
      { notification_id: 1, title: 'Upcoming reading reminder', notification_type: 'UPCOMING_READING',
        context: { kind: 'reading', label: 'Heart Rate', at: instant }, priority: 'LOW', status: 'SENT', sent_at: instant },
      { notification_id: 2, title: 'Follow-up assigned', notification_type: 'FOLLOWUP_DUE',
        priority: 'HIGH', status: 'READ', sent_at: instant, read_at: instant, message: 'Follow-up text' },
    ];
    for (const role of ['CLINICIAN', 'PATIENT']) {
      const page = await browser.newPage({ locale: 'en-US', timezoneId: 'America/New_York' });
      await page.addInitScript(currentRole => {
        const claims = btoa(JSON.stringify({ role: currentRole, sub: '1', exp: Date.now() / 1000 + 3600 }));
        sessionStorage.setItem('vitanex.session.v1', JSON.stringify({
          role: currentRole, clinician_id: 1, patient_id: 1, access_token: `mock.${claims}.mock`,
        }));
      }, role);
      let clinicianName = 'Fixture Clinician';
      await page.route('**/*', route => {
        const url = new URL(route.request().url());
        if (url.origin !== origin) return route.abort();
        if (!url.pathname.startsWith('/api/')) return route.continue();
        const responses = {
          '/api/clinicians/me': { clinician_id: 1, account_status: 'ACTIVE' },
          '/api/clinicians/patients/1': { patient_id: 1, first_name: 'Fixture', clinician_id: 7, clinician_name: clinicianName },
          '/api/patients/me': { patient_id: 1, first_name: 'Fixture', account_status: 'ACTIVE' },
          '/api/clinicians/patients/1/devices': [device],
          '/api/patients/me/devices': [device],
          '/api/notifications': reminders,
        };
        return route.fulfill({ json: responses[url.pathname] ?? [] });
      });
      if (role === 'CLINICIAN') {
        await page.goto(`${origin}/clinician/notifications`);
        await expect(page.getByText(/Heart Rate measurement scheduled for .*3:22:00 PM UTC/)).toBeVisible();
        await expect(page.getByText('Priority: Low')).toHaveAttribute('data-tone', 'low');
        await expect(page.getByText(/Follow-up due/)).toBeVisible();
        await page.goto(`${origin}/clinician/patients/1`);
        await expect(page.getByText('Assigned clinician', { exact: true })).toBeVisible();
        await expect(page.getByText('Fixture Clinician (#7)', { exact: true })).toBeVisible();
        clinicianName = null;
        await page.reload();
        await expect(page.getByText('#7', { exact: true })).toBeVisible();
        await page.getByRole('button', { name: /Devices & Status History/ }).click();
      } else {
        await page.goto(`${origin}/patient/devices`);
      }
      await expect(page.getByText('Sync overdue', { exact: true })).toHaveAttribute('data-tone', 'warning');
      await expect(page.getByText('Fixture watch', { exact: true })).toBeVisible();
      await page.close();
    }
  } finally {
    await browser?.close();
    await server.close();
  }
});
