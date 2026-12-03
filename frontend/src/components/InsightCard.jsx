function InsightCard({ title, value, icon, subtitle, tone = "default" }) {
  const tones = {
    default: { border: "var(--border-color)", iconBg: "var(--green-soft)", iconColor: "var(--green-primary)" },
    success: { border: "var(--border-color)", iconBg: "var(--green-soft)", iconColor: "var(--green-primary)" },
    warning: { border: "var(--border-color)", iconBg: "var(--green-soft)", iconColor: "var(--green-primary)" },
    danger: { border: "var(--border-color)", iconBg: "var(--green-soft)", iconColor: "var(--green-primary)" },
    primary: { border: "var(--border-color)", iconBg: "var(--green-soft)", iconColor: "var(--green-primary)" },
    secondary: { border: "var(--border-color)", iconBg: "var(--green-soft)", iconColor: "var(--green-primary)" },
  };

  const Icon =
    typeof icon === "function" ||
    (icon &&
      typeof icon === "object" &&
      (icon.$$typeof === Symbol.for("react.forward_ref") ||
        icon.$$typeof === Symbol.for("react.memo") ||
        icon.$$typeof === Symbol.for("react.lazy")))
      ? icon
      : null;
  const activeTone = tones[tone] || tones.default;

  return (
    <div className="card h-100" style={{ background: "var(--bg-card)", border: `1px solid ${activeTone.border}`, borderRadius: "16px", boxShadow: "var(--shadow-soft)" }}>
      <div className="card-body p-3 p-md-4">
        <div className="d-flex align-items-center gap-3">
          <div style={{ width: "44px", height: "44px", borderRadius: "12px", display: "grid", placeItems: "center", background: activeTone.iconBg, color: activeTone.iconColor }}>
            {Icon ? <Icon className="h-5 w-5" /> : icon}
          </div>
          <div className="min-w-0">
            <h6 className="mb-1 fw-semibold" style={{ color: "var(--text-secondary)", fontSize: "0.9rem" }}>{title}</h6>
            <div className="fw-bold" style={{ color: "var(--text-primary)", fontSize: "1.02rem", lineHeight: 1.3 }}>{value}</div>
          </div>
        </div>
        {subtitle && <div className="mt-3" style={{ color: "var(--text-secondary)", fontSize: "0.84rem", lineHeight: 1.5 }}>{subtitle}</div>}
      </div>
    </div>
  );
}

export default InsightCard;
