"""
Multi-epoch stress tests and the dTAO revenue calculator.

Both stress tests are *computed*, not scripted:

* ``run_sybil_stress_test`` feeds generated submissions through the real validator scorer
  (``score_epoch_submissions``) every epoch and books the resulting payouts as TAO.
* ``run_weight_copy_stress_test`` runs honest validators with the real ``ScoreBoard`` EMA
  and measures a weight copier's agreement with consensus (a VTrust proxy).

Their assumptions are explicit parameters and are returned with the results, so the
charts can be read as "what the mechanism does under these assumptions" - not as
forecasts of real TAO income.
"""

from __future__ import annotations

import random
import re
import statistics
from typing import Dict, List

from axiomnet.benchmarks import load_benchmarks
from axiomnet.miner.prover import NeuroSymbolicProver, build_adversarial_persona_proof
from axiomnet.validator.reward import RUNNER_UP_POOL, MinerSubmission, score_epoch_submissions
from axiomnet.validator.scoreboard import ScoreBoard
from axiomnet.verifier.anti_cheat import compute_commitment
from axiomnet.verifier.mutator import mutate_theorem


def _sybil_variant(honest_proof: str, k: int) -> str:
    """A disguised copy: renamed variables, a comment and k % 3 no-op `skip` lines."""
    header, sep, body = honest_proof.partition(":= by")
    names = [n for group in re.findall(r"\(([A-Za-z_][\w' ]*?)\s*:\s*Nat\)", header) for n in group.split()]
    for name in names:
        header = re.sub(rf"(?<![\w']){re.escape(name)}(?![\w'])", f"{name}_s{k}", header)
    padding = "".join("\n  skip" for _ in range(k % 3))
    return f"-- sybil clone #{k}\n{header}{sep}{padding}{body}"


def run_sybil_stress_test(
    epochs: int = 20,
    sybil_clones: int = 10,
    epoch_emission_tao: float = 1.0,
    reg_burn_per_uid_tao: float = 0.25,
    prune_every_epochs: int = 10,
    seed: int = 7,
) -> Dict[str, object]:
    """
    Honest prover vs. verbose prover vs. a farm of ``sybil_clones`` copycat hotkeys.

    Assumption (enforced by commit-reveal): a copier only obtains a proof after it was
    revealed, so its commitments arrive later than the original's. Clones of a zero-score
    UID are pruned by registration pressure and must be re-registered every
    ``prune_every_epochs`` epochs to keep the farm alive.
    """
    epochs = max(5, min(60, int(epochs)))
    sybil_clones = max(1, min(50, int(sybil_clones)))
    rng = random.Random(seed)
    catalog = load_benchmarks()
    prover = NeuroSymbolicProver()

    honest_cum = -reg_burn_per_uid_tao
    bloated_cum = -reg_burn_per_uid_tao
    sybil_burn = sybil_clones * reg_burn_per_uid_tao
    sybil_income = 0.0
    series: List[Dict[str, float]] = []
    statuses: Dict[str, int] = {}

    for ep in range(1, epochs + 1):
        bench = catalog[(ep - 1) % len(catalog)]
        mutated = mutate_theorem(bench.id, bench.lean_statement, epoch=ep, hotkey_salt="stress-lab")
        task_id = f"stress-{ep}-{mutated.signature_hash}"
        stmt = mutated.lean_statement
        honest_proof = prover.solve(stmt, prefer_cli=False).proof_code
        honest_latency = rng.uniform(0.8, 1.4)

        entries = [
            (0, "honest", "5HonestHotkey", honest_proof, honest_latency),
            (1, "bloated", "5BloatedHotkey",
             build_adversarial_persona_proof("bloated_prover", stmt, honest_proof), rng.uniform(1.5, 2.5)),
        ]
        for k in range(sybil_clones):
            entries.append(
                (2 + k, "sybil", f"5SybilHotkey{k:03d}", _sybil_variant(honest_proof, k),
                 honest_latency + rng.uniform(0.05, 1.0))
            )

        submissions = []
        for uid, role, hotkey, code, latency in entries:
            salt = f"{task_id}-{uid}"
            submissions.append(
                MinerSubmission(
                    uid=uid, miner_name=role, miner_hotkey=hotkey,
                    commitment=compute_commitment(code, hotkey, salt, task_id),
                    commit_timestamp=latency, proof_code=code, salt=salt, strategy=role,
                )
            )
        scored = score_epoch_submissions(submissions, expected_statement=stmt, prefer_cli=False, task_id=task_id)

        for m in scored:
            role = "sybil" if m.uid >= 2 else m.miner_name
            statuses[f"{role}:{m.status}"] = statuses.get(f"{role}:{m.status}", 0) + 1
            if m.uid == 0:
                honest_cum += epoch_emission_tao * m.normalized_weight
            elif m.uid == 1:
                bloated_cum += epoch_emission_tao * m.normalized_weight
            else:
                sybil_income += epoch_emission_tao * m.normalized_weight
        if prune_every_epochs and ep % prune_every_epochs == 0:
            sybil_burn += sybil_clones * reg_burn_per_uid_tao  # re-register pruned zero-score UIDs

        series.append(
            {
                "epoch": ep,
                "honest_net_tao": round(honest_cum, 4),
                "bloated_net_tao": round(bloated_cum, 4),
                "sybil_net_tao": round(sybil_income - sybil_burn, 4),
            }
        )

    sybil_net = sybil_income - sybil_burn
    return {
        "params": {
            "epochs": epochs,
            "sybil_clones": sybil_clones,
            "epoch_emission_tao": epoch_emission_tao,
            "reg_burn_per_uid_tao": reg_burn_per_uid_tao,
            "prune_every_epochs": prune_every_epochs,
            "assumption": "copies can only be committed after the original is revealed (commit-reveal)",
            "scorer": "axiomnet.validator.reward.score_epoch_submissions (structural verifier for speed)",
        },
        "summary": {
            "honest_final_net_tao": round(honest_cum, 4),
            "bloated_final_net_tao": round(bloated_cum, 4),
            "sybil_income_tao": round(sybil_income, 4),
            "sybil_burn_tao": round(sybil_burn, 4),
            "sybil_final_net_tao": round(sybil_net, 4),
            "sybil_profitability": "NEGATIVE_EV" if sybil_net < 0 else "POSITIVE_EV",
            "status_counts": statuses,
            "residual_risk": (
                f"Distinct-but-padded variants are not duplicates; together they can earn at most the "
                f"{RUNNER_UP_POOL:.0%} runner-up pool of a task, whatever the number of hotkeys."
            ),
        },
        "series": series,
    }


