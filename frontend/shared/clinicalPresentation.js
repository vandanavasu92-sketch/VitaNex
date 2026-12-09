export function readableLabel(value) {
  if (value == null || value === '') return '—';
  if (value === 'REMEASURE') return 'Repeat Measurement';
  if (value === 'FOLLOWUP_DUE') return 'Follow-up due';
  if (value === 'FOLLOWUP_OVERDUE') return 'Follow-up overdue';
  return String(value).replaceAll('_', ' ').toLowerCase().replace(/^./, letter => letter.toUpperCase());
}

export function notificationMessage(notification, formatTime) {
  const { context, message } = notification;
  if (context?.kind === 'followup') {
    const label = context.type === 'REMEASURE' ? readableLabel(context.type) : context.label;
    return context.at
      ? `${label}. Due ${formatTime(context.at)}.`
      : `${label} is listed for follow-up.`;
  }
  if (context?.kind === 'reading' && context.at) {
    const scheduled = `${context.label} measurement scheduled for ${formatTime(context.at)}.`;
    return context.original_message ? `${scheduled} ${context.original_message}` : scheduled;
  }
  return message;
}

export function referenceLabel(id, name, fallback = 'Not associated') {
  if (id == null) return fallback;
  return name ? `${name} (#${id})` : `#${id}`;
}

export function isSyncOverdue(device, now = Date.now()) {
  return ['CONNECTED', 'LOW_BATTERY'].includes(device.current_status)
    && device.sync_timeout_minutes > 0
    && now - Date.parse(device.last_sync_at) > device.sync_timeout_minutes * 60_000;
}

const eventDescriptions = {
  CONNECTED: 'Device connected.',
  DISCONNECTED: 'Device disconnected.',
  RECONNECTED: 'Device reconnected.',
  LOW_BATTERY: 'The device reported a low battery.',
  SYNC_FAILURE: 'Device synchronization failed.',
  SENSOR_ERROR: 'The device reported a sensor error.',
  NOT_WORN: 'The device reported that it was not being worn.',
};

export function describeDeviceEvent(event, formatTime) {
  if (event.event_type === 'SYNC_SUCCESS') {
    const count = event.event_details?.reading_count;
    const readings = Number.isSafeInteger(count) && count >= 0
      ? ` ${count} ${count === 1 ? 'reading' : 'readings'} received.`
      : '';
    return `Synchronization succeeded at ${formatTime(event.occurred_at)}.${readings}`;
  }
  return eventDescriptions[event.event_type] ?? 'Device status event recorded.';
}
