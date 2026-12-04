import sys
import math
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import traffic_controller as traffic_controller_module
from traffic_controller import TrafficController


ROAD_IDS = ("road1", "road2", "road3", "road4")


def make_snapshot(scores=None, durations=None, prediction_status="failure"):
    scores = scores or {}
    durations = durations or {}
    updated = datetime.now(timezone.utc)
    return {
        road_id: {
            "vehicle_count": scores.get(road_id, 0),
            "predicted_vehicle_count": scores.get(road_id, 0),
            "prediction_status": prediction_status,
            "recommended_green_time": durations.get(road_id, 40),
            "density_level": "LOW",
            "last_updated": updated,
        }
        for road_id in ROAD_IDS
    }


class TrafficControllerFairnessTests(unittest.TestCase):
    def setUp(self):
        self.controller = TrafficController(max_red_wait_seconds=120)
        self.snapshot = make_snapshot(
            scores={"road1": 10, "road2": 20, "road3": 30, "road4": 40}
        )

    def set_green_phase(self, road_id, started_at, duration):
        self.controller.current_green_road = road_id
        self.controller.current_timer = duration
        self.controller._signal_phase = "GREEN"
        self.controller._green_started_monotonic = started_at
        self.controller._green_deadline_monotonic = started_at + duration

    def published_state(self, now):
        state = {"road_summaries": {}}
        with (
            patch.object(traffic_controller_module, "controller_state", state),
            patch.object(
                traffic_controller_module,
                "controller_state_lock",
                traffic_controller_module.threading.Lock(),
            ),
        ):
            self.controller._update_controller_state(
                self.controller.current_green_road,
                self.controller.current_timer,
                self.snapshot,
                now=now,
            )
        return state

    def test_invalid_fairness_thresholds_are_rejected(self):
        invalid_thresholds = (
            float("nan"),
            float("inf"),
            float("-inf"),
            0,
            -1,
            TrafficController.MAX_ALLOWED_RED_WAIT_SECONDS + 1,
        )
        for threshold in invalid_thresholds:
            with self.subTest(threshold=threshold):
                with self.assertRaises(ValueError):
                    TrafficController(max_red_wait_seconds=threshold)

    def test_default_and_maximum_fairness_thresholds_are_accepted(self):
        self.assertEqual(
            TrafficController().max_red_wait_seconds,
            TrafficController.DEFAULT_MAX_RED_WAIT_SECONDS,
        )
        self.assertEqual(
            TrafficController(
                max_red_wait_seconds=TrafficController.MAX_ALLOWED_RED_WAIT_SECONDS
            ).max_red_wait_seconds,
            TrafficController.MAX_ALLOWED_RED_WAIT_SECONDS,
        )

    def test_normal_selection_still_uses_hybrid_score_before_threshold(self):
        self.snapshot["road2"].update({
            "vehicle_count": 10,
            "predicted_vehicle_count": 100,
            "prediction_status": "success",
        })
        self.controller._refresh_red_wait_timers(None, self.snapshot, now=0)

        selected = self.controller._select_green_road(self.snapshot, now=60)

        self.assertEqual(selected, "road2")

    def test_threshold_activates_fairness_override(self):
        self.controller._red_since_monotonic = {
            "road1": 0,
            "road2": 100,
            "road3": 100,
            "road4": 100,
        }

        selected = self.controller._select_green_road(self.snapshot, now=120)

        self.assertEqual(selected, "road1")

    def test_longest_waiting_eligible_road_is_selected_first(self):
        self.controller._red_since_monotonic = {
            "road1": 0,
            "road2": 10,
            "road3": 20,
            "road4": 100,
        }

        selected = self.controller._select_green_road(self.snapshot, now=130)

        self.assertEqual(selected, "road1")

    def test_simultaneous_deadlines_use_hybrid_score_as_tiebreaker(self):
        self.controller._red_since_monotonic = {
            road_id: 0 for road_id in ROAD_IDS
        }

        selected = self.controller._select_green_road(
            self.snapshot,
            now=30,
        )

        self.assertEqual(selected, "road4")

    def test_red_wait_timer_persists_and_resets_only_after_green_service(self):
        self.controller._refresh_red_wait_timers(None, self.snapshot, now=10)
        self.controller._refresh_red_wait_timers(None, self.snapshot, now=50)
        self.assertEqual(self.controller._red_since_monotonic["road1"], 10)
        self.assertEqual(self.controller._red_wait_seconds("road1", 50), 40)

        self.controller._refresh_red_wait_timers("road1", self.snapshot, now=60)
        self.assertNotIn("road1", self.controller._red_since_monotonic)
        self.controller._refresh_red_wait_timers("road1", self.snapshot, now=90)
        self.assertNotIn("road1", self.controller._red_since_monotonic)

        self.controller._refresh_red_wait_timers("road2", self.snapshot, now=100)
        self.assertEqual(self.controller._red_since_monotonic["road1"], 100)
        self.assertEqual(self.controller._red_wait_seconds("road1", 125), 25)

    def test_current_green_yellows_and_switches_directly_to_one_next_green(self):
        self.set_green_phase("road4", 100, 120)
        self.controller._red_since_monotonic = {
            "road1": 100,
            "road2": 100,
            "road3": 100,
        }

        phase_deadline = (
            100
            + self.controller._maximum_green_phase_seconds()
            + self.controller.YELLOW_DURATION_SECONDS
        )
        switched = self.controller._advance_signal(
            self.snapshot,
            now=phase_deadline - 0.5,
        )
        self.assertTrue(switched)
        self.assertEqual(self.controller._signal_phase, "YELLOW")
        self.assertEqual(self.controller._yellow_road, "road4")
        self.assertEqual(self.controller.current_timer, 1)

        self.assertTrue(
            self.controller._advance_signal(self.snapshot, now=phase_deadline)
        )
        self.assertEqual(self.controller._signal_phase, "GREEN")
        self.assertEqual(self.controller.current_green_road, "road3")

        state = {"road_summaries": {}}
        with (
            patch.object(traffic_controller_module, "controller_state", state),
            patch.object(
                traffic_controller_module,
                "controller_state_lock",
                traffic_controller_module.threading.Lock(),
            ),
        ):
            self.controller._update_controller_state(
                self.controller.current_green_road,
                self.controller.current_timer,
                self.snapshot,
                now=phase_deadline,
            )

        green_roads = [
            road_id
            for road_id, summary in state["road_summaries"].items()
            if summary["signal_status"] == "GREEN"
        ]
        self.assertEqual(green_roads, ["road3"])

    def test_ten_second_yellow_overlaps_the_next_green_wait_countdown(self):
        self.controller.max_red_wait_seconds = 3600
        self.set_green_phase("road1", 0, 40)
        self.controller._next_green_road = "road2"
        self.controller._red_since_monotonic = {
            "road2": 0,
            "road3": 0,
            "road4": 0,
        }

        self.assertFalse(self.controller._advance_signal(self.snapshot, now=29))
        self.assertEqual(self.controller._signal_phase, "GREEN")
        self.assertEqual(self.controller.current_timer, 11)
        state = self.published_state(now=29)
        summaries = state["road_summaries"]
        self.assertEqual(summaries["road1"]["waiting_time"], 0)
        self.assertEqual(summaries["road2"]["waiting_time"], 11)
        self.assertEqual(summaries["road4"]["waiting_time"], 63)
        self.assertEqual(summaries["road3"]["waiting_time"], 115)
        self.assertEqual(
            summaries["road1"]["signal_status"],
            "GREEN",
        )

        for now in range(30, 40):
            switched = self.controller._advance_signal(self.snapshot, now=now)
            self.assertEqual(switched, now == 30)
            self.assertEqual(self.controller._signal_phase, "YELLOW")
            self.assertEqual(self.controller.current_timer, 40 - now)
            state = self.published_state(now=now)
            summaries = state["road_summaries"]
            self.assertEqual(summaries["road1"]["signal_status"], "YELLOW")
            self.assertEqual(summaries["road2"]["signal_status"], "RED")
            self.assertEqual(summaries["road3"]["signal_status"], "RED")
            self.assertEqual(summaries["road4"]["signal_status"], "RED")
            remaining = 40 - now
            self.assertEqual(
                {
                    road_id: summaries[road_id]["waiting_time"]
                    for road_id in ROAD_IDS
                },
                {
                    "road1": 156 + remaining,
                    "road2": remaining,
                    "road3": 104 + remaining,
                    "road4": 52 + remaining,
                },
            )
            self.assertTrue(
                all(
                    summaries[road_id]["waiting_time_status"] == "estimated"
                    for road_id in ROAD_IDS
                )
            )
            self.assertNotEqual(
                self.controller._signal_phase,
                "ALL_RED",
            )
            self.assertTrue(
                any(
                    summary["signal_status"] != "RED"
                    for summary in summaries.values()
                )
            )

        self.assertTrue(self.controller._advance_signal(self.snapshot, now=40))
        self.assertEqual(self.controller._signal_phase, "GREEN")
        self.assertEqual(self.controller.current_green_road, "road2")
        self.assertEqual(
            self.controller.current_timer,
            40 + self.controller.YELLOW_DURATION_SECONDS,
        )
        state = self.published_state(now=40)
        summaries = state["road_summaries"]
        self.assertEqual(summaries["road1"]["signal_status"], "RED")
        self.assertEqual(summaries["road2"]["signal_status"], "GREEN")
        self.assertEqual(summaries["road3"]["signal_status"], "RED")
        self.assertEqual(summaries["road4"]["signal_status"], "RED")

    def test_future_estimate_is_separate_from_elapsed_red_wait(self):
        self.snapshot = make_snapshot(
            scores={"road1": 10, "road2": 20, "road3": 30, "road4": 0},
            durations={"road1": 40, "road2": 40, "road3": 60, "road4": 120},
        )
        self.controller._red_since_monotonic = {
            "road1": 90,
            "road2": 90,
            "road3": 90,
        }
        self.set_green_phase("road4", 100, 20)

        estimates = self.controller._estimate_future_wait_times(
            self.snapshot,
            current_green_road="road4",
            current_timer=20,
            now=100,
        )

        self.assertEqual(self.controller._red_wait_seconds("road2", 100), 10)
        self.assertEqual(estimates["road3"], 20)
        self.assertEqual(estimates["road2"], 58)
        self.assertNotEqual(estimates["road2"], self.controller._red_wait_seconds("road2", 100))

        state = {"road_summaries": {}}
        with (
            patch.object(traffic_controller_module, "controller_state", state),
            patch.object(
                traffic_controller_module,
                "controller_state_lock",
                traffic_controller_module.threading.Lock(),
            ),
        ):
            self.controller._update_controller_state(
                "road4",
                20,
                self.snapshot,
                now=100,
            )
        self.assertEqual(
            state["road_summaries"]["road2"]["waiting_time"],
            estimates["road2"],
        )

    def test_eta_simulation_is_bounded_and_returns_finite_values(self):
        self.controller._red_since_monotonic = {
            "road1": 0,
            "road2": 0,
            "road3": 0,
        }
        self.set_green_phase("road4", 0, 20)
        with patch.object(
            self.controller,
            "_select_by_priority",
            wraps=self.controller._select_by_priority,
        ) as select_by_priority:
            estimates = self.controller._estimate_future_wait_times(
                self.snapshot,
                current_green_road="road4",
                current_timer=20,
                now=0,
            )

        self.assertLessEqual(select_by_priority.call_count, 2 * len(ROAD_IDS))
        self.assertEqual(set(estimates), set(ROAD_IDS))
        self.assertTrue(all(math.isfinite(value) for value in estimates.values()))

    def test_eta_matches_next_road_selected_by_real_phase_transitions(self):
        self.snapshot = make_snapshot(
            scores={"road1": 10, "road2": 20, "road3": 30, "road4": 0},
            durations={"road1": 40, "road2": 40, "road3": 60, "road4": 120},
        )
        self.controller._red_since_monotonic = {
            "road1": 90,
            "road2": 90,
            "road3": 90,
        }
        self.set_green_phase("road4", 100, 20)
        estimates = self.controller._estimate_future_wait_times(
            self.snapshot,
            "road4",
            20,
            now=100,
        )

        self.assertTrue(self.controller._advance_signal(self.snapshot, now=110))
        self.assertEqual(self.controller._signal_phase, "YELLOW")
        self.assertFalse(self.controller._advance_signal(self.snapshot, now=119))
        self.assertTrue(
            self.controller._advance_signal(self.snapshot, now=120)
        )

        self.assertEqual(self.controller.current_green_road, "road3")
        self.assertEqual(estimates["road3"], 20)

    def test_estimates_are_recalculated_after_a_signal_transition(self):
        self.snapshot = make_snapshot(
            scores={"road1": 10, "road2": 20, "road3": 30, "road4": 0},
            durations={"road1": 40, "road2": 40, "road3": 60, "road4": 120},
        )
        self.controller._red_since_monotonic = {
            "road1": 90,
            "road2": 90,
            "road3": 90,
        }
        self.set_green_phase("road4", 100, 20)
        before = self.controller._estimate_future_wait_times(
            self.snapshot, "road4", 20, now=100
        )

        self.set_green_phase("road3", 120, 60)
        self.controller._refresh_red_wait_timers("road3", self.snapshot, now=120)
        after = self.controller._estimate_future_wait_times(
            self.snapshot, "road3", 60, now=120
        )

        self.assertEqual(before["road2"], 58)
        self.assertEqual(after["road2"], 60)

    def test_fairness_works_when_predictions_are_unavailable(self):
        self.snapshot["road1"].update({
            "vehicle_count": 1,
            "predicted_vehicle_count": 10000,
            "prediction_status": "failure",
        })
        self.snapshot["road2"].update({
            "vehicle_count": 50,
            "predicted_vehicle_count": 50,
            "prediction_status": "failure",
        })
        self.controller._red_since_monotonic = {
            "road1": 0,
            "road2": 110,
            "road3": 110,
            "road4": 110,
        }

        selected = self.controller._select_green_road(self.snapshot, now=120)

        self.assertEqual(self.controller._hybrid_score(self.snapshot["road1"]), 1.0)
        self.assertEqual(selected, "road1")

    def test_continuous_traffic_eventually_services_all_four_roads_fairly(self):
        self.snapshot = make_snapshot(
            scores={"road1": 1000, "road2": 5, "road3": 4, "road4": 3},
            durations={"road1": 120, "road2": 40, "road3": 40, "road4": 40},
        )
        self.controller._refresh_red_wait_timers(None, self.snapshot, now=0)
        self.assertTrue(self.controller._advance_signal(self.snapshot, now=0))
        self.assertEqual(self.controller._signal_phase, "GREEN")
        service_order = [self.controller.current_green_road]
        service_waits = [0]

        for _ in range(19):
            now = self.controller._green_deadline_monotonic
            self.assertTrue(
                self.controller._advance_signal(
                    self.snapshot,
                    now=now - self.controller.YELLOW_DURATION_SECONDS,
                )
            )
            self.assertEqual(self.controller._signal_phase, "YELLOW")
            previous_red_since = self.controller._red_since_monotonic.copy()
            now = self.controller._green_deadline_monotonic
            self.assertTrue(self.controller._advance_signal(self.snapshot, now=now))
            self.assertEqual(self.controller._signal_phase, "GREEN")
            service_order.append(self.controller.current_green_road)
            service_waits.append(
                now - previous_red_since[self.controller.current_green_road]
            )

        for road_id in ROAD_IDS:
            self.assertGreaterEqual(service_order.count(road_id), 4)
        self.assertLess(max(service_waits), 120)
        self.assertEqual(service_order[:5], list(ROAD_IDS) + ["road1"])

    def test_controller_check_gap_includes_delayed_work_and_marks_estimates_uncertain(self):
        self.controller._refresh_red_wait_timers(None, self.snapshot, now=0)
        self.controller._last_controller_check_monotonic = 10
        self.controller._record_controller_check(14.5)

        self.assertEqual(self.controller._controller_check_delay_budget(), 4.5)
        self.assertTrue({"road1", "road2", "road3", "road4"} <= self.controller._uncertain_wait_roads)
        state = {"road_summaries": {}}
        with (
            patch.object(traffic_controller_module, "controller_state", state),
            patch.object(
                traffic_controller_module,
                "controller_state_lock",
                traffic_controller_module.threading.Lock(),
            ),
        ):
            self.controller._update_controller_state(
                None,
                0,
                self.snapshot,
                now=14.5,
            )
        self.assertTrue(
            all(summary["waiting_time"] is None for summary in state["road_summaries"].values())
        )
        self.assertTrue(
            all(
                summary["waiting_time_status"] == "uncertain"
                for summary in state["road_summaries"].values()
            )
        )

    def test_slow_synchronous_logger_is_included_in_next_check_gap(self):
        clock = [0.0]
        sleep_calls = [0]

        def delayed_log(*_args):
            clock[0] += 3.0

        def fake_sleep(seconds):
            clock[0] += seconds
            sleep_calls[0] += 1
            if sleep_calls[0] == 2:
                self.controller.is_running = False

        fake_time = SimpleNamespace(
            monotonic=lambda: clock[0],
            sleep=fake_sleep,
        )
        with patch.object(
            self.controller._traffic_logger,
            "log_snapshot",
            side_effect=delayed_log,
        ), patch.object(
            traffic_controller_module,
            "time",
            fake_time,
        ), patch.object(
            traffic_controller_module,
            "road_results",
            self.snapshot,
        ), patch.object(
            traffic_controller_module,
            "road_results_lock",
            traffic_controller_module.threading.Lock(),
        ), patch.object(
            traffic_controller_module,
            "controller_state",
            {"road_summaries": {}},
        ), patch.object(
            traffic_controller_module,
            "controller_state_lock",
            traffic_controller_module.threading.Lock(),
        ):
            self.controller.start()

        self.assertEqual(self.controller._last_observed_cycle_gap_seconds, 4.0)
        self.assertEqual(self.controller._controller_check_delay_budget(), 4.0)
        self.assertTrue(
            {"road1", "road2", "road3"} <= self.controller._uncertain_wait_roads
        )

    def test_subsecond_deadline_budget_is_not_rounded_up_to_one_second(self):
        self.controller.max_red_wait_seconds = 15
        self.assertIsNone(
            self.controller._planned_green_duration(
                self.snapshot["road1"],
                {"road2": 0, "road3": 0, "road4": 0},
            )
        )
        self.assertLess(
            self.controller._maximum_green_phase_seconds(),
            self.controller.MIN_GREEN_PHASE_SECONDS,
        )

    def test_logger_preserves_unknown_waiting_time_instead_of_zero(self):
        logger = self.controller._traffic_logger
        summary = {
            "road1": {
                "waiting_time": None,
                "waiting_time_status": "uncertain",
            }
        }

        with patch.object(logger._queue, "put") as queue_put:
            logger.log_snapshot(summary)

        logged_document = queue_put.call_args.args[0]
        self.assertIsNone(logged_document["waiting_time"])
        self.assertEqual(logged_document["waiting_time_status"], "uncertain")

    def test_density_duration_is_preserved_when_deadline_budget_allows_it(self):
        road_data = dict(self.snapshot["road1"])
        road_data["recommended_green_time"] = 60

        planned = self.controller._planned_green_duration(
            road_data,
            {"road2": 0},
        )

        self.assertEqual(planned, 60)

    def test_long_allocated_green_is_preempted_before_red_wait_deadline(self):
        self.set_green_phase("road1", 0, 120)
        self.controller._red_since_monotonic = {
            "road2": 0,
            "road3": 10,
            "road4": 20,
        }

        self.assertFalse(self.controller._advance_signal(self.snapshot, now=0))
        preempt_deadline = self.controller._green_deadline_monotonic
        self.assertLess(preempt_deadline, 120)

        switched = self.controller._advance_signal(
            self.snapshot,
            now=preempt_deadline - self.controller.YELLOW_DURATION_SECONDS,
        )

        self.assertTrue(switched)
        self.assertEqual(self.controller._signal_phase, "YELLOW")
        self.assertIsNone(self.controller.current_green_road)
        self.assertTrue(
            self.controller._advance_signal(self.snapshot, now=preempt_deadline)
        )
        self.assertEqual(self.controller.current_green_road, "road2")

    def test_missing_feed_does_not_interrupt_active_green_or_publish_conflicting_state(self):
        snapshot = make_snapshot()
        snapshot["road2"]["last_updated"] = None
        snapshot["road4"]["last_updated"] = None
        available_snapshot = {
            road_id: data
            for road_id, data in snapshot.items()
            if data["last_updated"] is not None
        }
        self.set_green_phase("road4", 100, 120)
        self.controller._red_since_monotonic = {
            "road1": 100,
            "road2": 100,
            "road3": 100,
        }

        phase_deadline = (
            100
            + self.controller._maximum_green_phase_seconds(
                road_count=len(available_snapshot) + 1
            )
            + self.controller.YELLOW_DURATION_SECONDS
        )
        switched = self.controller._advance_signal(
            available_snapshot,
            now=phase_deadline - 0.5,
        )
        self.assertTrue(switched)
        self.assertEqual(self.controller._signal_phase, "YELLOW")
        self.assertEqual(self.controller._yellow_road, "road4")
        self.assertEqual(self.controller.current_timer, 1)

        state = {"road_summaries": {}}
        with (
            patch.object(traffic_controller_module, "controller_state", state),
            patch.object(
                traffic_controller_module,
                "controller_state_lock",
                traffic_controller_module.threading.Lock(),
            ),
        ):
            self.controller._update_controller_state(
                self.controller.current_green_road,
                self.controller.current_timer,
                snapshot,
                now=phase_deadline - 0.5,
                selection_snapshot=available_snapshot,
            )

        self.assertIsNone(state["current_green_road"])
        green_roads = [
            road_id
            for road_id, summary in state["road_summaries"].items()
            if summary["signal_status"] == "GREEN"
        ]
        self.assertEqual(green_roads, [])
        self.assertEqual(
            state["road_summaries"]["road2"]["signal_status"],
            "RED",
        )
        self.assertEqual(
            state["road_summaries"]["road4"]["signal_status"],
            "YELLOW",
        )
        self.assertEqual(
            state["road_summaries"]["road2"]["prediction"],
            "No Video",
        )
        self.assertIsNone(state["road_summaries"]["road2"]["waiting_time"])
        self.assertEqual(
            state["road_summaries"]["road2"]["waiting_time_status"],
            "unavailable",
        )

        check_delay = self.controller._controller_check_delay_budget()
        switched = self.controller._advance_signal(
            available_snapshot,
            now=phase_deadline + check_delay,
        )
        self.assertTrue(switched)
        self.assertEqual(self.controller._signal_phase, "GREEN")
        self.assertIn(self.controller.current_green_road, available_snapshot)
        self.assertNotEqual(self.controller.current_green_road, "road2")

        self.controller._refresh_red_wait_timers(
            self.controller.current_green_road,
            snapshot,
            now=phase_deadline + check_delay,
        )
        with (
            patch.object(traffic_controller_module, "controller_state", state),
            patch.object(
                traffic_controller_module,
                "controller_state_lock",
                traffic_controller_module.threading.Lock(),
            ),
        ):
            self.controller._update_controller_state(
                self.controller.current_green_road,
                self.controller.current_timer,
                snapshot,
                now=phase_deadline + check_delay,
                selection_snapshot=available_snapshot,
            )
        green_roads = [
            road_id
            for road_id, summary in state["road_summaries"].items()
            if summary["signal_status"] == "GREEN"
        ]
        self.assertEqual(green_roads, [self.controller.current_green_road])
        self.assertEqual(
            state["road_summaries"]["road2"]["signal_status"],
            "RED",
        )

    def test_returning_feed_preserves_red_wait_and_can_receive_fairness_priority(self):
        self.set_green_phase("road4", 90, 120)
        self.controller._red_since_monotonic = {
            "road1": 90,
            "road2": 0,
            "road3": 90,
        }
        self.snapshot["road2"]["last_updated"] = None

        self.controller._refresh_red_wait_timers("road4", self.snapshot, now=50)
        self.controller._refresh_red_wait_timers("road4", self.snapshot, now=90)
        self.assertEqual(self.controller._red_since_monotonic["road2"], 0)

        self.snapshot["road2"]["last_updated"] = datetime.now(timezone.utc)
        self.controller._refresh_red_wait_timers("road4", self.snapshot, now=99)
        self.assertEqual(self.controller._red_wait_seconds("road2", 99), 99)

        self.assertTrue(self.controller._advance_signal(self.snapshot, now=99))
        self.assertEqual(self.controller._signal_phase, "YELLOW")
        self.assertEqual(self.controller.current_timer, 10)
        preempt_deadline = self.controller._green_deadline_monotonic
        self.assertTrue(
            self.controller._advance_signal(self.snapshot, now=preempt_deadline)
        )
        self.assertEqual(self.controller.current_green_road, "road2")
        self.assertLess(self.controller._red_wait_seconds("road2", preempt_deadline), 120)
        self.assertNotIn("road2", self.controller._red_since_monotonic)

        state = {"road_summaries": {}}
        with (
            patch.object(traffic_controller_module, "controller_state", state),
            patch.object(
                traffic_controller_module,
                "controller_state_lock",
                traffic_controller_module.threading.Lock(),
            ),
        ):
            self.controller._update_controller_state(
                self.controller.current_green_road,
                self.controller.current_timer,
                self.snapshot,
                now=preempt_deadline,
            )
        green_roads = [
            road_id
            for road_id, summary in state["road_summaries"].items()
            if summary["signal_status"] == "GREEN"
        ]
        self.assertEqual(green_roads, ["road2"])


if __name__ == "__main__":
    unittest.main()
