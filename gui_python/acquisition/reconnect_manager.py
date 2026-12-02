"""Authorized, bounded, exponential-backoff reconnect manager for hardware COM ports (V1.2 P07).

Hard scientific/safety guarantees:
- Reconnect is strictly OPT-IN (disabled by default).
- NEVER falls back to simulated data under any circumstance.
- NEVER connects silently to a different COM port / wrong device.
- Revoked immediately on user Disconnect or application Shutdown.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional


@dataclass(frozen=True)
class ReconnectPolicy:
    """Explicit opt-in reconnect configuration for hardware RS485/USB links."""

    enabled: bool = False
    initial_delay_s: float = 1.0
    max_delay_s: float = 30.0
    backoff_factor: float = 2.0
    max_attempts: int = 5
    require_same_port: bool = True
    allow_simulation_fallback: bool = False

    def __post_init__(self) -> None:
        if self.allow_simulation_fallback:
            raise ValueError(
                "Simulation fallback is strictly forbidden for hardware reconnects."
            )
        if self.initial_delay_s <= 0.0:
            raise ValueError("initial_delay_s must be > 0")
        if self.max_delay_s < self.initial_delay_s:
            raise ValueError("max_delay_s must be >= initial_delay_s")
        if self.backoff_factor < 1.0:
            raise ValueError("backoff_factor must be >= 1.0")
        if self.max_attempts < 0:
            raise ValueError("max_attempts must be >= 0")


@dataclass(frozen=True)
class ReconnectAttemptRecord:
    """Audit record for a single hardware reconnect attempt."""

    attempt_number: int
    timestamp_utc: str
    target_port: str
    delay_s: float
    succeeded: bool
    reason: str = ""


class ReconnectManager:
    """Thread-safe, deterministic reconnect state machine (no internal threads, no Qt)."""

    def __init__(self, policy: Optional[ReconnectPolicy] = None) -> None:
        self._lock = threading.Lock()
        self._policy = policy or ReconnectPolicy()
        self._authorized_port: Optional[str] = None
        self._pending_retry: bool = False
        self._attempt_count: int = 0
        self._next_retry_mono: Optional[float] = None
        self._last_delay_s: float = 0.0
        self._exhausted: bool = False
        self._history: list[ReconnectAttemptRecord] = []

    @property
    def policy(self) -> ReconnectPolicy:
        with self._lock:
            return self._policy

    def set_policy(self, policy: ReconnectPolicy) -> None:
        with self._lock:
            self._policy = policy
            if not policy.enabled:
                self._pending_retry = False
                self._next_retry_mono = None

    @property
    def authorized_port(self) -> Optional[str]:
        with self._lock:
            return self._authorized_port

    @property
    def is_pending(self) -> bool:
        with self._lock:
            return self._pending_retry and not self._exhausted and self._policy.enabled

    @property
    def attempt_count(self) -> int:
        with self._lock:
            return self._attempt_count

    @property
    def is_exhausted(self) -> bool:
        with self._lock:
            return self._exhausted

    def get_history(self) -> list[ReconnectAttemptRecord]:
        with self._lock:
            return list(self._history)

    def authorize_hardware_port(self, port: str) -> None:
        """Authorize a specific hardware port for future reconnects if policy is enabled."""
        cleaned = (port or "").strip()
        if not cleaned or cleaned.upper() in ("SIM", "SIMULATION", "SIMULATED"):
            raise ValueError("Reconnect can only be authorized for a real hardware serial port.")
        with self._lock:
            self._authorized_port = cleaned
            self._attempt_count = 0
            self._pending_retry = False
            self._next_retry_mono = None
            self._exhausted = False

    def revoke(self) -> None:
        """Immediately cancel any pending reconnect (called on manual Stop or Shutdown)."""
        with self._lock:
            self._pending_retry = False
            self._next_retry_mono = None
            self._authorized_port = None
            self._attempt_count = 0
            self._exhausted = False

    def compute_backoff_delay(self, attempt_index: int) -> float:
        """Compute bounded exponential backoff for 1-based attempt_index."""
        p = self._policy
        exp = max(0, int(attempt_index) - 1)
        delay = p.initial_delay_s * (p.backoff_factor ** exp)
        return min(p.max_delay_s, delay)

    def on_unexpected_disconnect(
        self,
        port: str,
        reason: str = "",
        *,
        now_mono: Optional[float] = None,
    ) -> Optional[float]:
        """Register an unexpected hardware disconnect and return delay_s if retry is scheduled."""
        now = time.monotonic() if now_mono is None else float(now_mono)
        with self._lock:
            if not self._policy.enabled:
                self._pending_retry = False
                return None
            if not self._authorized_port:
                self._pending_retry = False
                return None
            if self._policy.require_same_port and port != self._authorized_port:
                self._pending_retry = False
                return None
            if self._policy.max_attempts > 0 and self._attempt_count >= self._policy.max_attempts:
                self._exhausted = True
                self._pending_retry = False
                return None

            next_attempt = self._attempt_count + 1
            delay = self.compute_backoff_delay(next_attempt)
            self._last_delay_s = delay
            self._next_retry_mono = now + delay
            self._pending_retry = True
            self._exhausted = False
            return delay

    def should_attempt_now(self, *, now_mono: Optional[float] = None) -> bool:
        """Return True if a scheduled reconnect attempt is due right now."""
        now = time.monotonic() if now_mono is None else float(now_mono)
        with self._lock:
            if not (self._policy.enabled and self._pending_retry and not self._exhausted):
                return False
            if self._next_retry_mono is None:
                return False
            return now >= self._next_retry_mono

    def validate_candidate_port(
        self,
        candidate_port: str,
        available_ports: Optional[list[str]] = None,
    ) -> tuple[bool, str]:
        """Ensure candidate port matches authorized hardware port and is not a wrong device."""
        with self._lock:
            if not self._policy.enabled:
                return False, "Riconnessione automatica non autorizzata dalla policy."
            if not self._authorized_port:
                return False, "Nessuna porta hardware autorizzata."
            if (candidate_port or "").strip().upper() in ("SIM", "SIMULATION", "SIMULATED"):
                return False, "Fallback a simulazione rigorosamente vietato."
            if self._policy.require_same_port and candidate_port != self._authorized_port:
                return (
                    False,
                    f"Porta '{candidate_port}' diversa dalla porta autorizzata '{self._authorized_port}'.",
                )
            if available_ports is not None and candidate_port not in available_ports:
                return False, f"Porta autorizzata '{candidate_port}' non presente tra le porte disponibili."
            return True, "OK"

    def record_attempt_result(
        self,
        *,
        succeeded: bool,
        reason: str = "",
        now_mono: Optional[float] = None,
    ) -> Optional[float]:
        """Record outcome of a reconnect attempt; returns next delay_s if another retry is scheduled."""
        now = time.monotonic() if now_mono is None else float(now_mono)
        with self._lock:
            self._attempt_count += 1
            rec = ReconnectAttemptRecord(
                attempt_number=self._attempt_count,
                timestamp_utc=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                target_port=self._authorized_port or "",
                delay_s=self._last_delay_s,
                succeeded=bool(succeeded),
                reason=reason,
            )
            self._history.append(rec)
            if len(self._history) > 200:
                self._history = self._history[-200:]

            if succeeded:
                self._attempt_count = 0
                self._pending_retry = False
                self._next_retry_mono = None
                self._exhausted = False
                return None

            if self._policy.max_attempts > 0 and self._attempt_count >= self._policy.max_attempts:
                self._exhausted = True
                self._pending_retry = False
                self._next_retry_mono = None
                return None

            next_attempt = self._attempt_count + 1
            delay = self.compute_backoff_delay(next_attempt)
            self._last_delay_s = delay
            self._next_retry_mono = now + delay
            self._pending_retry = True
            return delay
