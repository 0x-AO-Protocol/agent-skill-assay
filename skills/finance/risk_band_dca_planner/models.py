# SPDX-License-Identifier: MIT
"""The shipped model, its walk-forward schedule and the model functions.

Every decimal figure is computed in one private context; text is produced only by
format(value, "f") on a quantized value.
"""

from datetime import date
from datetime import timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN
from decimal import Context, DivisionByZero, InvalidOperation, Overflow
from typing import Any, Dict, List, Optional, Tuple

# Every field of the context is set, so that no result reads the thread's context.
CTX = Context(
    prec=50,
    rounding=ROUND_HALF_EVEN,
    Emin=-999999,
    Emax=999999,
    capitals=1,
    clamp=0,
    flags=[],
    traps=[InvalidOperation, DivisionByZero, Overflow],
)
ORIGIN = date(2009, 1, 3)
MODELS = {
    "log_trend_v1": {
        "asset": "BTC",
        "confidence": "high",
        "constants": {
            "c0": "-60.497151880",
            "c1": "11.570034871",
            "c2": "-0.381810969",
            "t_1": 1796,
            "r_1": "2.230468588",
            "t_n": 6066,
            "r_n": "0.408470739",
            "lower_bound": {"form": "power", "a": "0.387185063", "b": "-0.088418109"},
        },
        "valid_until": "2028-03-28",
        "lo": "-0.412149272",
        "hi": "2.598117608",
        "counted_tops": [
            {"date": "2013-12-04", "confirmed_on": "2013-12-18"},
            {"date": "2017-12-20", "confirmed_on": "2018-02-07"},
            {"date": "2021-10-20", "confirmed_on": "2022-05-11"},
            {"date": "2025-08-13", "confirmed_on": "2026-06-10"},
        ],
        "counted_bottoms": [
            {"date": "2015-01-14", "confirmed_on": "2018-02-07"},
            {"date": "2019-02-06", "confirmed_on": "2022-05-11"},
            {"date": "2022-11-09", "confirmed_on": "2026-06-10"},
        ],
    }
}
SCHEDULES = {
    "log_trend_v1_walk_forward": [
        {
            "cutoff": "2018-06-30",
            "constants": {
                "c0": "-70.176976924",
                "c1": "14.295970639",
                "c2": "-0.572857620",
                "t_1": 1796,
                "r_1": "2.211224030",
                "t_n": 3273,
                "r_n": "1.691477324",
                "lower_bound": {"form": "constant", "m": "-0.756720178"},
            },
            "valid_until": "2031-02-17",
        },
        {
            "cutoff": "2022-05-11",
            "constants": {
                "c0": "-44.182144873",
                "c1": "7.119376734",
                "c2": "-0.080067834",
                "t_1": 1796,
                "r_1": "2.322837262",
                "t_n": 4673,
                "r_n": "0.840962849",
                "lower_bound": {
                    "form": "power",
                    "a": "-1.451665075",
                    "b": "0.143754885",
                },
            },
            "valid_until": "2026-04-10",
        },
        {
            "cutoff": "2026-04-10",
            "constants": {
                "c0": "-57.066147492",
                "c1": "10.646935200",
                "c2": "-0.320145577",
                "t_1": 1796,
                "r_1": "2.254043238",
                "t_n": 4673,
                "r_n": "1.059012583",
                "lower_bound": {
                    "form": "power",
                    "a": "1.753879597",
                    "b": "-0.264791380",
                },
            },
            "valid_until": "2028-10-13",
        },
        {
            "cutoff": "2026-06-10",
            "constants": {
                "c0": "-57.945617993",
                "c1": "10.883750105",
                "c2": "-0.335979409",
                "t_1": 1796,
                "r_1": "2.248051098",
                "t_n": 6066,
                "r_n": "0.357456140",
                "lower_bound": {
                    "form": "power",
                    "a": "-0.206941632",
                    "b": "-0.014153958",
                },
            },
            "valid_until": "2027-10-30",
        },
    ]
}
HALVINGS = ("2012-11-28", "2016-07-09", "2020-05-11", "2024-04-20")
NEXT_HALVING = "2028-04-15"
MIN_HISTORY, QUANTITY_DECIMALS, STALENESS_DAYS = 1400, 8, 1


class ContractError(Exception):
    """A request that breaks the contract: a registry code, a reason and an optional path."""

    def __init__(self, code: str, reason: str, path: Optional[str] = None):
        super().__init__(code)
        self.code = code
        self.detail = (
            {"reason": reason} if path is None else {"reason": reason, "path": path}
        )


def dec(value: Any) -> Any:
    """A decimal from a grammar-checked string, a source constant or an int."""
    return CTX.create_decimal(value)


def day(text: str) -> date:
    """A date of a source constant (YYYY-MM-DD)."""
    return date(int(text[0:4]), int(text[5:7]), int(text[8:10]))


