import assert from "node:assert/strict";
import test from "node:test";
import {
  resolveCurrentGreenRoad,
  resolveRoadSignalStatus,
  toDisplaySignalStatus,
} from "../src/utils/signalStatus.js";

const ROAD_IDS = ["road1", "road2", "road3", "road4"];

function getStatuses(data) {
  return ROAD_IDS.map((roadId) => resolveRoadSignalStatus(data, roadId));
}

test("signal statuses normalize to GREEN, AMBER, or RED", () => {
  assert.equal(toDisplaySignalStatus(" green "), "GREEN");
  assert.equal(toDisplaySignalStatus("AMBER"), "AMBER");
  assert.equal(toDisplaySignalStatus("ALL_RED"), "RED");
  assert.equal(toDisplaySignalStatus("WAITING"), "RED");
  assert.equal(toDisplaySignalStatus(null), "RED");
});

test("GREEN phase displays only the active road as green", () => {
  const data = {
    signal_phase: "GREEN",
    current_green_road: "road2",
    road_summaries: {
      road1: { signal_status: "RED" },
      road2: { signal_status: "GREEN" },
      road3: { signal_status: "RED" },
      road4: { signal_status: "RED" },
    },
  };

  assert.equal(resolveCurrentGreenRoad(data), "road2");
  assert.deepEqual(getStatuses(data), ["RED", "GREEN", "RED", "RED"]);
});

test("AMBER phase displays the reported amber road, never the previous green", () => {
  const data = {
    signal_phase: "AMBER",
    current_green_road: null,
    road_summaries: {
      road1: { signal_status: "AMBER" },
      road2: { signal_status: "RED" },
      road3: { signal_status: "RED" },
      road4: { signal_status: "RED" },
    },
  };

  assert.equal(resolveCurrentGreenRoad(data), null);
  assert.deepEqual(getStatuses(data), ["AMBER", "RED", "RED", "RED"]);
});

test("ALL_RED phase forces all four roads red even if summaries are stale", () => {
  const data = {
    signal_phase: "ALL_RED",
    current_green_road: null,
    road_summaries: {
      road1: { signal_status: "GREEN" },
      road2: { signal_status: "AMBER" },
      road3: { signal_status: "RED" },
      road4: { signal_status: "GREEN" },
    },
  };

  assert.equal(resolveCurrentGreenRoad(data), null);
  assert.deepEqual(getStatuses(data), ["RED", "RED", "RED", "RED"]);
});

test("GREEN to AMBER to ALL_RED to GREEN transitions do not retain green", () => {
  const green = {
    signal_phase: "GREEN",
    current_green_road: "road3",
    road_summaries: { road3: { signal_status: "GREEN" } },
  };
  const amber = {
    signal_phase: "AMBER",
    current_green_road: null,
    road_summaries: { road3: { signal_status: "AMBER" } },
  };
  const allRed = {
    signal_phase: "ALL_RED",
    current_green_road: null,
    road_summaries: {},
  };
  const nextGreen = {
    signal_phase: "GREEN",
    current_green_road: "road4",
    road_summaries: { road4: { signal_status: "GREEN" } },
  };

  assert.deepEqual(getStatuses(green), ["RED", "RED", "GREEN", "RED"]);
  assert.deepEqual(getStatuses(amber), ["RED", "RED", "AMBER", "RED"]);
  assert.deepEqual(getStatuses(allRed), ["RED", "RED", "RED", "RED"]);
  assert.deepEqual(getStatuses(nextGreen), ["RED", "RED", "RED", "GREEN"]);
  assert.equal(resolveCurrentGreenRoad(amber), null);
  assert.equal(resolveCurrentGreenRoad(allRed), null);
  assert.equal(resolveCurrentGreenRoad(nextGreen), "road4");
});

test("GREEN phase can recover the active road from summaries", () => {
  const data = {
    signal_phase: "GREEN",
    current_green_road: "road5",
    road_summaries: {
      road1: { signal_status: "RED" },
      road2: { signal_status: "GREEN" },
      road3: { signal_status: "RED" },
      road4: { signal_status: "RED" },
    },
  };

  assert.equal(resolveCurrentGreenRoad(data), "road2");
  assert.deepEqual(getStatuses(data), ["RED", "GREEN", "RED", "RED"]);
});