def _task_payouts(skills: List[float], rng: random.Random) -> Dict[int, float]:
    """One task: each miner solves with probability = skill; shortest solver (random) wins."""
    solvers = [j for j, p in enumerate(skills) if rng.random() < p]
    if not solvers:
        return {}
    winner = rng.choices(solvers, weights=[skills[j] for j in solvers])[0]
    others = [j for j in solvers if j != winner]
    payouts = {winner: 1.0 - (RUNNER_UP_POOL if others else 0.0)}
    for j in others:
        payouts[j] = RUNNER_UP_POOL / len(others)
    return payouts


def _vector(weights: Dict[int, float], n: int) -> List[float]:
    return [weights.get(j, 0.0) for j in range(n)]


def _agreement(w: List[float], consensus: List[float]) -> float:
    return sum(min(a, b) for a, b in zip(w, consensus))


def run_weight_copy_stress_test(
    epochs: int = 20,
    enable_drand: bool = True,
    reveal_delay_epochs: int = 3,
    n_miners: int = 8,
    n_validators: int = 3,
    miner_churn: float = 0.15,
    ema_alpha: float = 0.3,
    seed: int = 11,
) -> Dict[str, object]:
    """
    Honest validators (real ``ScoreBoard`` EMA over their own tasks) vs. a weight copier.

    * consensus = per-miner median of honest weight vectors (Yuma-like), renormalised;
    * VTrust proxy = sum_j min(w_j, consensus_j);
    * without commit-reveal the copier submits the freshest visible consensus;
      with drand commit-reveal it only sees weights ``reveal_delay_epochs`` later;
    * miners improve / get replaced with probability ``miner_churn`` per epoch.
    """
    epochs = max(5, min(60, int(epochs)))
    rng = random.Random(seed)
    skills = [rng.uniform(0.15, 0.95) for _ in range(n_miners)]
    boards = [ScoreBoard(alpha=ema_alpha) for _ in range(n_validators)]
    history: List[List[float]] = []
    series: List[Dict[str, float]] = []
    lag = reveal_delay_epochs if enable_drand else 0

    for ep in range(1, epochs + 1):
        for j in range(n_miners):
            if rng.random() < miner_churn:
                skills[j] = rng.uniform(0.15, 0.95)
        vectors = []
        for board in boards:
            board.update(_task_payouts(skills, rng), queried_uids=range(n_miners))
            vectors.append(_vector(board.weights(), n_miners))
        median = [statistics.median(v[j] for v in vectors) for j in range(n_miners)]
        total = sum(median) or 1.0
        consensus = [m / total for m in median]
        history.append(consensus)

        honest_vtrust = statistics.mean(_agreement(v, consensus) for v in vectors)
        copied = history[-1 - lag] if len(history) > lag else [0.0] * n_miners
        copier_vtrust = _agreement(copied, consensus)
        series.append(
            {
                "epoch": ep,
                "honest_vtrust": round(honest_vtrust, 4),
                "copier_vtrust": round(copier_vtrust, 4),
                "honest_dividend_index": round(honest_vtrust, 4),
                "copier_dividend_index": round(copier_vtrust, 4),
            }
        )

    honest_avg = statistics.mean(s["honest_vtrust"] for s in series)
    copier_avg = statistics.mean(s["copier_vtrust"] for s in series)
    return {
        "params": {
            "epochs": epochs,
            "enable_drand": enable_drand,
            "reveal_delay_epochs": reveal_delay_epochs,
            "n_miners": n_miners,
            "n_validators": n_validators,
            "miner_churn": miner_churn,
            "ema_alpha": ema_alpha,
            "model": "VTrust proxy = sum_j min(w_j, consensus_j); consensus = per-miner median",
        },
        "summary": {
            "honest_final_vtrust": series[-1]["honest_vtrust"],
            "copier_final_vtrust": series[-1]["copier_vtrust"],
            "honest_avg_vtrust": round(honest_avg, 4),
            "copier_avg_vtrust": round(copier_avg, 4),
            "copier_edge_vs_honest": round(copier_avg - honest_avg, 4),
            "defense_status": "DRAND_TIMELOCK_ACTIVE" if enable_drand else "VULNERABLE_WITHOUT_DRAND",
        },
        "series": series,
    }


