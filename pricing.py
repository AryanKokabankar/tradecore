"""European options on synthetic reference prices. Quotes are per underlying unit."""
from math import erfc, exp, isfinite, log, pi, sqrt


def normal(z):
    return 0.5 * erfc(-z / sqrt(2))


def european(spot, strike, days, volatility, rate, dividend, kind):
    """Black-Scholes-Merton with continuous yield. Annual inputs are fractions."""
    values = spot, strike, days, volatility, rate, dividend
    if not all(isfinite(x) for x in values) or spot <= 0 or strike <= 0:
        raise ValueError("Spot and strike must be positive finite numbers.")
    if not 0 <= days <= 3650 or not 0 <= volatility <= 5:
        raise ValueError("Use 0–3,650 days and 0–500% volatility.")
    if not -0.25 <= rate <= 1 or not 0 <= dividend <= 1 or kind not in ("call", "put"):
        raise ValueError("Check option type, rate (−25 to 100%) and yield (0 to 100%).")
    t = days / 365
    sign = 1 if kind == "call" else -1
    df, carry = exp(-rate*t), exp(-dividend*t)
    s, k = spot * carry, strike * df
    width = volatility * sqrt(t)
    if width == 0:
        return dict(price=max(0., sign*(s-k)), delta=None, gamma=None, theta=None,
                    vega=None, rho=None)
    d1 = (log(spot/strike) + (rate-dividend+volatility**2/2)*t)/width
    d2 = d1 - width
    a, b = sign*normal(sign*d1), sign*normal(sign*d2)
    density = exp(-0.5*d1*d1)/sqrt(2*pi)
    return dict(price=max(0., s*a-k*b), delta=carry*a,
                gamma=carry*density/(spot*width),
                theta=(-s*density*volatility/(2*sqrt(t)) + dividend*s*a - rate*k*b)/365,
                vega=s*density*sqrt(t)/100, rho=k*t*b/100)


def analytics(symbol, spot, query):
    def number(name, default):
        value = float(query.get(name, default))
        if not isfinite(value):
            raise ValueError("Expected finite numbers.")
        return value

    strike = number("strike", round(spot))
    if not .01 <= strike <= 1_000_000:
        raise ValueError("Strike must be between $0.01 and $1,000,000.")
    args = (number("days", 30), number("vol", 25)/100, number("rate", 4)/100,
            number("yield", 0)/100)
    kind = query.get("kind", "call")
    quote = european(spot, strike, *args, kind)
    premium = quote["price"]
    sign = 1 if kind == "call" else -1
    even = strike + sign*premium
    low = min(spot, strike, even)*.85
    high = max(spot, strike, even)*1.15
    scenarios = sorted({low + (high-low)*i/80 for i in range(81)} | {spot, strike, even})
    curve = [[x, european(x, strike, *args, kind)["price"]-premium,
              max(sign*(x-strike), 0)-premium] for x in scenarios if x > 0]
    spacing = max(.5, round(spot/50))
    strikes = [round(strike + i*spacing, 2) for i in range(-5, 6)]
    chain = [dict(strike=x, call=european(spot,x,*args,"call")["price"],
                  put=european(spot,x,*args,"put")["price"]) for x in strikes if x > 0]
    return dict(symbol=symbol, spot=spot, strike=strike, kind=kind, quote=quote,
                breakeven=even, chain=chain, curve=curve)
