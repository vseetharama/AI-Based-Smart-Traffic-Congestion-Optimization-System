import { Gauge, TimerReset, CarFront, Route } from "lucide-react";
import tokens from "../styles/tokens";
import SignalLight from "./SignalLight";
import { toDisplaySignalStatus } from "../utils/signalStatus";

function RoadCard({ road }) {
  const signal = toDisplaySignalStatus(road.signal);
  const signalColor =
    signal === "GREEN"
      ? tokens.green
      : signal === "AMBER" || signal === "YELLOW"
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

      <h3>{road.name}</h3>

      {/* SIGNAL COMPONENT */}
      <SignalLight signal={signal} />

      <h4 style={{
        color: signalColor
      }}>
        {signal}
      </h4>

      <p className="d-flex align-items-center justify-content-center gap-2"><CarFront size={16} strokeWidth={2.2} /> Current Vehicles: {road.vehicleCount ?? 0}</p>
      <p className="d-flex align-items-center justify-content-center gap-2"><Gauge size={16} strokeWidth={2.2} /> Traffic Density: {road.densityLevel || "Unknown"}</p>
      <p className="d-flex align-items-center justify-content-center gap-2"><TimerReset size={16} strokeWidth={2.2} /> Waiting Time: {waitingLabel}</p>
      <p className="d-flex align-items-center justify-content-center gap-2"><Route size={16} strokeWidth={2.2} /> Priority: {road.priority || ""}</p>

    </div>
  );
}

export default RoadCard;