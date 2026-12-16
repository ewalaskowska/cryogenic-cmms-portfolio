"""F1: High vibration, bearing seizure (C1, C2).

All values are assumptions for a synthetic, generic system (see README).
Units: time in hours, vibration in mm/s (RMS).
Model and sources: docs/appendix_b_degradation_modelling.pdf, section F1.
"""
import math

# --- Life of a new bearing: Weibull(alpha, beta) -----------------------
# Mean life: working assumption, order of magnitude of the design life of
# screw compressors (above 100 000 h), see sources [4], [5] in the appendix B.
F1_MEAN_LIFE_H = 100_000
# Shape: rolling-bearing life data typically give 1-2; 1.5 is the usual
# benchmark (NASA, Zaretsky), source [1]. Test 1.1 and 2.0 as sensitivity.
F1_WEIBULL_BETA = 1.5
# Scale from the mean: mean = alpha * Gamma(1 + 1/beta)
F1_WEIBULL_ALPHA_H = F1_MEAN_LIFE_H / math.gamma(1 + 1 / F1_WEIBULL_BETA)
# Derived, for information only: L10 = alpha * (-ln 0.9) ** (1 / beta)
F1_L10_H = F1_WEIBULL_ALPHA_H * (-math.log(0.9)) ** (1 / F1_WEIBULL_BETA)

# --- Indicator H1 (vibration RMS) --------------------------------------
# Levels follow the zone boundaries of ISO 10816-3, group 1, rigid
# foundation (assumed): healthy < 2.3, B/C 4.5, C/D 7.1 mm/s, source [3].
F1_H1_HEALTHY = 1.5                  # zone A, new bearing
F1_H1_ALERT = 4.5                    # B/C boundary: maintenance threshold in S2
F1_H1_FAIL = 7.1                     # C/D boundary: failure level
F1_H1_NOISE = 0.05                   # relative noise of H1 (assumption)

# --- Hidden damage X(t): gamma process ---------------------------------
# Hidden damage is described by a gamma process. In this process degradation happens
# incrementally following gamma distribution with shape (gamma) and rate (lambda) parameters.
# Because the process is nonlinear the shape parameter of gamma distribution is
# a function of time u(t), so that degradation increments can be described by:
#     X(t + dt) - X(t) ~ Gamma(gamma * (u(t + dt) - u(t)), lambda)
#                              shape                        rate
# u(t) = (t / T_F) ** degradation_exponent is the expected degradation at time t
# relative to the failure level L (t = hours since new, T_F = failure time drawn
# from the Weibull). gamma and lambda follow from L and the coefficient of
# variation (CV) of the damage at the end of life: gamma = 1 / CV**2,
# lambda = gamma / L. Derivation: appendix, section F1.
# Damage is measured in mm/s above the healthy level, so H1 = healthy + X.
# CV value is chosen arbitrarily: it sets the scatter of the damage path around its expected value.
F1_L = F1_H1_FAIL - F1_H1_HEALTHY       # failure level L of the damage (5.6)
F1_END_OF_LIFE_CV = 0.10                # CV of the damage at T_F (assumption; test 0.05, 0.20)
F1_GAMMA = 1 / F1_END_OF_LIFE_CV ** 2   # shape parameter gamma (100 for CV = 0.10)
F1_LAMBDA = F1_GAMMA / F1_L             # rate parameter lambda: E[X(T_F)] = L

# Degradation exponent: speed of the degradation in time (1 = linear; larger = slow at first, fast close to T_F). 
# Chosen so that the warning, the time from  H1 = alert to failure, is long enough to react: about 4.4 % of the life
degradation_exponent = 14            # test 8 as sensitivity

# Lead time: from the decision to replace to the replacement being done (organizing maintenance). Assumption: 2 weeks.
F1_LEAD_TIME_H = 336

# Repair time after a failure (value assumed arbitrarily, to be replaced by a real order of magnitude)
F1_CORRECTIVE_REPAIR_H = 20

