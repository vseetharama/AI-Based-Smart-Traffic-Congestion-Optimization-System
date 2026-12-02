// RoadCard.jsx → SINGLE ROAD DISPLAY CARD

import tokens from "../styles/tokens";
import SignalLight from "./SignalLight";
import { toDisplaySignalStatus } from "../utils/signalStatus";

function RoadCard({ road }) {
  const signal = toDisplaySignalStatus(road.signal);
  const signalColor =
    signal === "GREEN"
      ? tokens.green
      : signal === "AMBER"
        ? tokens.amber
        : tokens.red;
  const waitingLabel = road.waitingTimeStatus === "current"
    ? "0 sec (currently GREEN)"
    : road.waitingTimeStatus === "estimated" && Number.isFinite(road.estimatedWaiting)
      ? `~${road.estimatedWaiting} sec (estimate)`
      : road.waitingTimeStatus === "uncertain"
        ? "Uncertain"
        : "Unavailable";

  return (
    <div style={{
      background: tokens.card,
      border: `0.5px solid ${tokens.border}`,
      borderRadius: "16px",
      padding: "20px",
      textAlign: "center"
    }}>

      {/* ROAD NAME */}
      <h3>{road.name}</h3>

      {/* SIGNAL COMPONENT */}
      <SignalLight signal={signal} />

      {/* SIGNAL TEXT */}
      <h4 style={{
        color: signalColor
      }}>
        {signal}
      </h4>

      <p>🚗 Current Vehicles: {road.vehicleCount ?? 0}</p>
      <p>📈 Traffic Density: {road.densityLevel || "Unknown"}</p>
      <p>⏳ Waiting Time: {waitingLabel}</p>
      <p>🏷 Priority: {road.priority || ""}</p>

    </div>
  );
}

export default RoadCard;