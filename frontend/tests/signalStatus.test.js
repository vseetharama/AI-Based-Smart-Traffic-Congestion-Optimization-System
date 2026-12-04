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

test("signal statuses normalize to GREEN, YELLOW, AMBER, or RED", () => {
  assert.equal(toDisplaySignalStatus(" green "), "GREEN");
  assert.equal(toDisplaySignalStatus("AMBER"), "AMBER");
  assert.equal(toDisplaySignalStatus("YELLOW"), "YELLOW");
  assert.equal(toDisplaySignalStatus("unknown"), "RED");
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

test("YELLOW phase displays only the reported yellow road", () => {
  const data = {
    signal_phase: "YELLOW",
    current_green_road: null,
    road_summaries: {
      road1: { signal_status: "YELLOW" },
      road2: { signal_status: "RED" },
      road3: { signal_status: "RED" },
      road4: { signal_status: "RED" },
    },
  };

  assert.equal(resolveCurrentGreenRoad(data), null);
  assert.deepEqual(getStatuses(data), ["YELLOW", "RED", "RED", "RED"]);
});

test("GREEN to YELLOW to next GREEN transitions never clear all roads", () => {
  const green = {
    signal_phase: "GREEN",
    current_green_road: "road3",
    road_summaries: { road3: { signal_status: "GREEN" } },
  };
  const yellow = {
    signal_phase: "YELLOW",
    current_green_road: null,
    road_summaries: {
      road3: { signal_status: "YELLOW" },
      road4: { signal_status: "RED" },
    },
  };
  const nextGreen = {
    signal_phase: "GREEN",
    current_green_road: "road4",
    road_summaries: { road4: { signal_status: "GREEN" } },
  };

  assert.deepEqual(getStatuses(green), ["RED", "RED", "GREEN", "RED"]);
  assert.deepEqual(getStatuses(yellow), ["RED", "RED", "YELLOW", "RED"]);
  assert.deepEqual(getStatuses(nextGreen), ["RED", "RED", "RED", "GREEN"]);
  assert.equal(resolveCurrentGreenRoad(yellow), null);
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
