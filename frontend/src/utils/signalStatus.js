const VALID_ROAD_IDS = new Set(["road1", "road2", "road3", "road4"]);

function normalizeSignalStatus(status) {
  return String(status || "").trim().toUpperCase();
}

export function toDisplaySignalStatus(status) {
  const normalizedStatus = normalizeSignalStatus(status);
  return normalizedStatus === "GREEN"
    || normalizedStatus === "AMBER"
    || normalizedStatus === "YELLOW"
    ? normalizedStatus
    : "RED";
}

export function resolveCurrentGreenRoad(data) {
  if (normalizeSignalStatus(data?.signal_phase) !== "GREEN") {
    return null;
  }

  if (VALID_ROAD_IDS.has(data?.current_green_road)) {
    return data.current_green_road;
  }

  const summaries = data?.road_summaries || {};
  return [...VALID_ROAD_IDS].find(
    (roadId) =>
      normalizeSignalStatus(summaries[roadId]?.signal_status) === "GREEN",
  ) || null;
}

export function resolveRoadSignalStatus(data, roadId) {
  const phase = normalizeSignalStatus(data?.signal_phase);
  const summaryStatus = toDisplaySignalStatus(
    data?.road_summaries?.[roadId]?.signal_status,
  );

  if (phase === "WAITING") {
    return "RED";
  }

  if (phase === "YELLOW" || phase === "AMBER") {
    return summaryStatus === phase ? phase : "RED";
  }

  if (phase === "GREEN") {
    return resolveCurrentGreenRoad(data) === roadId ? "GREEN" : "RED";
  }

  return summaryStatus;
}
