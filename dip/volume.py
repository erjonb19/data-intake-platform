"""Synthetic eligibility and claims at volume (19.1): 100k and 1M members, for the load test
(19.3) and for flooding the intake (16.1's backpressure).

Synthea makes realistic patients but not a million of them on a CI runner, so this writes
the rows directly, in the exact layout of the healthcare pack's contracts
(`packs/healthcare/contracts/eligibility.yaml`, `claims.yaml`) and with the same member id
shape as `packs/healthcare/generators/`. Every row passes its contract, and the claims pass
the pack's DQ tests (paid <= allowed <= billed; the member's share plus the payment within
the allowed amount; every service date inside the member's coverage). All data is invented
by a seeded random generator: the same arguments always give byte-identical files.

What it writes, under OUT:
- `elig_<date>.csv`: one full eligibility file, every member (the feed sends full files).
- `claims_<date>_<nnnn>.csv`: the claims, split into files of `--claims-per-file` lines, the
  size of a vendor's daily drop.
- with `--flood N`: instead of claims of that size, N small claims files (100 lines each
  unless `--claims-per-file` says otherwise), to fill a feed's landing queue at once. It
  stops early, with fewer files, if the members' claims run out first.

    python -m dip generate --members 100000 --out data/volume/100k
"""

from __future__ import annotations

import csv
import io
import random
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

ELIGIBILITY_COLUMNS = ("member_id", "first_name", "last_name", "dob", "sex", "plan_code",
                       "coverage_start", "coverage_end", "patient_ref")  # fmt: skip
CLAIM_COLUMNS = ("claim_line_id", "claim_id", "line_number", "member_id", "service_date",
                 "place_of_service", "procedure_code", "procedure_system", "billed_amount",
                 "allowed_amount", "paid_amount", "coinsurance_amount", "deductible_amount",
                 "payer")  # fmt: skip
PLANS = ("HMO", "PPO", "EPO", "HDHP")
PLAN_START = date(2020, 1, 1)  # as packs/healthcare/generators/eligibility.py
FIRST = ("Alex", "Jordan", "Riley", "Casey", "Taylor", "Morgan", "Avery", "Quinn", "Rowan",
         "Emery", "Drew", "Blake", "Reese", "Parker", "Hayden", "Skyler", "Rory",
         "Sage")  # fmt: skip
LAST = ("Hallett", "Okafor", "Brennan", "Lindqvist", "Moreau", "Castellano", "Achebe", "Varga",
        "Nakamura", "Delacroix", "Oyelaran", "Fitzgerald", "Sorensen", "Abernathy")  # fmt: skip
# (place of service, procedure code, procedure system, typical billed amount)
SERVICES = (("11", "99213", "LOCAL", 140.0), ("11", "185349003", "SNOMED", 120.0),
            ("21", "32485007", "SNOMED", 9800.0), ("23", "50849002", "SNOMED", 1650.0),
            ("81", "2339-0", "LOINC", 45.0), ("11", "140", "CVX", 160.0),
            ("11", "D1110", "CDT", 110.0), ("22", "73761001", "SNOMED", 2300.0))  # fmt: skip
PAYERS = ("Synthetic Health Plan", "Example Mutual", "Invented Care")


@dataclass(frozen=True)
class Member:
    member_id: str
    coverage_start: date
    coverage_end: date | None


def _csv(columns: tuple[str, ...], rows: Iterator[tuple]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(columns)
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def _day(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randrange((end - start).days + 1))


def members(count: int, as_of: date, seed: int = 19) -> tuple[bytes, list[Member]]:
    """The full eligibility file and who is covered when. Member ids are M + 9 digits, all
    distinct (from 100000000 up), never Synthea's: a volume run is its own population."""
    rng = random.Random(f"members:{seed}")
    rows, out = [], []
    for i in range(count):
        mid = f"M{100_000_000 + i:09d}"
        dob = _day(rng, date(1930, 1, 1), as_of - timedelta(days=1))
        start = max(dob, _day(rng, PLAN_START, as_of))
        end = _day(rng, start, as_of) if rng.random() < 0.08 else None  # 8% have left
        ref = str(uuid.UUID(int=rng.getrandbits(128)))
        rows.append((mid, rng.choice(FIRST), rng.choice(LAST), dob.isoformat(),
                     rng.choice("FFMMU"), rng.choice(PLANS), start.isoformat(),
                     end.isoformat() if end else "", ref))  # fmt: skip
        out.append(Member(mid, start, end))
    return _csv(ELIGIBILITY_COLUMNS, iter(rows)), out


def claim_lines(people: list[Member], as_of: date, seed: int = 19) -> Iterator[tuple]:
    """About 2 claim lines per member, each inside the member's coverage and on or before
    `as_of`, with amounts the pack's DQ tests accept."""
    rng = random.Random(f"claims:{seed}")
    for m in people:
        last = min(m.coverage_end or as_of, as_of)
        for _ in range(rng.choice((0, 0, 1, 1, 1, 2, 3))):
            claim_id = str(uuid.UUID(int=rng.getrandbits(128)))
            served = _day(rng, m.coverage_start, last)
            for line in range(1, rng.choice((1, 1, 2, 3)) + 1):
                pos, code, system, typical = rng.choice(SERVICES)
                billed = round(typical * rng.uniform(0.6, 1.6), 2)
                allowed = round(billed * rng.uniform(0.5, 1.0), 2)
                deductible = round(allowed * rng.choice((0.0, 0.0, 0.1)), 2)
                coinsurance = round((allowed - deductible) * rng.choice((0.0, 0.1, 0.2)), 2)
                paid = round(allowed - deductible - coinsurance, 2)
                yield (f"{claim_id}-{line}", claim_id, line, m.member_id, served.isoformat(),
                       pos, code, system, f"{billed:.2f}", f"{allowed:.2f}", f"{paid:.2f}",
                       f"{coinsurance:.2f}", f"{deductible:.2f}", rng.choice(PAYERS))  # fmt: skip


def generate(count: int, out: Path, as_of: date, claims_per_file: int = 50_000,
             flood: int = 0, seed: int = 19) -> dict[str, int]:  # fmt: skip
    """Write the files; return what was written. `flood` > 0 writes that many small claims
    files (`claims_per_file` lines each) and stops there."""
    out.mkdir(parents=True, exist_ok=True)
    stamp = as_of.strftime("%Y%m%d")
    elig, people = members(count, as_of, seed)
    (out / f"elig_{stamp}.csv").write_bytes(elig)
    lines = claim_lines(people, as_of, seed)
    files = written = 0
    while flood == 0 or files < flood:
        batch = [row for _, row in zip(range(claims_per_file), lines, strict=False)]
        if not batch:
            break
        files += 1
        written += len(batch)
        (out / f"claims_{stamp}_{files:04d}.csv").write_bytes(_csv(CLAIM_COLUMNS, iter(batch)))
    return {"members": count, "claim_files": files, "claim_lines": written}