def compute_dtao_flywheel(
    protocols_count: int = 40,
    monthly_prs_per_protocol: int = 25,
    fee_per_pr_usd: float = 18.0,
    buyback_ratio: float = 0.70,
    alpha_price_usd: float = 1.25,
    manual_audit_cost_usd: float = 50000.0,
    manual_audits_per_year: int = 2,
) -> Dict[str, object]:
    """Illustrative revenue model: external fees -> Alpha buyback + miner bounty pool."""
    protocols_count = max(1, min(10000, int(protocols_count)))
    monthly_prs_per_protocol = max(1, min(1000, int(monthly_prs_per_protocol)))
    fee_per_pr_usd = max(0.5, min(5000.0, float(fee_per_pr_usd)))
    buyback_ratio = max(0.1, min(0.95, float(buyback_ratio)))
    alpha_price_usd = max(0.01, float(alpha_price_usd))

    monthly_verifications = protocols_count * monthly_prs_per_protocol
    monthly_revenue_usd = monthly_verifications * fee_per_pr_usd
    monthly_buyback_usd = monthly_revenue_usd * buyback_ratio
    monthly_bounty_usd = monthly_revenue_usd * (1.0 - buyback_ratio)
    yearly_cost_per_protocol = monthly_prs_per_protocol * fee_per_pr_usd * 12.0
    manual_yearly = max(1.0, manual_audit_cost_usd * max(1, manual_audits_per_year))
    savings_pct = max(0.0, 100.0 * (1.0 - yearly_cost_per_protocol / manual_yearly))

    return {
        "inputs": {
            "protocols_count": protocols_count,
            "monthly_prs_per_protocol": monthly_prs_per_protocol,
            "fee_per_pr_usd": fee_per_pr_usd,
            "buyback_ratio": buyback_ratio,
            "alpha_price_usd": alpha_price_usd,
            "manual_audit_cost_usd": manual_audit_cost_usd,
            "manual_audits_per_year": manual_audits_per_year,
        },
        "metrics": {
            "monthly_verifications": monthly_verifications,
            "monthly_revenue_usd": round(monthly_revenue_usd, 2),
            "annual_revenue_usd": round(monthly_revenue_usd * 12.0, 2),
            "monthly_alpha_buyback_usd": round(monthly_buyback_usd, 2),
            "monthly_miner_bounty_usd": round(monthly_bounty_usd, 2),
            "monthly_alpha_tokens_locked": round(monthly_buyback_usd / alpha_price_usd, 2),
            "cost_savings_vs_manual_audit_pct": round(savings_pct, 1),
        },
        "note": "Illustrative business model; all inputs are assumptions, not market data.",
    }