# Degradation level at the alert, relative to L: u = (alert - healthy) / L (0.536)
alert_degradation_level = (F1_H1_ALERT - F1_H1_HEALTHY) / F1_L
# Expected RUL at the alert divided by T_F - fraction of the life remaining at the alert 
relative_rul_at_alert = 1 - alert_degradation_level ** (1 / degradation_exponent)


# =============================================================================================
# Maintenance strategies and their costs (bearing F1, one compressor)
# All values are assumptions for a synthetic system, in cost units and hours.
# Strategies and reasoning: docs/appendix_b_degradation_modelling.pdf, section on maintenance.
# =============================================================================================

# --- Planned work -----------------------------------------------------------------------
# The yearly service (PM1, CBM) and the planned replacement at a fixed age (PM2) are scheduled in
# a planned shutdown: no downtime, no loss of production. The replacement after a CBM alert is not
# (it follows the H1 readings), so the compressor stops for its duration.
F1_BEARING_COST = 5_000                  # new bearing (set of bearings of the screw rotors)
F1_PLANNED_RATE_PER_H = 1_000            # labour rate of a planned replacement
F1_PLANNED_REPLACEMENT_H = 8             # duration of a planned replacement
F1_SERVICE_RATE_PER_H = 250              # labour rate of the yearly service (easier work)
F1_SERVICE_H = 5                         # duration of one yearly service of one compressor
F1_MONITORING_COST_PER_YEAR = 1_000      # vibration monitoring of one compressor (CBM)

# --- Corrective event: waiting time W for the crew, then the repair work R -------------
# Fast crew (30 %): arrives and finishes the repair within 72 h, so there is no quench.
# W is uniform between 0 and (72 h - R). Slow crew (70 %): arrives later (W between
# 72 and 168 h), so the downtime is always longer than 72 h; it is cheaper per hour.
F1_CREW_FAST_PROBABILITY = 0.3
F1_CREW_FAST_RATE_PER_H = 4_000
F1_CREW_SLOW_WAIT_H = (72, 168)
F1_CREW_SLOW_RATE_PER_H = 2_000
F1_REPAIR_WORK_MEAN_H = 10               # hours of real work, lognormal
F1_REPAIR_WORK_SIGMA = 1.0               # standard deviation of the logarithm (assumption)
F1_DOWNTIME_COST_PER_DAY = 7_000         # lost production per day of plant downtime
F1_QUENCH_LIMIT_H = 72                   # the plant survives 3 days without the compressor
F1_QUENCH_PENALTY = 100_000              # one-off cost if the downtime is longer (quench, restart)

# --- Preventive strategies --------------------------------------------------------------
# Yearly service (PM1, CBM): age multiplier, the effective age added by one hour of operation
# (1 = bearing without service, degradation as in F1). First element: first year after the
# installation of the bearing (the first service is at its end), second element: second year,
# third element: from the third year on. 10/14 and 7/14 mean 30 % and 50 % slower ageing.
F1_AGE_MULTIPLIER_WITH_SERVICE = (1, 10 / 14, 7 / 14)   # first year, second year, later years
F1_SERVICE_INTERVAL_H = 8_760                           # one service per year
F1_PM2_REPLACEMENT_AGE_H = 0.4 * F1_MEAN_LIFE_H         # 40 % of the assumed mean life (40 000 h)

# --- Condition-based strategy (CBM) -----------------------------------------------------
# Alert on the monthly mean of H1: F1_H1_ALERT (above). Lead time from the alert to the
# replacement: F1_LEAD_TIME_H (above).


if __name__ == "__main__":
    print(f"F1 Weibull alpha: {F1_WEIBULL_ALPHA_H:.0f} h, L10: {F1_L10_H:.0f} h")
    print(f"F1 failure level L: {F1_L:.2f}, gamma: {F1_GAMMA:.0f}, lambda: {F1_LAMBDA:.2f}")
    print(f"F1 degradation exponent: {degradation_exponent}, "
          f"relative RUL at the alert = {relative_rul_at_alert:.3f}")
