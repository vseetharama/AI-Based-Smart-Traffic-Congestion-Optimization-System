import { Activity, BarChart3, CarFront, Clock3, Gauge, Route, TimerReset, Waypoints } from "lucide-react";
import StatsCard from "./StatsCard";

import { formatTimestamp } from "../utils/dateUtils";

function StatsPanel({ roads, status, lastUpdated, activeRoadId, currentTimer }) {
  const totalVehicles = roads.reduce((sum, road) => sum + (road.vehicleCount || 0), 0);
  const averageVehicles = roads.length ? (totalVehicles / roads.length).toFixed(1) : "0.0";
  const highestTrafficRoad = roads.reduce(
    (current, road) => {
      if (!current) return road;
      return (road.vehicleCount || 0) > (current.vehicleCount || 0) ? road : current;
    },
    null,
  );
  const highestDensity = roads.reduce(
    (current, road) => {
      const densityRank = { LOW: 1, MEDIUM: 2, HIGH: 3, UNKNOWN: 0 };
      const currentRank = densityRank[current?.densityLevel?.toUpperCase()] || 0;
      const roadRank = densityRank[road.densityLevel?.toUpperCase()] || 0;
      return roadRank > currentRank ? road : current;
    },
    null,
  );
  const hasTraffic = roads.some((road) => (road.vehicleCount || 0) > 0);
  const activeRoad = roads.find((road) => road.id === activeRoadId) || roads.find((road) => road.signal === "GREEN") || roads[0] || null;

  const summaryCards = [
    {
      title: "System Status",
      value: status === "RUNNING" ? "RUNNING" : "OFFLINE",
      icon: Activity,
      subtitle: status === "RUNNING" ? "Polling is active" : "No fresh dashboard response",
      tone: status === "RUNNING" ? "success" : "danger",
    },
    {
      title: "Active Road",
      value: activeRoad ? activeRoad.name : "No active road",
      icon: Route,
      subtitle: activeRoad ? `Signal: ${activeRoad.signal}` : "Waiting for data",
      tone: "default",
    },
    {
      title: "Current Timer",
      value: activeRoad ? `${activeRoad.timer ?? 0} sec` : "0 sec",
      icon: TimerReset,
      subtitle: activeRoad ? "Latest green-time value" : "No active timer",
      tone: "warning",
    },
    {
      title: "Highest Density",
      value: highestDensity ? highestDensity.densityLevel : "NONE",
      icon: Gauge,
      subtitle: highestDensity ? `${highestDensity.name}` : "No traffic detected",
      tone: highestDensity?.densityLevel === "HIGH" ? "danger" : "default",
    },
  ];

  const statsCards = [
    {
      title: "Total Vehicles Detected",
      value: hasTraffic ? totalVehicles : "No traffic detected",
      icon: CarFront,
      subtitle: hasTraffic ? "Sum of all road vehicle counts" : "All roads are currently idle",
      tone: hasTraffic ? "success" : "default",
    },
    {
      title: "Average Vehicles per Road",
      value: hasTraffic ? `${averageVehicles}` : "0.0",
      icon: BarChart3,
      subtitle: hasTraffic ? "Average across monitored roads" : "No vehicle activity",
      tone: "default",
    },
    {
      title: "Highest Traffic Road",
      value: highestTrafficRoad ? highestTrafficRoad.name : "None",
      icon: Route,
      subtitle: highestTrafficRoad ? `${highestTrafficRoad.vehicleCount || 0} vehicles` : "No traffic detected",
      tone: "warning",
    },
    {
      title: "Roads Being Monitored",
      value: roads.length || 0,
      icon: Waypoints,
      subtitle: "Number of roads in the dashboard",
      tone: "default",
    },
    {
      title: "Last Dashboard Update",
      value: formatTimestamp(lastUpdated),
      icon: Clock3,
      subtitle: "Newest available road timestamp",
      tone: "default",
    },
  ];

  return (
    <div style={{ marginTop: "24px", marginBottom: "24px" }}>
      <div className="card" style={{ background: "var(--bg-card)", border: "1px solid var(--border-color)", borderRadius: "16px", padding: "6px", boxShadow: "var(--shadow-soft)" }}>
        <div className="card-body" style={{ padding: "24px" }}>
          <div className="d-flex flex-column flex-lg-row justify-content-between align-items-start align-items-lg-center gap-3 mb-4">
            <div className="d-flex align-items-center gap-3">
              <div className="d-flex align-items-center justify-content-center rounded-xl" style={{ width: 36, height: 36, background: "var(--green-soft)", color: "var(--green-primary)" }}>
                <BarChart3 className="h-5 w-5" strokeWidth={2.2} />
              </div>
              <div>
                <h3 style={{ margin: 0, color: "var(--text-primary)" }}>Real-Time Statistics</h3>
                <p style={{ margin: "6px 0 0", color: "var(--text-secondary)" }}>
                  Derived from the live dashboard response and refreshed on every polling cycle.
                </p>
              </div>
            </div>
          </div>

          <div className="card mb-4" style={{ background: "var(--green-soft)", border: "1px solid var(--border-color)", borderRadius: "16px" }}>
            <div className="card-body" style={{ padding: "20px" }}>
              <div className="row g-3 align-items-center">
                <div className="col-12 col-lg-3">
                  <div style={{ fontSize: "0.9rem", color: "var(--text-secondary)" }}>System Status</div>
                  <div style={{ fontSize: "1.25rem", fontWeight: 700, color: status === "RUNNING" ? "var(--success)" : "var(--danger)" }}>{status === "RUNNING" ? "RUNNING" : "OFFLINE"}</div>
                </div>
                <div className="col-12 col-lg-3">
                  <div style={{ fontSize: "0.9rem", color: "var(--text-secondary)" }}>Active Road</div>
                  <div style={{ fontSize: "1.25rem", fontWeight: 700, color: "var(--text-primary)" }}>{activeRoad ? activeRoad.name : "No active road"}</div>
                </div>
                <div className="col-12 col-lg-3">
                  <div style={{ fontSize: "0.9rem", color: "var(--text-secondary)" }}>Current Timer</div>
                  <div style={{ fontSize: "1.25rem", fontWeight: 700, color: "var(--text-primary)" }}>{activeRoad ? `${activeRoad.timer ?? currentTimer ?? 0} sec` : "0 sec"}</div>
                </div>
                <div className="col-12 col-lg-3">
                  <div style={{ fontSize: "0.9rem", color: "var(--text-secondary)" }}>Highest Density</div>
                  <div style={{ fontSize: "1.25rem", fontWeight: 700, color: highestDensity?.densityLevel === "HIGH" ? "var(--danger)" : "var(--text-primary)" }}>{highestDensity ? highestDensity.densityLevel : "NONE"}</div>
                </div>
              </div>
            </div>
          </div>

          <div className="row g-3 mb-3">
            {summaryCards.map((card) => (
              <div key={card.title} className="col-12 col-lg-6">
                <StatsCard {...card} />
              </div>
            ))}
          </div>

          <div className="row g-3">
            {statsCards.map((card) => (
              <div key={card.title} className="col-12 col-md-6 col-xl-4">
                <StatsCard {...card} />
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export default StatsPanel;
