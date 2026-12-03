function StatsCard({ title, value, icon, subtitle, tone = "default" }) {
  const tones = {
    default: {
      iconBg: "var(--green-soft)",
      iconColor: "var(--green-primary)",
      border: "var(--border-color)",
    },
    success: {
      iconBg: "var(--green-soft)",
      iconColor: "var(--green-primary)",
      border: "var(--border-color)",
    },
    warning: {
      iconBg: "var(--green-soft)",
      iconColor: "var(--green-primary)",
      border: "var(--border-color)",
    },
    danger: {
      iconBg: "var(--green-soft)",
      iconColor: "var(--green-primary)",
      border: "var(--border-color)",
    },
  };

  const selectedTone = tones[tone] || tones.default;
  const Icon =
    typeof icon === "function" ||
    (icon &&
      typeof icon === "object" &&
      (icon.$$typeof === Symbol.for("react.forward_ref") ||
        icon.$$typeof === Symbol.for("react.memo") ||
        icon.$$typeof === Symbol.for("react.lazy")))
      ? icon
      : null;

  return (
    <div
      className="card"
      style={{
        background: "var(--bg-card)",
        border: `1px solid ${selectedTone.border}`,
        borderRadius: "18px",
        boxShadow: "var(--shadow-soft)",
        color: "var(--text-primary)",
      }}
    >
      <div className="card-body" style={{ padding: "20px" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
          <div
            style={{
              width: "44px",
              height: "44px",
              borderRadius: "12px",
              display: "grid",
              placeItems: "center",
              background: selectedTone.iconBg,
              color: selectedTone.iconColor,
            }}
          >
            {Icon ? <Icon className="h-5 w-5" /> : icon}
          </div>
          <div style={{ minWidth: 0 }}>
            <h6 style={{ margin: 0, fontSize: "0.9rem", color: "var(--text-secondary)" }}>{title}</h6>
            <div style={{ marginTop: "6px", fontSize: "1.1rem", fontWeight: 700, color: "var(--text-primary)" }}>
              {value}
            </div>
            {subtitle && (
              <small style={{ color: "var(--text-secondary)", display: "block", marginTop: "4px" }}>{subtitle}</small>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export default StatsCard;
