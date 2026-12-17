"""F5: oil cooler fouling. In every cycle the deposit grows linearly to the failure level in a
time T drawn from a Weibull; H5 and H4 follow from the deposit (Appendix A, F5)."""
import numpy as np
import scipy.stats as stats

from config import config_f5 as F5


def draw_cycle_time(rng):
    """Time T (hours) from a clean cooler to the failure level, for one cycle."""
    return stats.weibull_min.rvs(F5.F5_WEIBULL_BETA, scale=F5.F5_WEIBULL_ALPHA_H, random_state=rng)


def observe_H5(rng, deposit):
    """Oil cooler approach (K): linear in the deposit, with noise. No season: the approach is
    measured against the cooling-water inlet temperature."""
    H5 = F5.F5_H5_CLEAN + (F5.F5_H5_FAIL - F5.F5_H5_CLEAN) * deposit
    return H5 + F5.F5_H5_NOISE * rng.standard_normal(np.size(deposit))


def season(hours):
    """Seasonal term of the discharge temperature (degC) from the cooling-water temperature:
    a yearly cosine with its maximum on F5_H4_SEASON_PEAK_DAY (hour 0 is 1 January)."""
    day_of_year = (hours / 24) % 365
    return F5.F5_H4_SEASON_AMPLITUDE * np.cos(2 * np.pi * (day_of_year - F5.F5_H4_SEASON_PEAK_DAY) / 365)


def observe_H4(rng, deposit, hours):
    """Discharge temperature (degC): linear in the deposit, plus the season, with noise."""
    H4 = F5.F5_H4_CLEAN + (F5.F5_H4_FAIL - F5.F5_H4_CLEAN) * deposit + season(hours)
    return H4 + F5.F5_H4_NOISE * rng.standard_normal(np.size(deposit))
