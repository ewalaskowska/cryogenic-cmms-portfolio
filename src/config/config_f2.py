"""Parameters of failure mode F2: external helium / oil leakage at the shaft seal (C1, C2).

The life of a seal is drawn from a Weibull distribution; its leak grows linearly with its age
from the background loss to the failure level (Reliability analysis, F2). The health indicator H3 is the
helium inventory loss rate, observed once a day. All values are assumptions for a synthetic
system, in cost units and hours, unless a source is given.
"""
from scipy.special import gamma

# --- Life of the seal -------------------------------------------------------------------
# Weibull with shape beta > 1 (ageing: hardening of the elastomers, wear of the sealing faces).
F2_WEIBULL_BETA = 2.0
F2_MEAN_LIFE_H = 44_000                  # mean life of a seal (about 5 years), assumption
# Weibull scale from the mean and the shape: mean = scale * Gamma(1 + 1 / beta)
F2_WEIBULL_ALPHA_H = F2_MEAN_LIFE_H / gamma(1 + 1 / F2_WEIBULL_BETA)     # 49 650 h

# --- Health indicator H3: helium inventory loss rate (kg/day), daily ---------------------
F2_H3_STEP_H = 24                        # one reading per day (mass balance of the buffer tank)
F2_H3_BACKGROUND = 0.05                  # background loss of the other connections, not the seal
F2_H3_FAIL = 0.5                         # failure level: the seal must be replaced
F2_H3_NOISE = 0.02                       # standard deviation of one daily reading (coarse mass balance)

# --- Maintenance policy: replacement at a fixed age or after a failure (PM) --------------
# Screw compressor manufacturers recommend replacing the shaft seal after 20 000 .. 40 000 h
# (Bitzer SW-110); the replacement is scheduled in a planned shutdown: no downtime.
F2_PM_REPLACEMENT_AGE_H = 35_000

# --- Replacement of the seal (planned or after a failure) --------------------------------
# The seal is replaced on site by the plant's own workshop crew. After a failure the crew
# arrives within a week; meanwhile the compressor keeps running (the leak removes helium, it
# does not stop the machine), so there is no downtime and no quench before the work starts.
# The compressor stops only for the replacement itself.
F2_SEAL_COST = 1_000                     # seal kit, about 1/5 of the bearings of F1
F2_REPLACEMENT_WORK_H = 6                # duration of the replacement (planned or after a failure)
F2_LABOUR_RATE_PER_H = 1_000             # own workshop crew
F2_CREW_WAIT_H = (0, 168)                # uniform: the crew arrives within a week
F2_DOWNTIME_COST_PER_DAY = 7_000         # lost production per day of plant downtime (as in F1)

# --- Helium lost by the seal -------------------------------------------------------------
# Helium lost above the background loss over the life of the removed seal (area under the
# linear leak path) and while waiting for the crew after a failure, at the price of helium.
# Helium prices in 2026 ranged between about 100 and 330 USD/kg (Procurement Resource).
F2_HELIUM_PRICE_PER_KG = 200
