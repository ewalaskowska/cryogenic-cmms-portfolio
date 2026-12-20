"""F2: shaft seal. Life T from a Weibull, leak path linear in the age of the seal, indicator
H3 = background loss + leak + measurement noise, one reading per day (Reliability analysis, F2)."""
import numpy as np
import scipy.stats as stats

from config import config_f2 as F2


def draw_seal_life(rng):
    """Life T of a new seal in hours (Weibull with scale alpha, shape beta)."""
    return stats.weibull_min.rvs(F2.F2_WEIBULL_BETA, scale=F2.F2_WEIBULL_ALPHA_H, random_state=rng)


def leak_rate(age_h, life_h):
    """Helium loss rate (kg/day) of a seal of age age_h whose life is life_h, without noise:
    linear from the background loss (new seal) to the failure level (at the end of its life)."""
    return F2.F2_H3_BACKGROUND + (F2.F2_H3_FAIL - F2.F2_H3_BACKGROUND) * age_h / life_h


def helium_lost_kg(age_h, life_h):
    """Helium lost by the seal above the background loss, from new to the age age_h (kg).

    The leak above the background grows linearly, so the loss is the area of a triangle:
    (failure level - background) * age^2 / (2 * life), with the times in days."""
    age_days = age_h / 24
    life_days = life_h / 24
    return (F2.F2_H3_FAIL - F2.F2_H3_BACKGROUND) * age_days ** 2 / (2 * life_days)


def observe_H3(rng, leak):
    """Daily H3 readings: the leak rate with additive measurement noise."""
    return leak + F2.F2_H3_NOISE * rng.standard_normal(np.size(leak))
