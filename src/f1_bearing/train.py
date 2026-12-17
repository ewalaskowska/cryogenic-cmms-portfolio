"""Training data set: N_TRAIN bearings, each from new to failure, no maintenance.

Writes two files to data/train/:
  train_cycles.csv     one row per bearing (life, failure, first alert, warning)
  train_monthly_H1.csv monthly mean of the H1 readings of every bearing
fit_model.py estimates the parameters of the degradation model from them.
"""
import csv
from pathlib import Path

import numpy as np

from config import config_common as C
from config import config_f1 as F
from f1_bearing.degradation_generator import one_cycle
from rng import get_rng

# Folder for the output files: <project root>/data/train
# __file__ is the path to this script, e.g. ...\cryogenic-cmms-portfolio\src\f1_bearing\train.py
# Path(...) turns this text into a path object
# .resolve() turns it into an absolute path (from the root of the disk), so it does not depend on the folder the script is run from.
# The first .parent is the folder of the script (src/f1_bearing), the second is src, the third is the project root (cryogenic-cmms-portfolio).
# From there the path goes down to data and then to train.
OUT_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "train"
MONTH_H = C.HOURS_PER_YEAR // 12                    # hours in a month: 8760 / 12 = 730


def monthly_mean(H1):
    """Mean of the hourly readings in each month since new (the last month may be shorter)."""
    # array of the indices of the first reading of each month: 0, 730, 1460, ...
    month_starts = np.arange(0, H1.size, MONTH_H) # arange returns an array of numbers from 0 to H1.size (not including H1.size) with step MONTH_H.
    # returns an array of the lengths of each month
    month_lengths = np.diff(np.append(month_starts, H1.size)) # np.append adds H1.size to the end of month_starts. diff returns the difference between each pair of consecutive elements in the array.
    # returns an array with the means of the readings in each month
    return np.add.reduceat(H1, month_starts) / month_lengths # reduceat splits the array given in the first argument according to indices given in the second argument. Then it applies its external method (in this case np.add) to each of the subarrays. 


def run_train(n=C.N_TRAIN):                         # from config_common.py: number of bearings to simulate
    """Simulate n bearings from new to failure, no maintenance."""
    rng = get_rng("train")                          # random stream of the training data set
    cycles, monthly = [], []                        # creat two empty lists: one for cycles, one for monthly data
    for i in range(n):
        c = one_cycle(rng)                          # one bearing life path from new to failure (dictionary with scalaras and vectors:T_F, t, X, H1) 
        k = np.argmax(c["H1"] >= F.F1_H1_ALERT)     # first reading above the alert. argmax returns the index of the first maximum value in the array. In this case, it returns the index of the first reading in c["H1"] that is greater than or equal to F.F1_H1_ALERT. 
        cycles.append({
            "cycle": i,                             # number of the bearing
            "T_F_h": round(c["T_F"], 1),            # drawn life (hours)
            "t_fail_h": int(c["t_fail"]),           # hour of the failure
            "t_alert_h": int(c["t"][k]),            # hour of the first reading above the alert
            "warning_h": int(c["t_fail"] - c["t"][k]),   # warning time (hours)
        })
        # one row per month: enumerate gives the month number m and the mean h
        for m, h in enumerate(monthly_mean(c["H1"])):
            monthly.append({"cycle": i, "month": m, "H1_mean": round(float(h), 4)}) # list of dictionaries: cycle, months and h1 readings 
    return cycles, monthly


def write_csv(path, rows):                                       # rows is the list of dictionaries to write to the csv file
    """Write a list of dictionaries to a CSV file."""
    with open(path, "w", newline="") as f:                       # open the file for writing 
        # creates writer object as a dictionary writer class from csv module; 
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())    # dictionary keys are written as column names in the first line of the file
        writer.writeheader()                                     # column names become header of the csv file
        writer.writerows(rows)                                   # one line per dictionary


if __name__ == "__main__":
    cycles, monthly = run_train()                       # simulate n bearings life paths from new to failure for training model using run_train method.
    OUT_DIR.mkdir(parents=True, exist_ok=True)           # using OUT_DIR to create data/train if it does not exist
    write_csv(OUT_DIR / "train_cycles.csv", cycles)      # save the cycles data to train_cycles.csv in data/train folder
    write_csv(OUT_DIR / "train_monthly_H1.csv", monthly) # save the monthly data to train_monthly_H1.csv in data/train folder

    # vectors for the summary: time to failure (h) and RUL at the alert / T_F of each bearing
    lifes_array = np.array([r["t_fail_h"] for r in cycles])                                    # vector with the time to failure (h) of each bearing searched using the key "t_fail_h" in cycles list of dictionaries
    relative_rul_at_alert_array = np.array([r["warning_h"] / r["t_fail_h"] for r in cycles])   # warning_h / t_fail_h of each bearing - relative remaining useful life at the alert (fraction of the life remaining at the alert)
    # number of simulated bearings, number of monthly rows and the folder they were written to
    print(f"{len(cycles)} cycles, {len(monthly)} monthly rows written to {OUT_DIR}")
    # statistics of the life of the bearings: mean, standard deviation, minimum, maximum (h)
    print(f"life: mean {lifes_array.mean():.0f} h, std {lifes_array.std():.0f} h, "
          f"min {lifes_array.min()} h, max {lifes_array.max()} h")
    # RUL at the alert / T_F: mean from the simulation, the value from the model, minimum, maximum
    print(f"relative RUL at the alert: mean {relative_rul_at_alert_array.mean():.3f} "
          f"(model: {F.relative_rul_at_alert:.3f}), "
          f"min {relative_rul_at_alert_array.min():.3f}, max {relative_rul_at_alert_array.max():.3f}")