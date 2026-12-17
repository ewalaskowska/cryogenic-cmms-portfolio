"""Maintenance policy of F2 (shaft seal): replacement at a fixed age or after a failure (PM).

The strategy generates one realization: the history of the shaft seal of one compressor over the
system lifetime. Each seal is removed at its planned replacement age (in a planned shutdown) or,
if it fails before, after its failure. A failure is the moment the leak reaches the failure
level; the compressor keeps running until the workshop crew arrives and stops only for the
replacement. After each removal the next new seal is drawn and the same policy applies to it.

Naming: *_time is a moment on the time axis of the system, *_h is a duration.
"""
import numpy as np

from config import config_common as C
from config import config_f2 as F2
from f2_seal.degradation_generator import draw_seal_life, leak_rate, helium_lost_kg, observe_H3
from maintenance_reports import installation_record, make_report, realization_summary


def corrective_seal_report(failure_time, life_h, item_id, report_id, rng):
    """Replacement of a seal after its failure: the crew arrives within a week, the compressor
    runs meanwhile at the failure leak rate, then stops for the replacement."""
    wait_h = rng.uniform(*F2.F2_CREW_WAIT_H)                   # compressor running, losing helium
    work_h = F2.F2_REPLACEMENT_WORK_H
    # helium lost by the seal over its life and while waiting at the failure leak rate
    helium_kg = helium_lost_kg(life_h, life_h) + (F2.F2_H3_FAIL - F2.F2_H3_BACKGROUND) * wait_h / 24
    return make_report(report_id, item_id, "corrective",
                       requested_time=failure_time,
                       work_start_time=failure_time + wait_h,
                       wait_h=wait_h, work_h=work_h,
                       downtime_h=work_h,                      # the compressor stops only for the work
                       crew="workshop", quench=False,
                       cost_part=F2.F2_SEAL_COST,
                       cost_labour=F2.F2_LABOUR_RATE_PER_H * work_h,
                       cost_downtime=F2.F2_DOWNTIME_COST_PER_DAY * work_h / 24,
                       cost_quench=0,
                       cost_helium=helium_kg * F2.F2_HELIUM_PRICE_PER_KG)


def planned_seal_report(replacement_time, life_h, item_id, report_id):
    """Replacement of a seal at the fixed age, scheduled in a planned shutdown: no downtime."""
    work_h = F2.F2_REPLACEMENT_WORK_H
    helium_kg = helium_lost_kg(F2.F2_PM_REPLACEMENT_AGE_H, life_h)   # helium lost by the seal until the replacement
    return make_report(report_id, item_id, "planned_replacement",
                       requested_time=replacement_time,
                       work_start_time=replacement_time,
                       wait_h=0, work_h=work_h,
                       downtime_h=0,                           # planned shutdown
                       crew="planned", quench=False,
                       cost_part=F2.F2_SEAL_COST,
                       cost_labour=F2.F2_LABOUR_RATE_PER_H * work_h,
                       cost_downtime=0,
                       cost_quench=0,
                       cost_helium=helium_kg * F2.F2_HELIUM_PRICE_PER_KG)


def pm_strategy(life_h, rng):
    """Preventive maintenance of the seal: replacement at F2_PM_REPLACEMENT_AGE_H or after a failure.

    life_h is the life of the first seal; every next seal is drawn inside with draw_seal_life(rng).
    Returns the realization (REALIZATION_TEMPLATE) with the daily H3 of the compressor in "HI"."""
    maintenance_reports = []                                   # all work orders of this realization
    installations = []                                         # all seals installed in this realization
    seal_periods = []                                          # (installed_time, end_of_running_time, life_h) of each seal, for H3

    replacement_age_h = F2.F2_PM_REPLACEMENT_AGE_H

    # System at time t=0 with the first seal
    item_id = 1
    installed_time = 0.0
    renewal_age_h = min(life_h, replacement_age_h)             # failure or planned replacement, whichever comes first
    renewal_time = installed_time + renewal_age_h

    # each pass of the loop is one seal renewed within the system lifetime
    while renewal_time <= C.SYSTEM_LIFETIME_H:
        if life_h <= replacement_age_h:
            # failure before the planned replacement: the crew comes, the compressor runs meanwhile
            report = corrective_seal_report(renewal_time, life_h, item_id, len(maintenance_reports) + 1, rng)
            ended_by = "corrective"
        else:
            # planned replacement at the fixed age
            report = planned_seal_report(renewal_time, life_h, item_id, len(maintenance_reports) + 1)
            ended_by = "planned"
        maintenance_reports.append(report)

        # the seal runs until the work starts (after a failure: also while waiting for the crew)
        work_start_time = report["activity_performed_time"] - report["work_h"]
        removed_age_h = work_start_time - installed_time
        installations.append(installation_record(item_id, installed_time, work_start_time, removed_age_h, ended_by,
                                                 leak_rate(min(removed_age_h, life_h), life_h)))
        seal_periods.append((installed_time, work_start_time, life_h))

        # the next seal: installed when the replacement is finished, with a new life
        installed_time = report["activity_performed_time"]
        item_id = item_id + 1
        life_h = draw_seal_life(rng)
        renewal_age_h = min(life_h, replacement_age_h)
        renewal_time = installed_time + renewal_age_h

    # after the loop: the last seal outlives the system lifetime (censored),
    # but only if it was installed before the end (the last replacement may end after it)
    if installed_time <= C.SYSTEM_LIFETIME_H:
        age_h = C.SYSTEM_LIFETIME_H - installed_time
        installations.append(installation_record(item_id, installed_time, None, age_h, "censored",
                                                 leak_rate(age_h, life_h)))
        seal_periods.append((installed_time, C.SYSTEM_LIFETIME_H, life_h))

    # daily H3 of the compressor: the leak of the seal running at each reading, NaN while no seal runs
    reading_times = np.arange(0, C.SYSTEM_LIFETIME_H + 1, F2.F2_H3_STEP_H)
    leak = np.full(reading_times.size, np.nan)
    for start, end, life in seal_periods:
        running = (reading_times >= start) & (reading_times <= end)
        age = reading_times[running] - start
        leak[running] = leak_rate(np.minimum(age, life), life)   # after a failure the leak stays at the failure level
    H3_compressor = np.where(np.isnan(leak), np.nan, observe_H3(rng, np.nan_to_num(leak)))

    return realization_summary(H3_compressor, installations, maintenance_reports, [], 0)   # no monitoring: no alerts, no monitoring cost
