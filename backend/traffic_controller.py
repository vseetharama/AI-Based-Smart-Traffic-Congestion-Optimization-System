import logging
import math
import threading
from datetime import datetime, timezone
import time
from shared_state import (
    road_results,
    controller_state,
    road_results_lock,
    controller_state_lock,
)
from traffic_logger import TrafficLogger

logger = logging.getLogger(__name__)


class TrafficController:
    DEFAULT_MAX_RED_WAIT_SECONDS = 120.0
    MAX_ALLOWED_RED_WAIT_SECONDS = 3600.0
    FALLBACK_GREEN_SECONDS = 40
    MIN_GREEN_PHASE_SECONDS = 1.0
    YELLOW_DURATION_SECONDS = 10.0
    MAX_CYCLE_PROCESSING_ALLOWANCE_SECONDS = 1.0
    FLOAT_EPSILON_SECONDS = 1e-6
    ROAD_IDS = ("road1", "road2", "road3", "road4")

    def __init__(
        self,
        cycle_interval=1.0,
        max_red_wait_seconds=DEFAULT_MAX_RED_WAIT_SECONDS,
        max_cycle_processing_allowance_seconds=MAX_CYCLE_PROCESSING_ALLOWANCE_SECONDS,
    ):
        self.max_red_wait_seconds = self._validate_max_red_wait_seconds(
            max_red_wait_seconds
        )
        self.cycle_interval = self._validate_duration(
            "cycle_interval",
            cycle_interval,
            allow_zero=False,
        )
        self.max_cycle_processing_allowance_seconds = self._validate_duration(
            "max_cycle_processing_allowance_seconds",
            max_cycle_processing_allowance_seconds,
            allow_zero=True,
        )
        self.is_running = False
        self.current_green_road = None
        self.current_timer = 0
        self._lock = threading.Lock()
        self._traffic_logger = TrafficLogger()
        self._red_since_monotonic = {}
        self._green_deadline_monotonic = None
        self._green_started_monotonic = None
        self._signal_phase = "WAITING"
        self._yellow_road = None
        self._next_green_road = None
        self._last_controller_check_monotonic = None
        self._last_observed_cycle_gap_seconds = None
        self._uncertain_wait_roads = set()

    @classmethod
    def _validate_max_red_wait_seconds(cls, value):
        if isinstance(value, bool):
            raise ValueError("max_red_wait_seconds must be a finite positive number.")
        try:
            threshold = float(value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                "max_red_wait_seconds must be a finite positive number."
            ) from exc

        if (
            not math.isfinite(threshold)
            or threshold <= 0
            or threshold > cls.MAX_ALLOWED_RED_WAIT_SECONDS
        ):
            raise ValueError(
                "max_red_wait_seconds must be finite, positive, and no greater "
                f"than {cls.MAX_ALLOWED_RED_WAIT_SECONDS:g} seconds."
            )
        return threshold

    @staticmethod
    def _validate_duration(name, value, allow_zero):
        try:
            duration = float(value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"{name} must be a finite duration.") from exc
        if not math.isfinite(duration) or duration < 0 or (
            not allow_zero and duration == 0
        ):
            qualifier = "non-negative" if allow_zero else "positive"
            raise ValueError(f"{name} must be finite and {qualifier}.")
        return duration

    def _hybrid_score(self, data):
        """Hybrid Decision Engine.

        Combines current traffic and predicted traffic into a single score.
        Current traffic is weighted higher (60%) because it reflects the
        present road state and avoids overreacting to uncertain forecasts.
        Predicted traffic is weighted lower (40%) to incorporate future trends
        while keeping the controller stable and responsive.
        """
        current = data.get("vehicle_count", 0) or 0
        status = (data.get("prediction_status") or "").lower()

        if status != "success":
            # If prediction is unavailable or failed, ignore predicted traffic.
            return float(current)

        predicted = data.get("predicted_vehicle_count", 0) or 0
        return float(round(current * 0.6 + predicted * 0.4, 3))

    @staticmethod
    def _road_number(road_id):
        try:
            return int(str(road_id).replace("road", ""))
        except ValueError:
            return 0

    def _select_by_priority(self, candidates, snapshot, red_wait_seconds):
        if not candidates:
            return None

        return min(
            candidates,
            key=lambda road_id: (
                -red_wait_seconds.get(road_id, 0.0),
                -self._hybrid_score(snapshot.get(road_id, {})),
                self._road_number(road_id),
            ),
        )

    def _red_wait_seconds(self, road_id, now):
        red_since = getattr(self, "_red_since_monotonic", {}).get(road_id)
        if red_since is None:
            return 0.0
        return max(0.0, now - red_since)

    def _record_controller_check(self, now):
        previous_check = self._last_controller_check_monotonic
        self._last_controller_check_monotonic = now
        if previous_check is None:
            return

        observed_gap = max(0.0, now - previous_check)
        self._last_observed_cycle_gap_seconds = observed_gap
        configured_gap = (
            self.cycle_interval
            + self.max_cycle_processing_allowance_seconds
        )
        if observed_gap > configured_gap:
            self._uncertain_wait_roads.update(
                road_id
                for road_id in self._red_since_monotonic
                if road_id != self.current_green_road
            )

    def _transition_timer_seconds(self, now):
        if self._signal_phase != "YELLOW":
            return 0
        return math.ceil(self._remaining_green_seconds(self.current_timer, now))

    def _red_timer_exempt_road(self):
        if self._signal_phase == "YELLOW":
            return self._yellow_road
        if self._signal_phase == "GREEN":
            return self.current_green_road
        return None

    def _refresh_red_wait_timers(self, current_green_road, road_ids, now):
        red_since = getattr(self, "_red_since_monotonic", None)
        if red_since is None:
            red_since = {}
            self._red_since_monotonic = red_since

        for road_id in set(road_ids):
            if road_id == current_green_road:
                red_since.pop(road_id, None)
            else:
                red_since.setdefault(road_id, now)

    def _select_green_road(self, snapshot, exclude_road=None, now=None):
        now = time.monotonic() if now is None else now
        candidates = [
            road_id for road_id in snapshot
            if road_id != exclude_road
        ]
        red_wait_seconds = {
            road_id: self._red_wait_seconds(road_id, now)
            for road_id in candidates
        }
        return self._select_by_priority(candidates, snapshot, red_wait_seconds)

    def _recommended_green_duration(self, road_data):
        try:
            duration = int(road_data.get("recommended_green_time") or 0)
        except (TypeError, ValueError, OverflowError):
            duration = 0
        return duration if duration > 0 else self.FALLBACK_GREEN_SECONDS

    def _controller_check_delay_budget(self):
        configured_delay = (
            self.cycle_interval
            + self.max_cycle_processing_allowance_seconds
        )
        observed_delay = self._last_observed_cycle_gap_seconds
        if observed_delay is None:
            return configured_delay
        return max(configured_delay, observed_delay)

    def _next_green_transition_overhead(self):
        check_delay = self._controller_check_delay_budget()
        return self.YELLOW_DURATION_SECONDS + check_delay

    def _maximum_green_phase_seconds(self, road_count=None):
        if road_count is None:
            road_count = len(self.ROAD_IDS)
        other_roads = max(0, int(road_count) - 1)
        if other_roads == 0:
            return self.max_red_wait_seconds

        clearance_budget = other_roads * self.YELLOW_DURATION_SECONDS
        controller_checks = 1 + other_roads
        scheduling_margin = self._controller_check_delay_budget()
        available_phase_budget = (
            self.max_red_wait_seconds
            - clearance_budget
            - controller_checks * self._controller_check_delay_budget()
            - scheduling_margin
        )
        return available_phase_budget / other_roads

    def _planned_green_duration(self, road_data, red_wait_seconds):
        threshold = self._validate_max_red_wait_seconds(
            self.max_red_wait_seconds
        )
        deadline_limits = [
            threshold
            - waited
            - self._next_green_transition_overhead()
            for waited in red_wait_seconds.values()
        ]
        phase_limit = self._maximum_green_phase_seconds(
            road_count=len(red_wait_seconds) + 1
        )
        if deadline_limits:
            phase_limit = min(phase_limit, min(deadline_limits))
        if phase_limit < self.MIN_GREEN_PHASE_SECONDS:
            return None
        planned = math.floor(
            min(self._recommended_green_duration(road_data), phase_limit)
        )
        if planned < self.MIN_GREEN_PHASE_SECONDS:
            return None
        return planned

    def _preempt_for_red_deadline(self, snapshot, now):
        if self._green_deadline_monotonic is None:
            return

        remaining = self._remaining_green_seconds(self.current_timer, now)
        if remaining <= self.YELLOW_DURATION_SECONDS:
            return

        transition_overhead = self._next_green_transition_overhead()
        red_deadlines = [
            self._red_since_monotonic[road_id]
            + self.max_red_wait_seconds
            - transition_overhead
            - self.FLOAT_EPSILON_SECONDS
            for road_id in snapshot
            if road_id != self.current_green_road
            and road_id in self._red_since_monotonic
        ]
        if red_deadlines:
            deadline = min(
                self._green_deadline_monotonic,
                min(red_deadlines),
            )
            self._green_deadline_monotonic = max(
                deadline,
                now + self.YELLOW_DURATION_SECONDS,
            )

    def _remaining_green_seconds(self, current_timer, now):
        deadline = getattr(self, "_green_deadline_monotonic", None)
        if deadline is not None:
            remaining = deadline - now
            return max(0.0, remaining) if math.isfinite(remaining) else 0.0
        try:
            remaining = float(current_timer or 0)
        except (TypeError, ValueError, OverflowError):
            return 0.0
        return max(0.0, remaining) if math.isfinite(remaining) else 0.0

    def _estimate_future_wait_times(
        self,
        snapshot,
        current_green_road,
        current_timer,
        now,
        selection_snapshot=None,
    ):
        self._validate_max_red_wait_seconds(
            getattr(
                self,
                "max_red_wait_seconds",
                self.DEFAULT_MAX_RED_WAIT_SECONDS,
            )
        )
        selectable_snapshot = (
            snapshot if selection_snapshot is None else selection_snapshot
        )
        estimated_waits = {road_id: None for road_id in snapshot}
        if self._signal_phase not in ("GREEN", "YELLOW"):
            return estimated_waits

        remaining_until_next_green = self._remaining_green_seconds(
            current_timer,
            now,
        )
        next_green_road = self._next_green_road
        if next_green_road not in selectable_snapshot:
            next_green_road = self._select_green_road(
                selectable_snapshot,
                exclude_road=current_green_road or self._yellow_road,
                now=now,
            )
        if next_green_road is None:
            return estimated_waits

        estimated_waits[next_green_road] = math.ceil(
            remaining_until_next_green
        )
        if self._signal_phase == "GREEN" and current_green_road is not None:
            estimated_waits[current_green_road] = 0

        red_waits = {}
        for road_id in selectable_snapshot:
            if road_id in (next_green_road, current_green_road, self._yellow_road):
                red_waits[road_id] = 0.0
            else:
                red_waits[road_id] = (
                    self._red_wait_seconds(road_id, now)
                    + remaining_until_next_green
                )

        unserved_roads = set(selectable_snapshot)
        unserved_roads.discard(next_green_road)
        if self._signal_phase == "GREEN":
            unserved_roads.discard(current_green_road)

        first_green_duration = self._planned_green_duration(
            selectable_snapshot[next_green_road],
            {
                road_id: waited
                for road_id, waited in red_waits.items()
                if road_id != next_green_road
            },
        )
        if first_green_duration is None:
            return estimated_waits

        elapsed_until_green = (
            remaining_until_next_green
            + first_green_duration
            + self._next_green_transition_overhead()
        )
        for road_id in red_waits:
            if road_id == next_green_road:
                red_waits[road_id] = 0.0
            else:
                red_waits[road_id] += (
                    first_green_duration
                    + self._next_green_transition_overhead()
                )

        simulated_green_road = next_green_road
        max_simulation_steps = max(1, 2 * len(selectable_snapshot))

        for _ in range(max_simulation_steps):
            if not unserved_roads:
                break
            candidates = [
                road_id
                for road_id in selectable_snapshot
                if road_id != simulated_green_road
            ]
            selected_road = self._select_by_priority(candidates, snapshot, red_waits)
            if selected_road is None:
                break

            if selected_road in unserved_roads:
                estimated_waits[selected_road] = math.ceil(elapsed_until_green)
            unserved_roads.discard(selected_road)
            red_waits.pop(selected_road, None)

            selectable_red_waits = {
                road_id: red_waits[road_id]
                for road_id in selectable_snapshot
                if road_id in red_waits
            }
            green_duration = self._planned_green_duration(
                selectable_snapshot[selected_road],
                selectable_red_waits,
            )
            if green_duration is None:
                for road_id in unserved_roads:
                    estimated_waits[road_id] = None
                break

            for road_id in red_waits:
                red_waits[road_id] = (
                    0.0
                    if road_id == selected_road
                    else red_waits[road_id]
                    + green_duration
                    + self._next_green_transition_overhead()
                )
            red_waits[selected_road] = 0.0
            elapsed_until_green += (
                green_duration + self._next_green_transition_overhead()
            )
            simulated_green_road = selected_road

        return estimated_waits

    def _build_road_summaries(self, snapshot, current_green_road, current_timer):
        summaries = {}
        for road_id, data in snapshot.items():
            vehicle_count = data.get("vehicle_count", 0) or 0
            last_updated = data.get("last_updated")
            has_video = last_updated is not None

            prediction = data.get("prediction", "unknown")
            if not has_video:
                prediction = "No Video"

            summaries[road_id] = {
                "vehicle_count": vehicle_count,
                "predicted_vehicle_count": data.get("predicted_vehicle_count", 0),
                "prediction_status": data.get("prediction_status", "pending"),
                "density_score": data.get("density_score", 0.0),
                "density_level": "LOW" if not has_video else (data.get("density_level", "LOW") or "LOW"),
                "prediction": prediction,
                "recommended_green_time": data.get("recommended_green_time", 0),
                "signal_status": data.get("signal_status", "red"),
                "last_updated": last_updated,
                "remaining_time": current_timer if current_green_road == road_id else 0,
                "waiting_time": 0,
            }
        return summaries

    def _update_controller_state(
        self,
        current_green_road,
        current_timer,
        snapshot,
        now=None,
        selection_snapshot=None,
    ):
        # store controller timestamps as timezone-aware UTC ISO strings
        timestamp = datetime.now(timezone.utc).isoformat()
        now = time.monotonic() if now is None else now
        snapshot = dict(snapshot)
        for road_id in self.ROAD_IDS:
            snapshot.setdefault(road_id, {})
        all_have_video = all(
            snapshot[road_id].get("last_updated") is not None
            for road_id in self.ROAD_IDS
        )
        if selection_snapshot is None:
            selection_snapshot = snapshot
        self._refresh_red_wait_timers(
            self._red_timer_exempt_road(),
            snapshot,
            now,
        )

        processed_snapshot = {}
        for road_id, data in snapshot.items():
            processed_data = data.copy()
            if self._signal_phase == "GREEN" and road_id == current_green_road:
                signal_status = "GREEN"
            elif self._signal_phase == "YELLOW" and road_id == self._yellow_road:
                signal_status = "YELLOW"
            else:
                signal_status = "RED"
            processed_data["signal_status"] = signal_status
            processed_snapshot[road_id] = processed_data

        road_summaries = self._build_road_summaries(processed_snapshot, current_green_road, current_timer)

        # Compute hybrid scores first so priority and waiting time use the same order.
        for rid, summary in road_summaries.items():
            summary["hybrid_score"] = self._hybrid_score(processed_snapshot.get(rid, {}))

        # Non-current roads are ordered by projected wait, then traffic score.
        red_roads = [r for r in road_summaries.keys() if r != current_green_road]
        waiting_times = self._estimate_future_wait_times(
            snapshot,
            current_green_road,
            current_timer,
            now,
            selection_snapshot=selection_snapshot,
        )
        sorted_red = sorted(
            red_roads,
            key=lambda rid: (
                waiting_times.get(rid) is None,
                waiting_times.get(rid) or 0,
                -road_summaries[rid]["hybrid_score"],
                self._road_number(rid),
            ),
        )

        priorities = {}
        labels = ["NEXT GREEN", "SECOND", "THIRD"]
        for i, rid in enumerate(sorted_red):
            priorities[rid] = labels[i] if i < len(labels) else f"P{i+1}"

        if current_green_road:
            priorities[current_green_road] = "CURRENT"

        for rid, summary in road_summaries.items():
            summary["priority"] = priorities.get(rid, "")
            if self._signal_phase == "GREEN" and rid == current_green_road:
                summary["waiting_time"] = 0
                summary["waiting_time_status"] = "current"
            else:
                has_feed = snapshot.get(rid, {}).get("last_updated") is not None
                if not has_feed:
                    summary["waiting_time"] = None
                    summary["waiting_time_status"] = "unavailable"
                elif not all_have_video:
                    summary["waiting_time"] = None
                    summary["waiting_time_status"] = "uncertain"
                elif rid in self._uncertain_wait_roads:
                    summary["waiting_time"] = None
                    summary["waiting_time_status"] = "uncertain"
                elif waiting_times.get(rid) is None:
                    summary["waiting_time"] = None
                    summary["waiting_time_status"] = "uncertain"
                else:
                    summary["waiting_time"] = waiting_times[rid]
                    summary["waiting_time_status"] = "estimated"

        # Determine overall system status based on whether all roads have recent video
        # data available. If any road has no last_updated timestamp, we are still
        # waiting for video uploads. If all roads have data but controller hasn't
        # started switching, mark PROCESSING briefly; otherwise RUNNING.
        # If controller hasn't picked a green road yet but we have video, move to PROCESSING
        if not all_have_video:
            system_status = "WAITING_FOR_VIDEO"
        else:
            system_status = "RUNNING"

        with controller_state_lock:
            controller_state.update({
                "current_green_road": current_green_road,
                "current_timer": current_timer,
                "signal_phase": self._signal_phase,
                "transition_timer": self._transition_timer_seconds(now),
                "road_summaries": road_summaries,
                "timestamp": timestamp,
                "system_status": system_status,
            })

    def _start_green_phase(self, selected_road, snapshot, now):
        if selected_road not in snapshot:
            return False

        self._refresh_red_wait_timers(selected_road, snapshot, now)
        red_wait_seconds = {
            road_id: self._red_wait_seconds(road_id, now)
            for road_id in snapshot
            if road_id != selected_road
        }
        planned_duration = self._planned_green_duration(
            snapshot[selected_road],
            red_wait_seconds,
        )
        if planned_duration is None:
            planned_duration = int(self.MIN_GREEN_PHASE_SECONDS)
            self._uncertain_wait_roads.update(red_wait_seconds)
            logger.warning(
                "Fairness deadline budget exhausted; using minimum green phase for %s",
                selected_road,
            )

        self.current_green_road = selected_road
        # This shared deadline covers the allocated GREEN and its final YELLOW overlap.
        self.current_timer = math.ceil(
            planned_duration + self.YELLOW_DURATION_SECONDS
        )
        self._green_started_monotonic = now
        self._green_deadline_monotonic = now + self.current_timer
        self._signal_phase = "GREEN"
        self._yellow_road = None
        self._uncertain_wait_roads.discard(selected_road)
        self._next_green_road = self._select_green_road(
            snapshot,
            exclude_road=selected_road,
            now=now,
        )
        return True

    def _advance_signal(self, snapshot, now=None):
        now = time.monotonic() if now is None else now
        self._refresh_red_wait_timers(
            self._red_timer_exempt_road(),
            snapshot,
            now,
        )

        if self._signal_phase == "GREEN" and self.current_green_road is not None:
            if self._green_deadline_monotonic is None:
                self._green_started_monotonic = now
                self._green_deadline_monotonic = now + max(
                    0.0,
                    float(self.current_timer or 0),
                )
            elif self._green_started_monotonic is None:
                self._green_started_monotonic = (
                    self._green_deadline_monotonic
                    - max(0.0, float(self.current_timer or 0))
                )

            maximum_green = self._maximum_green_phase_seconds(
                road_count=len(snapshot)
                + int(self.current_green_road not in snapshot)
            )
            if maximum_green < self.MIN_GREEN_PHASE_SECONDS:
                self._green_deadline_monotonic = min(
                    self._green_deadline_monotonic,
                    self._green_started_monotonic
                    + self.YELLOW_DURATION_SECONDS,
                )
                self._uncertain_wait_roads.update(
                    road_id
                    for road_id in snapshot
                    if road_id != self.current_green_road
                )
            else:
                phase_deadline = (
                    self._green_started_monotonic
                    + maximum_green
                    + self.YELLOW_DURATION_SECONDS
                )
                self._green_deadline_monotonic = min(
                    self._green_deadline_monotonic,
                    phase_deadline,
                )

            self._preempt_for_red_deadline(snapshot, now)
            remaining = self._remaining_green_seconds(self.current_timer, now)
            if remaining > self.YELLOW_DURATION_SECONDS:
                self.current_timer = math.ceil(remaining)
                return False

            if remaining > 0:
                self._yellow_road = self.current_green_road
                self.current_green_road = None
                self._signal_phase = "YELLOW"
                self.current_timer = math.ceil(remaining)
                return True

            selected_road = self._next_green_road
            if selected_road not in snapshot:
                selected_road = self._select_green_road(
                    snapshot,
                    exclude_road=self.current_green_road,
                    now=now,
                )
            if selected_road is None and self.current_green_road in snapshot:
                selected_road = self.current_green_road
            if selected_road is None:
                self.current_timer = 0
                return False
            return self._start_green_phase(selected_road, snapshot, now)

        elif self._signal_phase == "YELLOW":
            remaining = self._remaining_green_seconds(self.current_timer, now)
            if remaining > 0:
                self.current_timer = math.ceil(remaining)
                return False

            selected_road = self._next_green_road
            if selected_road not in snapshot:
                selected_road = self._select_green_road(
                    snapshot,
                    exclude_road=self._yellow_road,
                    now=now,
                )
            if selected_road is None and self._yellow_road in snapshot:
                selected_road = self._yellow_road
            if selected_road is None:
                self.current_timer = 0
                return False
            return self._start_green_phase(selected_road, snapshot, now)

        elif self._signal_phase == "WAITING":
            if not snapshot:
                return False
            selected_road = self._select_green_road(snapshot, now=now)
            if selected_road is None:
                return False
            return self._start_green_phase(selected_road, snapshot, now)

        return False

    def start(self):
        self.is_running = True
        self.current_green_road = None
        self.current_timer = 0
        self._red_since_monotonic = {}
        self._green_deadline_monotonic = None
        self._green_started_monotonic = None
        self._signal_phase = "WAITING"
        self._yellow_road = None
        self._next_green_road = None
        self._last_controller_check_monotonic = None
        self._last_observed_cycle_gap_seconds = None
        self._uncertain_wait_roads = set()
        logger.info("TrafficController started")

        while self.is_running:
            try:
                now = time.monotonic()
                self._record_controller_check(now)
                with road_results_lock:
                    snapshot = {road_id: data.copy() for road_id, data in road_results.items()}

                for road_id in self.ROAD_IDS:
                    snapshot.setdefault(road_id, {})

                available_snapshot = {
                    road_id: data
                    for road_id, data in snapshot.items()
                    if data.get("last_updated") is not None
                }
                all_have_video = all(
                    snapshot[road_id].get("last_updated") is not None
                    for road_id in self.ROAD_IDS
                )

                if self._signal_phase == "WAITING" and not available_snapshot:
                    self._update_controller_state(
                        None,
                        0,
                        snapshot,
                        now=now,
                        selection_snapshot=available_snapshot,
                    )
                    continue

                switched = self._advance_signal(available_snapshot, now=now)
                self._refresh_red_wait_timers(
                    self._red_timer_exempt_road(),
                    snapshot,
                    now,
                )
                if switched:
                    logger.info(
                        "Traffic signal phase changed to %s",
                        self._signal_phase,
                    )
                elif self._signal_phase == "GREEN":
                    logger.info(
                        "Keeping %s green for %s more seconds",
                        self.current_green_road,
                        self.current_timer,
                    )

                self._update_controller_state(
                    self.current_green_road,
                    self.current_timer,
                    snapshot,
                    now=now,
                    selection_snapshot=available_snapshot,
                )
                with controller_state_lock:
                    road_summaries = controller_state.get("road_summaries", {})
                    system_status = controller_state.get("system_status", "WAITING_FOR_VIDEO")
                # Only log snapshots to the persistent store once the system is RUNNING
                if system_status == "RUNNING":
                    self._traffic_logger.log_snapshot(road_summaries, self.current_green_road, self.current_timer)
            except Exception as e:
                logger.error("TrafficController error: %s", e)
            finally:
                time.sleep(self.cycle_interval)

    def stop(self):
        self.is_running = False
        logger.info("TrafficController stopped")

    def close(self, timeout=5):
        return self._traffic_logger.shutdown(timeout=timeout)

    @property
    def logger_failure_status(self):
        return self._traffic_logger.failure_status

    @property
    def logger_readiness_status(self):
        return self._traffic_logger.readiness_status
