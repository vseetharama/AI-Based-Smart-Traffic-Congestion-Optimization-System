import { AlertCircle, CircleCheckBig, Info } from "lucide-react";

function StatusBanner({ type = "info", title, message, children }) {
  const baseStyle = {
    borderRadius: "16px",
    padding: "16px 20px",
    marginTop: "20px",
    marginBottom: "10px",
    border: "1px solid var(--border-color)",
    background: "var(--bg-card)",
    color: "var(--text-primary)",
    textAlign: "left",
  };

  const typeStyles = {
    success: { borderColor: "rgba(41, 157, 101, 0.28)", background: "rgba(232, 242, 236, 0.75)", color: "var(--success)" },
    error: { borderColor: "rgba(217, 72, 72, 0.28)", background: "rgba(217, 72, 72, 0.08)", color: "var(--danger)" },
    info: { borderColor: "rgba(57, 119, 168, 0.28)", background: "rgba(57, 119, 168, 0.08)", color: "var(--info)" },
  };

  const iconMap = {
    success: CircleCheckBig,
    error: AlertCircle,
    info: Info,
  };

  const Icon = iconMap[type] || iconMap.info;

  return (
    <div style={{ ...baseStyle, ...(typeStyles[type] || typeStyles.info) }}>
      <div style={{ display: "flex", alignItems: "center", gap: "10px", marginBottom: title || message ? "8px" : "0" }}>
        <Icon size={18} strokeWidth={2.4} />
        {title && <strong>{title}</strong>}
      </div>
      {message && <div style={{ color: "var(--text-secondary)" }}>{message}</div>}
      {children}
    </div>
  );
}

export default StatusBanner;
