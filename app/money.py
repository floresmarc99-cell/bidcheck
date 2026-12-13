"""Money math. Percents are the contractor's. Prices are cited or blank."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

def cents_of(dollars) -> int:
    return int((Decimal(str(dollars)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def money(cents) -> str:
    if cents is None:
        return ""
    sign = "-" if cents < 0 else ""
    cents = abs(int(cents))
    return f"{sign}${cents // 100:,}.{cents % 100:02d}"


def apportion(total: int, weights: list[int]) -> list[int]:
    if not weights:
        return []
    if sum(weights) <= 0:
        share, extra = divmod(total, len(weights))
        return [share + (1 if i < extra else 0) for i in range(len(weights))]
    raw = [total * weight // sum(weights) for weight in weights]
    leftover = total - sum(raw)
    order = sorted(range(len(weights)), key=lambda i: (total * weights[i] / sum(weights)) - raw[i], reverse=True)
    for i in range(leftover):
        raw[order[i]] += 1
    return raw


def waterfall(direct_cents: int, overhead, contingency, profit) -> dict:
    """Sequential: direct, then overhead, then contingency, then profit.

    Overhead, contingency, and profit are decimals the contractor typed (0.10 = 10%).
    Break-even is direct plus overhead. Gross profit is the bid minus that break-even,
    so it includes contingency and profit. Margin is gross profit divided by the bid.
    """
    overhead = Decimal(str(overhead))
    contingency = Decimal(str(contingency))
    profit = Decimal(str(profit))
    oh = int((Decimal(direct_cents) * overhead).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    after_oh = direct_cents + oh
    cont = int((Decimal(after_oh) * contingency).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    after_cont = after_oh + cont
    gain = int((Decimal(after_cont) * profit).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    bid = after_cont + gain
    gross = bid - after_oh
    margin = (Decimal(gross) / Decimal(bid)) if bid else None
    return {
        "direct_cents": direct_cents,
        "overhead_cents": oh,
        "after_overhead_cents": after_oh,
        "contingency_cents": cont,
        "after_contingency_cents": after_cont,
        "profit_cents": gain,
        "bid_cents": bid,
        "breakeven_cents": after_oh,
        "gross_profit_cents": gross,
        "margin": margin,
    }


def protected_bid(direct_cents: int, high_direct_cents: int, overhead, contingency, profit) -> dict:
    likely = waterfall(direct_cents, overhead, contingency, profit)
    high_cost = waterfall(high_direct_cents, overhead, contingency, profit)
    # Bid that still hits the target margin if cost lands on the high waterfall before profit.
    target = high_cost["after_contingency_cents"]
    profit_rate = Decimal(str(profit))
    bid = target + int((Decimal(target) * profit_rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    margin_if_likely = (Decimal(bid - likely["after_contingency_cents"]) / Decimal(bid)) if bid else None
    margin_if_high = (Decimal(bid - high_cost["after_contingency_cents"]) / Decimal(bid)) if bid else None
    return {
        "bid_cents": bid,
        "margin_if_likely": margin_if_likely,
        "margin_if_high": margin_if_high,
        "likely_bid_cents": likely["bid_cents"],
        "likely_margin": likely["margin"],
    }


def sanity(bid_cents: int | None, sqft, benchmark: dict | None, comparable: bool) -> dict:
    if not sqft or bid_cents is None:
        return {"psf": None, "flag": "No square footage or no bid yet", "reason": "Nothing to divide."}
    psf = (bid_cents / 100) / float(sqft)
    if not comparable:
        return {
            "psf": psf,
            "flag": "Not comparable",
            "reason": "This report is one trade. The published ranges are whole-building bids, so the flag is not Low or High.",
            "benchmark": benchmark,
        }
    if not benchmark:
        return {"psf": psf, "flag": "No benchmark selected", "reason": "Pick a project type and area tier. The per-square-foot figure is not used to build the bid."}
    low, high = float(benchmark["low"]), float(benchmark["high"])
    if psf < low:
        flag, reason = "Low", f"{psf:.2f} is below the cited range {low:g} to {high:g}."
    elif benchmark.get("high_open") and psf > high:
        flag, reason = "In range", f"{psf:.2f} is above {high:g}, and the source writes the top as open-ended."
    elif psf > high:
        flag, reason = "High", f"{psf:.2f} is above the cited range {low:g} to {high:g}."
    else:
        flag, reason = "In range", f"{psf:.2f} sits inside the cited range {low:g} to {high:g}."
    return {"psf": psf, "flag": flag, "reason": reason, "benchmark": benchmark}


def score_lines(output: list[dict], reference: list[dict]) -> dict:
    ref = {row["code"]: row for row in reference}
    scored = []
    for line in output:
        known = ref.get(line["code"])
        if not known or known.get("quantity") in (None, ""):
            continue
        if line.get("quantity") is None:
            scored.append({"code": line["code"], "bucket": line["bucket"], "within_10": False, "err": None})
            continue
        base = float(known["quantity"])
        err = abs(float(line["quantity"]) - base) / base if base else None
        scored.append({"code": line["code"], "bucket": line["bucket"], "within_10": err is not None and err <= 0.10, "err": err})
    def acc(bucket):
        rows = [row for row in scored if row["bucket"] == bucket]
        if not rows:
            return None
        return sum(1 for row in rows if row["within_10"]) / len(rows)
    bad = [row for row in scored if not row["within_10"]]
    caught = sum(1 for row in bad if row["bucket"] in ("check", "unknown"))
    return {
        "scored": scored,
        "accept_accuracy": acc("accept"),
        "check_accuracy": acc("check"),
        "unknown_accuracy": acc("unknown"),
        "accept_coverage": (sum(1 for line in output if line["bucket"] == "accept") / len(output)) if output else None,
        "catch_rate": (caught / len(bad)) if bad else None,
        "bad_count": len(bad),
        "caught": caught,
    }
