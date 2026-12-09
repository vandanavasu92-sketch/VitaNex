import './statusBadge.css';

const planTones = { ACTIVE: 'positive', NOT_STARTED: 'neutral', EXPIRED: 'warning' };
const priorityTones = { LOW: 'low', NORMAL: 'neutral', HIGH: 'warning', URGENT: 'urgent' };

export function StatusBadge({ tone, children }) {
  return <span className="vn-status-badge" data-tone={tone ?? 'neutral'}>{children}</span>;
}

export function PlanStatusBadge({ status, children }) {
  return <StatusBadge tone={planTones[status]}>{children}</StatusBadge>;
}

export function NotificationPriority({ priority, children }) {
  return <StatusBadge tone={priorityTones[priority]}>Priority: {children}</StatusBadge>;
}
