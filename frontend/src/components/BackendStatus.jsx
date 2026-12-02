import { useEffect, useState } from "react";
import { Activity, CircleCheckBig, CircleX, LoaderCircle } from "lucide-react";
import { getHealth } from "../api/trafficApi";

function BackendStatus() {
  const [status, setStatus] = useState("checking");

  useEffect(() => {
    let isMounted = true;

    async function checkBackendHealth() {
      try {
        const data = await getHealth();

        if (isMounted) {
          const isHealthy =
            data &&
            (data.status === "Backend is running" ||
              data.status === "ok" ||
              data.status === "healthy" ||
              data.status === "success");

          setStatus(isHealthy ? "online" : "offline");
        }
      } catch {
        if (isMounted) {
          setStatus("offline");
        }
      }
    }

    checkBackendHealth();
    const intervalId = window.setInterval(checkBackendHealth, 5000);

    return () => {
      isMounted = false;
      window.clearInterval(intervalId);
    };
  }, []);

  const config =
    status === "online"
      ? { label: "Backend Online", color: "#22c55e", icon: CircleCheckBig }
      : status === "offline"
        ? { label: "Backend Offline", color: "#ef4444", icon: CircleX }
        : { label: "Checking Backend...", color: "#fbbf24", icon: LoaderCircle };

  const Icon = config.icon;

  return (
    <div
      style={{
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        gap: "8px",
        textAlign: "center",
        marginBottom: "20px",
        fontWeight: "600",
        color: config.color,
      }}
    >
      <Activity size={16} strokeWidth={2.2} className="opacity-80" />
      <Icon size={16} strokeWidth={2.2} />
      <span>{config.label}</span>
    </div>
  );
}

export default BackendStatus;
