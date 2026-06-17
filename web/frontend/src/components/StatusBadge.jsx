const LABELS = {
  pending: 'Pending',
  queued: 'Queued',
  processing: 'Processing',
  completed: 'Completed',
  failed: 'Failed',
}

export default function StatusBadge({ status }) {
  return (
    <span className={`badge badge-${status}`}>{LABELS[status] || status}</span>
  )
}
