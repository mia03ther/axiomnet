"""
Multi-task score aggregation: per-task payouts -> EMA -> on-chain weight vector.

For every queried UID after each task:

    score_uid <- (1 - alpha) * score_uid + alpha * difficulty_multiplier * task_payout_uid

``weights()`` normalises the scores to sum to 1; that is the vector a validator passes to
``subtensor.set_weights`` (the chain applies drand commit-reveal when the subnet has
``commit_reveal_weights_enabled``). Queried UIDs that fail or don't answer decay toward 0.
A UID whose hotkey changes (deregistered and re-registered) starts again from 0.

The board never holds a NaN, an infinity or a negative score: payouts are clamped to
[0, 1] before they are folded in, and a state file with bad values is repaired on load
(a file that can't be parsed is moved aside and the validator starts from zero).
"""

from __future__ import annotations

import json
import logging
import math
import os
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence

DIFFICULTY_MULTIPLIER: Dict[str, float] = {"easy": 1.0, "medium": 1.5, "hard": 2.0}
DEFAULT_EMA_ALPHA = 0.1

logger = logging.getLogger("axiomnet.scoreboard")


def _finite_non_negative(value: object) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0
    return number if math.isfinite(number) and number > 0 else 0.0


def _check_alpha(alpha: float) -> float:
    value = float(alpha)
    if not (math.isfinite(value) and 0.0 < value <= 1.0):
        raise ValueError(f"EMA alpha must be in (0, 1], got {alpha!r}")
    return value


@dataclass
class ScoreBoard:
    """Exponential moving average of task payouts per UID."""

    alpha: float = DEFAULT_EMA_ALPHA
    scores: Dict[int, float] = field(default_factory=dict)
    hotkeys: Dict[int, str] = field(default_factory=dict)
    names: Dict[int, str] = field(default_factory=dict)
    tasks_seen: int = 0

    def __post_init__(self) -> None:
        self.alpha = _check_alpha(self.alpha)

    def update(
        self,
        task_payouts: Mapping[int, float],
        queried_uids: Iterable[int],
        hotkeys: Optional[Mapping[int, str]] = None,
        difficulty: str = "medium",
        names: Optional[Mapping[int, str]] = None,
    ) -> None:
        """Fold one task's payouts into the EMA (only for UIDs that were queried)."""
        hotkeys = hotkeys or {}
        multiplier = DIFFICULTY_MULTIPLIER.get(difficulty, 1.0)
        for uid in sorted(set(queried_uids) | set(task_payouts)):
            hotkey = hotkeys.get(uid)
            if hotkey is not None and self.hotkeys.get(uid) not in (None, hotkey):
                self.scores[uid] = 0.0  # UID now belongs to a different hotkey
            if hotkey is not None:
                self.hotkeys[uid] = hotkey
            if names and uid in names:
                self.names[uid] = names[uid]
            previous = self.scores.get(uid, 0.0)
            target = multiplier * min(1.0, _finite_non_negative(task_payouts.get(uid, 0.0)))
            self.scores[uid] = (1.0 - self.alpha) * previous + self.alpha * target
        self.tasks_seen += 1

    def sync_hotkeys(self, metagraph_hotkeys: Sequence[str]) -> List[int]:
        """Reset UIDs whose hotkey changed on chain; drop UIDs that no longer exist."""
        reset: List[int] = []
        for uid in list(self.scores):
            if uid >= len(metagraph_hotkeys):
                self.scores.pop(uid, None)
                self.hotkeys.pop(uid, None)
                self.names.pop(uid, None)
                reset.append(uid)
            elif uid in self.hotkeys and self.hotkeys[uid] != metagraph_hotkeys[uid]:
                self.scores[uid] = 0.0
                self.hotkeys[uid] = metagraph_hotkeys[uid]
                reset.append(uid)
        return reset

    def weights(self) -> Dict[int, float]:
        """Normalised weight vector (sums to 1) over UIDs with a positive score."""
        positive = {uid: s for uid, s in self.scores.items() if s > 0}
        total = sum(positive.values())
        if total <= 0:
            return {}
        return {uid: positive[uid] / total for uid in sorted(positive)}

    def leaderboard(self) -> List[Dict[str, object]]:
        weights = self.weights()
        rows = [
            {
                "uid": uid,
                "name": self.names.get(uid, f"UID-{uid}"),
                "hotkey": self.hotkeys.get(uid, ""),
                "ema_score": round(score, 6),
                "weight": round(weights.get(uid, 0.0), 6),
            }
            for uid, score in self.scores.items()
        ]
        return sorted(rows, key=lambda r: (-float(r["weight"]), int(r["uid"])))

    def to_dict(self) -> Dict[str, object]:
        return {
            "alpha": self.alpha,
            "tasks_seen": self.tasks_seen,
            "scores": {str(k): v for k, v in self.scores.items()},
            "hotkeys": {str(k): v for k, v in self.hotkeys.items()},
            "names": {str(k): v for k, v in self.names.items()},
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object], alpha: Optional[float] = None) -> "ScoreBoard":
        board = cls(alpha=_check_alpha(alpha if alpha is not None else data.get("alpha", DEFAULT_EMA_ALPHA)))  # type: ignore[arg-type]
        board.tasks_seen = max(0, int(data.get("tasks_seen", 0)))  # type: ignore[arg-type]
        raw_scores = dict(data.get("scores", {}))  # type: ignore[arg-type]
        board.scores = {int(k): _finite_non_negative(v) for k, v in raw_scores.items() if int(k) >= 0}
        board.hotkeys = {int(k): str(v) for k, v in dict(data.get("hotkeys", {})).items()}  # type: ignore[arg-type]
        board.names = {int(k): str(v) for k, v in dict(data.get("names", {})).items()}  # type: ignore[arg-type]
        return board

    def save(self, path: os.PathLike | str) -> None:
        """Atomically persist the scoreboard (survives validator restarts and crashes)."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".scoreboard-", suffix=".tmp", dir=str(target.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.to_dict(), handle, indent=2, allow_nan=False)
                handle.flush()
                os.fsync(handle.fileno())
            for attempt in range(3):  # Windows: the target can be briefly locked (AV scanners)
                try:
                    os.replace(tmp, target)
                    break
                except PermissionError:
                    if attempt == 2:
                        raise
                    time.sleep(0.2)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    @classmethod
    def load(cls, path: os.PathLike | str, alpha: float = DEFAULT_EMA_ALPHA) -> "ScoreBoard":
        alpha = _check_alpha(alpha)  # a bad --neuron.ema_alpha must fail loudly, not look like a corrupt file
        target = Path(path)
        if not target.exists():
            return cls(alpha=alpha)
        try:
            return cls.from_dict(json.loads(target.read_text(encoding="utf-8")), alpha=alpha)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            backup = target.with_name(f"{target.name}.corrupt-{int(time.time())}")
            try:
                os.replace(target, backup)
                logger.warning("scoreboard %s is unreadable (%s); moved to %s and starting from zero", target, exc, backup)
            except OSError:
                logger.warning("scoreboard %s is unreadable (%s); starting from zero", target, exc)
            return cls(alpha=alpha)
