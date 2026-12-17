"""Maintenance policy of F5 (oil cooler): cleaning once a year and after a failure (PM).

The strategy generates one realization: the history of the oil cooler of one compressor over the
system lifetime. The cooler is never replaced, only cleaned, so it is one installed item for the
whole lifetime and the cleanings are its maintenance reports. Each cycle starts after a cleaning
from the deposit that remained and grows linearly at a rate drawn for that cycle. A cycle ends
with the yearly cleaning (planned shutdown) or, if the deposit reaches the failure level first,
with a trip of the compressor and a cleaning after the failure.

Naming: *_time is a moment on the time axis of the system, *_h is a duration.
"""
import numpy as np

from config import config_common as C
from config import config_f5 as F5
from f5_cooler.degradation_generator import draw_cycle_time, observe_H4, observe_H5
from maintenance_reports import installation_record, make_report, realization_summary


def cleaning_report(cleaning_time, report_id):
    """Yearly cleaning in the planned shutdown of the plant: no downtime."""
    work_h = F5.F5_CLEANING_WORK_H
    return make_report(report_id, 1, "cleaning",
                       requested_time=cleaning_time, work_start_time=cleaning_time,
                       wait_h=0, work_h=work_h, downtime_h=0,
                       crew="planned", quench=False,
                       cost_part=F5.F5_CLEANING_MATERIAL_COST,
                       cost_labour=F5.F5_LABOUR_RATE_PER_H * work_h,
                       cost_downtime=0, cost_quench=0, cost_helium=0)


def corrective_cleaning_report(failure_time, report_id, rng):
    """Cleaning after a failure: the compressor has tripped and stands still while the workshop
    crew comes (within a day) and cleans the cooler."""
    wait_h = rng.uniform(*F5.F5_CREW_WAIT_H)
    work_h = F5.F5_CLEANING_WORK_H
    downtime_h = wait_h + work_h
    return make_report(report_id, 1, "corrective_cleaning",
                       requested_time=failure_time, work_start_time=failure_time + wait_h,
                       wait_h=wait_h, work_h=work_h, downtime_h=downtime_h,
                       crew="workshop", quench=downtime_h > F5.F5_QUENCH_LIMIT_H,
                       cost_part=F5.F5_CLEANING_MATERIAL_COST,
                       cost_labour=F5.F5_LABOUR_RATE_PER_H * work_h,
                       cost_downtime=F5.F5_DOWNTIME_COST_PER_DAY * downtime_h / 24,
                       cost_quench=0, cost_helium=0)


def pm_strategy(cycle_time_h, rng):
    """Preventive maintenance of the cooler: cleaning every F5_CLEANING_INTERVAL_H (on the calendar
    of the plant) and after a failure.

    cycle_time_h is the time T of the first cycle (clean cooler to the failure level); every next
    cycle draws its own T with draw_cycle_time(rng). Returns the realization (REALIZATION_TEMPLATE)
    with the hourly H4 and H5 of the compressor in "HI"."""
    maintenance_reports = []                                   # all work orders of this realization
    deposit = np.full(C.SYSTEM_LIFETIME_H + 1, np.nan)         # deposit in each hour, NaN while the compressor stands still

    # System at time t=0 with a clean cooler
    cycle_start_time = 0.0
    start_deposit = 0.0
    rate_per_h = 1 / cycle_time_h                              # deposit grows to the failure level (1) in T hours
    next_cleaning_time = F5.F5_CLEANING_INTERVAL_H

    # each pass of the loop is one cycle of the deposit, ended by a cleaning (yearly or after a failure)
    while cycle_start_time < C.SYSTEM_LIFETIME_H:
        failure_time = cycle_start_time + (1 - start_deposit) / rate_per_h   # deposit reaches the failure level
        cycle_end_time = min(failure_time, next_cleaning_time, C.SYSTEM_LIFETIME_H)

        # deposit of this cycle, hour by hour, glued into the history of the compressor
        hours = np.arange(int(np.ceil(cycle_start_time)), int(cycle_end_time) + 1)
        deposit[hours] = np.minimum(start_deposit + rate_per_h * (hours - cycle_start_time), 1.0)

        if cycle_end_time == C.SYSTEM_LIFETIME_H and failure_time > C.SYSTEM_LIFETIME_H:
            break                                              # end of the system lifetime, no cleaning

        if failure_time < next_cleaning_time:
            # failure: the compressor trips at the failure level, then the cooler is cleaned
            report = corrective_cleaning_report(failure_time, len(maintenance_reports) + 1, rng)
            deposit_at_end = 1.0
            # the compressor stands still while waiting and during the cleaning
            stop_hours = np.arange(int(np.ceil(failure_time)), int(report["activity_performed_time"]) + 1)
            stop_hours = stop_hours[stop_hours <= C.SYSTEM_LIFETIME_H]
            deposit[stop_hours] = np.nan
            cycle_start_time = report["activity_performed_time"]
        else:
            # yearly cleaning in the planned shutdown
            report = cleaning_report(next_cleaning_time, len(maintenance_reports) + 1)
            deposit_at_end = start_deposit + rate_per_h * (next_cleaning_time - cycle_start_time)
            cycle_start_time = next_cleaning_time
            next_cleaning_time = next_cleaning_time + F5.F5_CLEANING_INTERVAL_H
        maintenance_reports.append(report)

        # the yearly cleanings stay on the calendar of the plant: skip those that fell into a stop
        while next_cleaning_time <= cycle_start_time:
            next_cleaning_time = next_cleaning_time + F5.F5_CLEANING_INTERVAL_H
        # no cleaning exactly at the end of the system lifetime
        if next_cleaning_time >= C.SYSTEM_LIFETIME_H:
            next_cleaning_time = np.inf

        # the next cycle: imperfect cleaning leaves a part of the deposit, the growth rate is new
        start_deposit = F5.F5_RESIDUAL_FRACTION * deposit_at_end
        rate_per_h = 1 / draw_cycle_time(rng)

    # the cooler itself is never replaced: one installed item for the whole system lifetime
    hours = np.arange(C.SYSTEM_LIFETIME_H + 1)
    H5 = np.where(np.isnan(deposit), np.nan, observe_H5(rng, np.nan_to_num(deposit), hours))
    H4 = np.where(np.isnan(deposit), np.nan, observe_H4(rng, np.nan_to_num(deposit), hours))
    installations = [installation_record(1, 0.0, None, C.SYSTEM_LIFETIME_H, "censored", float(H5[~np.isnan(H5)][-1]))]

    # no monitoring decisions in F5 (the indicators are for anomaly detection): no alerts, no monitoring cost
    realization = realization_summary({"H4": H4, "H5": H5}, installations, maintenance_reports, [], 0)
    # the true deposit in each hour: known only in the simulation, used to judge the alarms of the
    # anomaly detection (f5_cooler/anomaly_detection.py); not written to the CMMS
    realization["deposit"] = deposit
    return realization
