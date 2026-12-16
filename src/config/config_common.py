
import numpy as np

"""Global settings of the synthetic data generator.

Time in hours. One module per failure mode (f1.py, f2.py, ...) holds the
parameters of that mode; modes.py will list which modes are switched on.
"""
RANDOM_SEED = 42                 # random number generator seed: same seed, same data
START_DATE = "2014-01-01 00:00"  # arbitrary start of the synthetic history
SYSTEM_LIFETIME_YEARS = 12
HOURS_PER_YEAR = 8760
SYSTEM_LIFETIME_H = SYSTEM_LIFETIME_YEARS * HOURS_PER_YEAR   # 105 120 h
SYSTEM_HOURS = np.arange(SYSTEM_LIFETIME_H + 1)  # array of hours from 0 to SYSTEM_LIFETIME_H
SAMPLE_STEP_H = 1                # hourly sampling (H3: daily, see F2)
COMPRESSORS = ["C1", "C2"]

N_TRAIN = 500        # training data set: full life cycles (new -> failure) to learn the model
N_VALIDATION = 500   # validation data set: 12-year simulations to tune policy parameters
N_TEST = 500         # test data set: 12-year simulations for the final strategy comparison