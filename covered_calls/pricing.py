"""Black-Scholes price and delta of a call."""
import math
from statistics import NormalDist

normal_cdf = NormalDist().cdf


def black_scholes_call(spot, strike, days, volatility, rate):
    """Return (price, delta). The price is never below what exercising today would pay."""
    intrinsic = max(spot - strike, 0.0)
    if days <= 0 or volatility <= 0:
        return intrinsic, float(spot > strike)
    years = days / 365
    deviation = volatility * math.sqrt(years)
    d1 = (math.log(spot / strike) + rate * years) / deviation + deviation / 2
    price = spot * normal_cdf(d1) - strike * math.exp(-rate * years) * normal_cdf(d1 - deviation)
    return max(price, intrinsic), normal_cdf(d1)
