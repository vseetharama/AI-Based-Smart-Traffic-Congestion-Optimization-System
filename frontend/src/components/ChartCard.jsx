function ChartCard({ title, subtitle, children }) {
  return (
    <div className="card h-100" style={{ background: "var(--bg-card)", border: "1px solid var(--border-color)", borderRadius: "16px", boxShadow: "var(--shadow-soft)" }}>
      <div className="card-body p-4">
        <div className="mb-3">
          <h5 className="mb-1 fw-semibold" style={{ color: "var(--text-primary)" }}>{title}</h5>
          {subtitle && <div style={{ color: "var(--text-secondary)", fontSize: "0.9rem", lineHeight: 1.5 }}>{subtitle}</div>}
        </div>
        {children}
      </div>
    </div>
  );
}

export default ChartCard;