ZERO, ONE, HALF = dec(0), dec(1), dec("0.5")
PLACES = {0: dec("1"), 2: dec("0.01"), 4: dec("0.0001"), 8: dec("0.00000001")}
HALVING_DATES = tuple(day(text) for text in HALVINGS) + (day(NEXT_HALVING),)


def floor(value: Any, places: int) -> Any:
    return value.quantize(PLACES[places], rounding=ROUND_FLOOR, context=CTX)


def even(value: Any, places: int) -> Any:
    return value.quantize(PLACES[places], rounding=ROUND_HALF_EVEN, context=CTX)


def text(value: Any) -> str:
    """A decimal as plain text: no exponent, and no sign on a zero."""
    if value.is_zero():
        value = CTX.copy_abs(value)
    return format(value, "f")


def _parts(constants: Dict[str, Any], when: date) -> Tuple[Any, Any, Any]:
    """The trend, the upper bound and the lower bound on a date, in the fixed order."""
    t = (when - ORIGIN).days
    lam = CTX.ln(dec(t))
    trend = CTX.add(dec(constants["c0"]), CTX.multiply(dec(constants["c1"]), lam))
    trend = CTX.add(trend, CTX.multiply(dec(constants["c2"]), CTX.multiply(lam, lam)))
    r_1, r_n = dec(constants["r_1"]), dec(constants["r_n"])
    rise = CTX.multiply(CTX.subtract(r_1, r_n), dec(t - constants["t_n"]))
    upper = CTX.subtract(
        r_n, CTX.divide(rise, dec(constants["t_n"] - constants["t_1"]))
    )
    low = constants["lower_bound"]
    if low["form"] == "power":
        power = CTX.add(dec(low["a"]), CTX.multiply(dec(low["b"]), lam))
        return trend, upper, CTX.minus(CTX.exp(power))
    return trend, upper, dec(low["m"])


def bounds(constants: Dict[str, Any], when: date) -> Tuple[Any, Any]:
    """The upper and the lower bound of the residual on a date."""
    return _parts(constants, when)[1:]


def risk_score(constants: Dict[str, Any], close: Any, when: date) -> Any:
    """The risk value of a close on its date, clipped to [0, 1], at 4 decimals."""
    trend, upper, lower = _parts(constants, when)
    span = CTX.subtract(upper, lower)
    if not span > ZERO:
        raise ContractError("MODEL_EXPIRED", "on_or_after_valid_until")
    value = CTX.divide(CTX.subtract(CTX.subtract(CTX.ln(close), trend), lower), span)
    return even(CTX.min(CTX.max(value, ZERO), ONE), 4)


def ladder_price(constants: Dict[str, Any], edge: Any, when: date) -> Any:
    """The price at which the unrounded risk value reaches the edge, rounded up to 0.01."""
    trend, upper, lower = _parts(constants, when)
    power = CTX.add(
        CTX.add(trend, lower), CTX.multiply(edge, CTX.subtract(upper, lower))
    )
    return CTX.exp(power).quantize(PLACES[2], rounding=ROUND_CEILING, context=CTX)


def valid_until(constants: Dict[str, Any]) -> date:
    """The first whole day on which the upper bound is not above 0."""
    r_1, r_n = dec(constants["r_1"]), dec(constants["r_n"])
    width = dec(constants["t_n"] - constants["t_1"])
    end = CTX.divide(CTX.multiply(r_n, width), CTX.subtract(r_1, r_n))
    end = CTX.add(dec(constants["t_n"]), end)
    days = end.to_integral_value(rounding=ROUND_CEILING, context=CTX)
    return ORIGIN + timedelta(days=int(days))


def reference_values(closes: List[Any], lo: str, hi: str) -> Tuple[Any, Any]:
    """The log deviation of the last close from the mean of the closes, and its position."""
    total = ZERO
    for close in closes:
        total = CTX.add(total, close)
    raw = CTX.ln(CTX.divide(closes[-1], CTX.divide(total, dec(len(closes)))))
    low = dec(lo)
    position = CTX.divide(CTX.subtract(raw, low), CTX.subtract(dec(hi), low))
    return even(raw, 4), even(position, 4)


def epoch(when: date) -> int:
    """The number of past halvings on or before the date."""
    return sum(1 for halving in HALVING_DATES[:-1] if halving <= when)


def next_halving(number: int) -> date:
    """The halving that ends the epoch: a past one, or the estimated next one."""
    return HALVING_DATES[min(number, len(HALVING_DATES) - 1)]


def recalibration_due(tops: List[date], closes: List[Tuple[date, Any]]) -> bool:
    """True when a halving window without a counted top shows a top and a fall to half."""
    for start in HALVING_DATES:
        stop = start + timedelta(days=730)
        if any(start <= top < stop for top in tops):
            continue
        inside = [(when, close) for when, close in closes if start <= when < stop]
        if not inside:
            continue
        peak = inside[0]
        for row in inside:
            if row[1] > peak[1]:
                peak = row
        half = CTX.multiply(peak[1], HALF)
        if any(when > peak[0] and close <= half for when, close in closes):
            return True
    return False
