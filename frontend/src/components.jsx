/* oxlint-disable react/only-export-components -- shared display formatters live with the UI primitives */
const ICONS = {
  home: "M3 11.5 12 4l9 7.5V21a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z",
  search: "M11 4a7 7 0 1 0 4.9 12l4.1 4.1 1.1-1.1-4.1-4.1A7 7 0 0 0 11 4z",
  users: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m7-10a4 4 0 1 0 0-8 4 4 0 0 0 0 8m13 10v-2a4 4 0 0 0-3-3.87m-1-11.26a4 4 0 0 1 0 7.75",
  book: "M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5zm0 0V5.5M8 7h8",
  user: "M20 21a8 8 0 0 0-16 0m8-10a4 4 0 1 0 0-8 4 4 0 0 0 0 8",
  plus: "M12 5v14M5 12h14",
  arrow: "m9 18 6-6-6-6",
  pin: "M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0m-8 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6",
  clock: "M12 6v6l4 2m6-2a10 10 0 1 1-20 0 10 10 0 0 1 20 0",
  mic: "M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3m-7 9a7 7 0 0 0 14 0m-7 7v4m-4 0h8",
};

export function Icon({ name, size = 20 }) {
  return (
    <svg aria-hidden="true" className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <path d={ICONS[name]} />
    </svg>
  );
}

export function Button({ variant = "primary", className = "", children, ...props }) {
  return <button className={`button button--${variant} ${className}`} {...props}>{children}</button>;
}

export function Alert({ type = "error", children }) {
  if (!children) return null;
  return <div className={`alert alert--${type}`} role={type === "error" ? "alert" : "status"}>{children}</div>;
}

export function EmptyState({ icon = "book", title, text, action }) {
  return (
    <div className="empty-state">
      <span className="empty-state__icon"><Icon name={icon} size={26} /></span>
      <h3>{title}</h3>
      <p>{text}</p>
      {action}
    </div>
  );
}

export function Spinner({ label = "Loading" }) {
  return <div className="spinner-row" role="status"><span className="spinner" />{label}</div>;
}

const STATUS_LABELS = {
  REQUESTED: "Requested",
  ACCEPTED: "Awaiting payment",
  READY_FOR_HANDOVER: "Ready for handover",
  ACTIVE: "Active",
  RETURN_REQUESTED: "Return requested",
  RETURNED: "Returned",
  REJECTED: "Rejected",
  CANCELLED: "Cancelled",
  AVAILABLE: "Available",
  RESERVED: "Reserved",
  BORROWED: "Borrowed",
  UNLISTED: "Unlisted",
  ORDER_CREATED: "Order created",
  FAILED: "Failed",
  CAPTURED: "Paid",
  REFUND_PENDING: "Refund pending",
  REFUNDED: "Refunded",
  REFUND_FAILED: "Refund failed",
  PENDING: "Pending",
  VERIFIED: "Verified",
  REVERSED: "Reversed",
};

export function StatusPill({ status }) {
  return <span className={`status-pill status-pill--${status.toLowerCase()}`}>{STATUS_LABELS[status] || status}</span>;
}

export function BookCover({ title = "bookaround", coverUrl = null, compact = false }) {
  const hue = [...title].reduce((sum, char) => sum + char.charCodeAt(0), 0) % 5;
  return (
    <div className={`book-cover book-cover--${hue} ${compact ? "book-cover--compact" : ""}`}>
      {coverUrl && <img src={coverUrl} alt={`Cover of ${title}`} loading="lazy" onError={(event) => { event.currentTarget.hidden = true; }} />}
      <span className="book-cover__mark">b</span>
      <span className="book-cover__title">{title}</span>
    </div>
  );
}

export function PageHeader({ eyebrow, title, description, action }) {
  return (
    <div className="page-header">
      <div><span className="eyebrow">{eyebrow}</span><h1>{title}</h1><p>{description}</p></div>
      {action}
    </div>
  );
}

export function formatFee(value) {
  return Number(value) === 0 ? "Free" : `₹${Number(value).toLocaleString("en-IN")}`;
}

export function formatDate(value) {
  if (!value) return "—";
  const timestamp = String(value).includes("T") ? value : `${value}T00:00:00`;
  return new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" }).format(new Date(timestamp));
}
