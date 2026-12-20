"""Parameters of failure mode F5: high discharge temperature, oil cooler fouling (C1, C2).

Deposits on the cooling-water side of the oil cooler grow linearly, so less heat is removed and
the oil and discharge temperatures rise until the compressor trips (Reliability analysis, F5). The time
from a clean cooler to the failure level is drawn from a Weibull distribution in every cycle.
Cleaning is imperfect: a fraction of the deposit remains. Health indicators, hourly:
    H4  discharge temperature at constant load (measured), with the seasonal cooling-water term
    H5  oil cooler approach (derived): oil temperature after the cooler minus the cooling-water
        inlet temperature, which compensates the season
All values are assumptions for a synthetic system, in cost units and hours, unless a source is given.
"""
from scipy.special import gamma

# --- Fouling of the cooler -------------------------------------------------------------
# Deposit D as a fraction of the failure level: 0 = clean cooler, 1 = failure (trip).
# In every cycle (from a cleaning to the next) D grows linearly at the rate 1 / T, with T the
# time from a clean cooler to the failure level, drawn from a Weibull with shape beta > 1.
F5_WEIBULL_BETA = 2.5
F5_MEAN_CYCLE_H = 2.5 * 8_760            # mean time from a clean cooler to the failure level (2.5 years)
F5_WEIBULL_ALPHA_H = F5_MEAN_CYCLE_H / gamma(1 + 1 / F5_WEIBULL_BETA)
F5_RESIDUAL_FRACTION = 0.3               # fraction of the deposit that remains after a cleaning (imperfect)

# --- Maintenance policy: yearly cleaning and cleaning after a failure (PM) ---------------
# The cooler is cleaned once a year in the planned shutdown of the plant (no downtime);
# manufacturers recommend cleaning at the latest once a year (Boge C 15 manual).
F5_CLEANING_INTERVAL_H = 8_760

# --- Cleaning (planned or after a failure) -------------------------------------------------
# The cooler is cleaned on site by the plant's own workshop crew. After a failure the compressor
# has tripped and stands still, so the crew comes within a day: downtime = waiting + work,
# well below the quench limit.
F5_CLEANING_MATERIAL_COST = 500          # cleaning agents, gaskets
F5_CLEANING_WORK_H = 6
F5_LABOUR_RATE_PER_H = 1_000             # own workshop crew
F5_CREW_WAIT_H = (0, 24)                 # uniform: the crew comes within a day
F5_DOWNTIME_COST_PER_DAY = 7_000         # lost production per day of plant downtime (as in F1)
F5_QUENCH_LIMIT_H = 72                   # the plant survives 3 days without the compressor (as in F1)
F5_QUENCH_PENALTY = 100_000              # never reached with a crew within a day, kept for completeness

# --- Health indicators, hourly -------------------------------------------------------------
# H5, oil cooler approach (K): linear in the deposit, no season.
F5_H5_CLEAN = 5.0
F5_H5_FAIL = 15.0
F5_H5_NOISE = 0.3
# H4, discharge temperature (degC): linear in the deposit plus the season of the cooling water
# (warmer water in summer: maximum in mid-July, northern hemisphere).
F5_H4_CLEAN = 80.0
F5_H4_FAIL = 100.0
F5_H4_SEASON_AMPLITUDE = 5.0
F5_H4_SEASON_PEAK_DAY = 196              # day of the year of the maximum (15 July)
F5_H4_NOISE = 0.5
# Day-to-day variation of the process (load of the compressor, flow and temperature of the cooling
# water): one value per day, the same for all hours of that day, on top of the sensor noise above.
F5_H5_PROCESS_DAILY = 0.3                # K
F5_H4_PROCESS_DAILY = 0.5                # degC

# --- Anomaly detection (f5_cooler/anomaly_detection.py) -------------------------------------
# A cooler really needs cleaning from the deposit F5_D_TRUE on: an alarm in a cycle in which the
# deposit stays below it is a false alarm. The alarm limits are tuned on the training data for
# the longest warning before a trip with at most F5_MAX_FALSE_ALARMS_PER_LIFETIME per compressor
# over the system lifetime (an alarm stops the compressor for an extra cleaning).
F5_D_TRUE = 0.7
F5_MAX_FALSE_ALARMS_PER_LIFETIME = 2
