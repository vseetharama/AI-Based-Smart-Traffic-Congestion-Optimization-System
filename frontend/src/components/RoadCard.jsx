import { Gauge, TimerReset, CarFront, Route } from "lucide-react";
import tokens from "../styles/tokens";
import SignalLight from "./SignalLight";

function RoadCard({ road }) {
  return (
    <div style={{
      background: tokens.card,
      border: `0.5px solid ${tokens.border}`,
      borderRadius: "16px",
      padding: "20px",
      textAlign: "center"
    }}>

      <h3>{road.name}</h3>

      <SignalLight signal={road.signal} />

      <h4 style={{
        color: road.signal === "GREEN"
          ? tokens.green
          : tokens.red
      }}>
        {road.signal}
      </h4>

      <p className="d-flex align-items-center justify-content-center gap-2"><CarFront size={16} strokeWidth={2.2} /> Current Vehicles: {road.vehicleCount ?? 0}</p>
      <p className="d-flex align-items-center justify-content-center gap-2"><Gauge size={16} strokeWidth={2.2} /> Traffic Density: {road.densityLevel || "Unknown"}</p>
      <p className="d-flex align-items-center justify-content-center gap-2"><TimerReset size={16} strokeWidth={2.2} /> Estimated Waiting: {road.estimatedWaiting ?? 0} sec</p>
      <p className="d-flex align-items-center justify-content-center gap-2"><Route size={16} strokeWidth={2.2} /> Priority: {road.priority || ""}</p>

    </div>
  );
}

export default RoadCard;