"""Maintenance strategies: one function per strategy (CM, PM1, PM2, CBM).

A strategy gets the life path of the first bearing and the random number generator, and generates
one realization: the history of one compressor over the whole system lifetime. After each failure
or planned replacement the strategy draws the life path of the next new bearing (one_cycle(rng))
and applies the same strategy to it, until the end of the system lifetime.

Naming: *_time is a moment on the time axis of the system (hours since the start of the system
lifetime), *_h is a duration (number of hours that passed).

The realization is a dictionary (REALIZATION_TEMPLATE in src/maintenance_reports.py) that holds:
    "HI"                    H1 of the compressor in each hour of the system lifetime, the H1 of the
                            consecutive bearings glued together, NaN during downtime
    "installations"         list of installation dictionaries (INSTALLATION_TEMPLATE), one per installed bearing
    "maintenance_reports"   list of report dictionaries (REPORT_TEMPLATE), one per work order
                            (corrective repair, planned replacement, yearly service)
    "alerts"                list of alert dictionaries (ALERT_TEMPLATE), CBM only, empty otherwise
    summary                 numbers of bearings, repairs, replacements, services and quenches,
                            total downtime, availability and costs
"""
import numpy as np
from config import config_common as C
from config import config_f1 as F
from f1_bearing.degradation_generator import one_cycle
from f1_bearing.train import monthly_mean, MONTH_H

def degradation_progression_adjustment(path):
    """The function adjusts the degradation progression taking into account impact of the service.

    The change in the degradation is modeled by the effective age of the bearing.
    The effective age is derived from the cumulative sum of degradation speeds and further used to index the original H1 readings, 
    so that the degradation progression is slowed down (spread over time) and differs from the real operating time of the bearing."""

    # real hours since the installation of the bearing: 0, 1, 2, ..., system lifetime
    real_hours = C.SYSTEM_HOURS
    # number of hourly H1 values in the life path (new bearing to failure, no service)  
    life_path_length = path["H1"].size

    # age multiplier in the first year, in the second year and in later years, relative to a bearing without service
    first_year_age_multiplier, second_year_age_multiplier, later_years_age_multiplier = F.F1_AGE_MULTIPLIER_WITH_SERVICE
 
    # age multiplier in each real hour: np.select checks the conditions one by one for each element of the array
    # and takes the value of the first condition that is true (before the first service, before the second, later)
    age_multiplier = np.select([real_hours < F.F1_SERVICE_INTERVAL_H,
                                real_hours < 2 * F.F1_SERVICE_INTERVAL_H],
                               [first_year_age_multiplier, second_year_age_multiplier],
                               default=later_years_age_multiplier)
 
    # effective age in each real hour: the age multiplier times the length of the step (1 hour)
    effective_age_hour = age_multiplier * C.SAMPLE_STEP_H
 
    # effective age at the start of each real hour: the ages added in the preceding hours summed up,
    # so hour 0 has age 0 (cumsum alone would give the age at the end of the hour)
    effective_age = np.cumsum(effective_age_hour) - effective_age_hour
 
    # real hours in which the failure of the serviced bearing has occured
    # compares effective age vector with the life path in scalar. -1 corrects for indexing from 0, the last index of the life path is life_path_length - 1
    reached_failure = effective_age >= life_path_length - 1
 
    if reached_failure.any():
        # np.argmax returns the index of the first maximum value in the array. In this case the first TRUE: the failure hour
        failure_h = int(np.argmax(reached_failure))
        # only the hours up to the failure are of interest (+ 1 because the slice excludes its end)
        effective_age = effective_age[0:failure_h + 1]
    else:
        # the bearing does not fail within the system lifetime (it outlives it)
        failure_h = None
 
    # H1 in each real hour = H1 of the life path at the effective age (astype(int) rounds down to a whole hour)
    # the age multiplier is at most 1, so the effective age in the failure hour is below the next hour of the life path
    H1 = path["H1"][effective_age.astype(int)]
 
    return H1, failure_h
 
def alert_time_h(H1):
    """Hour at which the alert is raised: the end of the first month whose mean H1 is at
    least the alert level. None if the mean never reaches it."""
    means = monthly_mean(H1)
    above = means >= F.F1_H1_ALERT
    if not above.any():
        return None
    return (int(np.argmax(above)) + 1) * MONTH_H # add one month because the alert is raised at the end of the month and convert months to hours
 
 
def alert_month_mean(H1, alert_h):
    """Mean H1 of the month that raised the alert (the month that ends at alert_h)."""
    month_index = alert_h // MONTH_H - 1                       # alert_h is the end of that month, counted from 1
    return float(monthly_mean(H1)[month_index])


def corrective_repair(rng):
    """Corrective repair: waiting time for the crew, work time and the rate of the crew."""
    sigma = F.F1_REPAIR_WORK_SIGMA # standard deviation of the logarithm of the work time (assumption)
    work_h = rng.lognormal(np.log(F.F1_REPAIR_WORK_MEAN_H) - sigma ** 2 / 2, sigma) # mean of the lognormal distribution = exp(mu + sigma^2 / 2) 
    
    if rng.random() < F.F1_CREW_FAST_PROBABILITY:           # get a random number between 0 and 1 and compares with the condition for the crew being fast. 
        # fast crew: arrives so that the repair is finished within the quench limit
        wait_h = rng.uniform(0, max(0.0, F.F1_QUENCH_LIMIT_H - work_h)) # non informed uniform distribution between 0 and the maximum waiting time  
        rate_per_h = F.F1_CREW_FAST_RATE_PER_H
    else:
        wait_h = rng.uniform(*F.F1_CREW_SLOW_WAIT_H) # non informed uniform distribution between 72 and 168 hours
        rate_per_h = F.F1_CREW_SLOW_RATE_PER_H
    return {"wait_h": wait_h, "work_h": work_h, "rate_per_h": rate_per_h}
 

def cbm_bearing_renewal(path):
    """Renewal of one bearing under CBM: the serviced bearing is replaced after the lead time if the
    alert comes in time, otherwise it fails.

    Returns the serviced H1, the age of the alert (None if no alert before the failure), the age
    of the renewal of the bearing (np.inf if it neither fails nor is replaced within the system
    lifetime) and how it ends ("planned" or "corrective")."""
    # the serviced bearing: slowed-down H1 and its failure age (None if it does not fail within the system lifetime)
    H1_bearing_serviced, failure_h = degradation_progression_adjustment(path)
    if failure_h is None:
        failure_h = np.inf                                     # no failure within the system lifetime

    # alert: end of the first month whose mean H1 reaches the alert level (age of the bearing)
    alert_h = alert_time_h(H1_bearing_serviced)
    if alert_h is not None and alert_h >= failure_h:
        alert_h = None                                         # the month with the alert ends after the failure: no warning in time

    # planned replacement if it comes before the failure, otherwise the failure
    if alert_h is not None and alert_h + F.F1_LEAD_TIME_H < failure_h:
        renewal_age_h = alert_h + F.F1_LEAD_TIME_H                 # replacement after the lead time
        ended_by = "planned"
    else:
        renewal_age_h = failure_h                                  # failure (np.inf if it never fails)
        ended_by = "corrective"
    return H1_bearing_serviced, alert_h, renewal_age_h, ended_by

# --- Records of the CMMS (templates and maintenance reports) ------------------------------
# The dictionaries and the functions that fill the maintenance reports are in src/maintenance_reports.py
from maintenance_reports import (INSTALLATION_TEMPLATE, ALERT_TEMPLATE, REALIZATION_TEMPLATE,
                                 corrective_report, service_report, planned_replacement_report,
                                 realization_summary, installation_record, alert_record)


# --- Strategies: each generates one realization of the compressor over the system lifetime ---
 
def cm_strategy(path, rng):
    """Corrective maintenance: nothing is done until the bearing fails."""

    maintenance_reports = []                   # empty list for all the maintenance report for the cm strategy on one H1_Compressor bearing realization
    bearings            = []                   # empty list for all bearing in one realization
    H1_compressor = np.full(C.SYSTEM_LIFETIME_H + 1, np.nan)   # empty array for the H1 of the compressor, filled with NaN values at first, to be filled with the H1 of each bearing from its installation hour
    
    
    # System at time t=0 with the bearing from test_dataset
    bearing_id = 1                                                  
    installed_time = 0.0                                       # first bearing installed when system is new                          
    failure_time = installed_time + path["H1"].size - 1        # T_F of the bearing on the time axis of the system

    # each pass of the loop is one bearing that fails within the system lifetime
    while failure_time <= C.SYSTEM_LIFETIME_H:

        # H1 of this bearing glued into the H1 of the compressor, from its installation to its failure
        start = int(installed_time)                               # first whole hour of operation of this bearing
        H1_compressor[start:start + path["H1"].size] = path["H1"] # fill H1_compressor with H1 from the first bearing

        # corrective repair: crew, waiting, work, downtime, and its maintenance report
        repair = corrective_repair(rng)
        report = corrective_report(failure_time, bearing_id, len(maintenance_reports) + 1, repair)
        maintenance_reports.append(report)
        downtime_h = report["downtime_h"]

        # record of the failed bearing
        bearings.append(installation_record(bearing_id, installed_time, failure_time, path["H1"].size - 1, "corrective", path["H1"][-1]))

        # the next bearing: installed after the repair, with a new life path
        installed_time = failure_time + downtime_h
        bearing_id = bearing_id + 1
        path = one_cycle(rng)
        failure_time = installed_time + path["H1"].size - 1

    # after the loop: the last bearing outlives the system lifetime (censored),
    # but only if it was installed before the end (the last repair may end after it)
    if installed_time <= C.SYSTEM_LIFETIME_H:
        start = int(installed_time)
        age_h = C.SYSTEM_LIFETIME_H - start                    # censored age at the end of the system lifetime
        H1_compressor[start:] = path["H1"][:age_h + 1]

        bearings.append(installation_record(bearing_id, installed_time, None, age_h, "censored", path["H1"][age_h]))

    # the realization: records and the numbers counted from them (src/maintenance_reports.py)
    return realization_summary(H1_compressor, bearings, maintenance_reports, [], 0)   # no monitoring in CM: no alerts, no monitoring cost


 
def pm1_strategy(path, rng):
    """Preventive maintenance 1: yearly service (lubrication, cleaning, oil adjustment).

    The service slows down the degradation, it does not renew the bearing, so the bearing still fails, only later."""
    #1.  empty list for dictionaries of the corrective maintenance events (one per bearing) costs and so on
    # 2. bearing1 = one_cycle(rng)  # simulate the life path of the first bearing from new to failure
        # run slow degradation function to get the new H1 readings and the new failure time
    # 3.  check condition is bearing T_F < SYSTEM_LIFETIME_H 
       # run corrsctive_repair(rng) to get the repair time and cost and log it to the list 
       # 4.  bearing2 = one_cycle(rng)  # simulate the life path of the second bearing from new to failure
               # run degradation_progression_adjustment 
       # 5.  check condition is bearing T_F < SYSTEM_LIFETIME_H
    # do it until the system lifetime is reached. and add the cumulative cost to the list/dictionary.

    maintenance_reports = []                                    # empty list for all the maintenance report for the cm strategy on one H1_Compressor bearing realization
    bearings            = []                                    # empty list for all bearing in one realization
    H1_compressor = np.full(C.SYSTEM_LIFETIME_H + 1, np.nan)    # empty array for the H1 of the compressor, filled with NaN values at first, to be filled with the H1 of each bearing from its installation hour
    
    
    # System at time t=0 with the bearing from test_dataset
    bearing_id = 1                                                  
    installed_time = 0.0    
    H1_bearing_serviced, failure_h= degradation_progression_adjustment(path)                                     # first bearing installed when system is new                          
    if failure_h is None:                                                     
        failure_time = np.inf                                                                                       # the serviced bearing does not fail within the system lifetime
    else:
        failure_time = installed_time + failure_h                                                                    # T_F of the serviced bearing on the time axis of the system

    # each pass of the loop is one bearing that fails within the system lifetime
    while failure_time <= C.SYSTEM_LIFETIME_H:

        # H1 of this bearing glued into the H1 of the compressor, from its installation to its failure
        start = int(installed_time)                                             # first whole hour of operation of this bearing
        H1_compressor[start:start + H1_bearing_serviced.size] = H1_bearing_serviced    # fill H1_compressor with H1 from the first bearing

        # yearly services of this bearing before its failure                 
        service_time = installed_time + F.F1_SERVICE_INTERVAL_H                #  first service one year after the installation
        while service_time < failure_time:                                     #  only services before the failure
            report = service_report(service_time, bearing_id, len(maintenance_reports) + 1)   
            maintenance_reports.append(report)                                
            service_time = service_time + F.F1_SERVICE_INTERVAL_H              # the next service a year later


        # corrective repair: crew, waiting, work, downtime, and its maintenance report
        repair = corrective_repair(rng)
        report = corrective_report(failure_time, bearing_id, len(maintenance_reports) + 1, repair)
        maintenance_reports.append(report)
        downtime_h = report["downtime_h"]

        # record of the failed bearing
        bearings.append(installation_record(bearing_id, installed_time, failure_time, failure_h, "corrective", H1_bearing_serviced[-1]))

        # the next bearing: installed after the repair, with a new life path
        installed_time = failure_time + downtime_h
        bearing_id = bearing_id + 1
        path = one_cycle(rng)
        H1_bearing_serviced, failure_h = degradation_progression_adjustment(path)   # the new bearing is serviced too
        if failure_h is None:                                                     
            failure_time = np.inf                                                                                       # the serviced bearing does not fail within the system lifetime
        else:
            failure_time = installed_time + failure_h   

    # after the loop: the last bearing outlives the system lifetime (censored),
    # but only if it was installed before the end (the last repair may end after it)
    if installed_time <= C.SYSTEM_LIFETIME_H:
        start = int(installed_time)
        age_h = C.SYSTEM_LIFETIME_H - start                    # censored age at the end of the system lifetime
        H1_compressor[start:] = H1_bearing_serviced[:age_h + 1]   # serviced H1 up to the end of the system lifetime

        # yearly services of the last bearing until the end of the system lifetime (none exactly at the end)
        service_time = installed_time + F.F1_SERVICE_INTERVAL_H
        while service_time < C.SYSTEM_LIFETIME_H:
            report = service_report(service_time, bearing_id, len(maintenance_reports) + 1)
            maintenance_reports.append(report)
            service_time = service_time + F.F1_SERVICE_INTERVAL_H

        bearings.append(installation_record(bearing_id, installed_time, None, age_h, "censored", H1_bearing_serviced[age_h]))

    # the realization: records and the numbers counted from them (src/maintenance_reports.py)
    return realization_summary(H1_compressor, bearings, maintenance_reports, [], 0)   # no monitoring in PM1: no alerts, no monitoring cost

 
def pm2_strategy(path, rng, replacement_age_h=F.F1_PM2_REPLACEMENT_AGE_H):
    """Preventive maintenance 2: the bearing is renewed at a fixed age, if it has not failed before.

    replacement_age_h is the maintenance interval M, counted from the installation of each
    bearing; the default is the common-practice value of the configuration (pm2_optimization.py
    checks it against other intervals)."""

    maintenance_reports = []                                   # all work orders of this realization
    bearings = []                                              # all bearings installed in this realization
    H1_compressor = np.full(C.SYSTEM_LIFETIME_H + 1, np.nan)   # H1 of the compressor in each hour, NaN during downtime

    # planned replacement age, counted from the installation of each bearing (whole hours: it is an index of H1)
    replacement_age_h = int(replacement_age_h)

    # System at time t=0 with the bearing from test_dataset (no yearly service in PM2: the raw life path)
    bearing_id = 1
    installed_time = 0.0
    T_F = path["H1"].size - 1                                  # age at the failure of this bearing
    renewal_age_h = min(T_F, replacement_age_h)                    # its renewal: failure or planned replacement, whichever comes first
    bearing_renewal_time = installed_time + renewal_age_h                      # the same renewal on the time axis of the system

    # each pass of the loop is one bearing removed within the system lifetime (failure or planned replacement)
    while bearing_renewal_time <= C.SYSTEM_LIFETIME_H:

        # H1 of this bearing glued into the H1 of the compressor, from its installation to its removal
        start = int(installed_time)
        H1_compressor[start:start + renewal_age_h + 1] = path["H1"][:renewal_age_h + 1]

        if T_F <= replacement_age_h:
            # failure before the planned replacement (or at the same hour): corrective repair, as in CM
            repair = corrective_repair(rng)
            report = corrective_report(bearing_renewal_time, bearing_id, len(maintenance_reports) + 1, repair)
            ended_by = "corrective"
        else:
            # planned replacement at the fixed age, scheduled in a planned shutdown: no downtime
            report = planned_replacement_report(bearing_renewal_time, bearing_renewal_time, bearing_id, len(maintenance_reports) + 1,
                                                in_planned_shutdown=True)
            ended_by = "planned"
        maintenance_reports.append(report)

        # record of the removed bearing
        bearings.append(installation_record(bearing_id, installed_time, bearing_renewal_time, renewal_age_h, ended_by,
                                       path["H1"][renewal_age_h]))

        # the next bearing: installed after the downtime (0 after a planned replacement), with a new life path
        installed_time = bearing_renewal_time + report["downtime_h"]
        bearing_id = bearing_id + 1
        path = one_cycle(rng)
        T_F = path["H1"].size - 1
        renewal_age_h = min(T_F, replacement_age_h)
        bearing_renewal_time = installed_time + renewal_age_h

    # after the loop: the last bearing outlives the system lifetime (censored),
    # but only if it was installed before the end (the last repair may end after it)
    if installed_time <= C.SYSTEM_LIFETIME_H:
        start = int(installed_time)
        age_h = C.SYSTEM_LIFETIME_H - start                    # censored age at the end of the system lifetime
        H1_compressor[start:] = path["H1"][:age_h + 1]
        bearings.append(installation_record(bearing_id, installed_time, None, age_h, "censored", path["H1"][age_h]))

    # the realization: records and the numbers counted from them (src/maintenance_reports.py)
    return realization_summary(H1_compressor, bearings, maintenance_reports, [], 0)   # no monitoring in PM2: no alerts, no monitoring cost




def cbm_strategy(path, rng):
    """Condition-based maintenance: the yearly service of PM1 plus monitoring of H1.

    When the alert is raised the replacement is ordered and carried out after the lead time.
    If the bearing fails before that, it is a failure: corrective repair as in CM, and the alert
    is recorded as failed_during_lead_time."""

    maintenance_reports = []                                   # all work orders of this realization
    bearings = []                                              # all bearings installed in this realization
    alerts = []                                                # all alerts raised from H1 in this realization
    H1_compressor = np.full(C.SYSTEM_LIFETIME_H + 1, np.nan)   # H1 of the compressor in each hour, NaN during downtime

    # System at time t=0 with the bearing from test_dataset
    bearing_id = 1
    installed_time = 0.0
    H1_bearing_serviced, alert_h, renewal_age_h, ended_by = cbm_bearing_renewal(path)
    bearing_renewal_time = installed_time + renewal_age_h                      # renewal of the bearing on the time axis of the system

    # each pass of the loop is one bearing removed within the system lifetime (failure or planned replacement)
    while bearing_renewal_time <= C.SYSTEM_LIFETIME_H:

        # H1 of this bearing glued into the H1 of the compressor, from its installation to its removal
        start = int(installed_time)
        H1_compressor[start:start + renewal_age_h + 1] = H1_bearing_serviced[:renewal_age_h + 1]

        # yearly services of this bearing before its removal
        service_time = installed_time + F.F1_SERVICE_INTERVAL_H
        while service_time < bearing_renewal_time:
            maintenance_reports.append(service_report(service_time, bearing_id, len(maintenance_reports) + 1))
            service_time = service_time + F.F1_SERVICE_INTERVAL_H

        if ended_by == "planned":
            # planned replacement ordered at the alert, done after the lead time (not in a planned shutdown)
            alert_time = installed_time + alert_h
            report = planned_replacement_report(alert_time, bearing_renewal_time, bearing_id, len(maintenance_reports) + 1,
                                                in_planned_shutdown=False)
            alerts.append(alert_record(bearing_id, alert_time, alert_month_mean(H1_bearing_serviced, alert_h),
                                       "replaced"))
        else:
            # failure before the replacement: corrective repair, as in CM
            repair = corrective_repair(rng)
            report = corrective_report(bearing_renewal_time, bearing_id, len(maintenance_reports) + 1, repair)
            if alert_h is not None:
                # the alert came, but the bearing failed during the lead time
                alerts.append(alert_record(bearing_id, installed_time + alert_h,
                                           alert_month_mean(H1_bearing_serviced, alert_h), "failed_during_lead_time"))
        maintenance_reports.append(report)

        # record of the removed bearing
        bearings.append(installation_record(bearing_id, installed_time, bearing_renewal_time, renewal_age_h, ended_by,
                                       H1_bearing_serviced[renewal_age_h]))

        # the next bearing: installed after the downtime, with a new life path
        installed_time = bearing_renewal_time + report["downtime_h"]
        bearing_id = bearing_id + 1
        path = one_cycle(rng)
        H1_bearing_serviced, alert_h, renewal_age_h, ended_by = cbm_bearing_renewal(path)   # the new bearing is serviced and monitored too
        bearing_renewal_time = installed_time + renewal_age_h

    # after the loop: the last bearing outlives the system lifetime (censored),
    # but only if it was installed before the end (the last repair may end after it)
    if installed_time <= C.SYSTEM_LIFETIME_H:
        start = int(installed_time)
        age_h = C.SYSTEM_LIFETIME_H - start                    # censored age at the end of the system lifetime
        H1_compressor[start:] = H1_bearing_serviced[:age_h + 1]

        # yearly services of the last bearing until the end of the system lifetime (none exactly at the end)
        service_time = installed_time + F.F1_SERVICE_INTERVAL_H
        while service_time < C.SYSTEM_LIFETIME_H:
            maintenance_reports.append(service_report(service_time, bearing_id, len(maintenance_reports) + 1))
            service_time = service_time + F.F1_SERVICE_INTERVAL_H

        # an alert raised before the end, with the replacement planned after the end
        if alert_h is not None and installed_time + alert_h <= C.SYSTEM_LIFETIME_H:
            alerts.append(alert_record(bearing_id, installed_time + alert_h,
                                       alert_month_mean(H1_bearing_serviced, alert_h), "pending"))

        bearings.append(installation_record(bearing_id, installed_time, None, age_h, "censored",
                                       H1_bearing_serviced[age_h]))

    # monitoring of H1 is paid every year of the system lifetime
    monitoring_cost = F.F1_MONITORING_COST_PER_YEAR * C.SYSTEM_LIFETIME_YEARS

    # the realization: records and the numbers counted from them (src/maintenance_reports.py)
    return realization_summary(H1_compressor, bearings, maintenance_reports, alerts, monitoring_cost)


STRATEGIES = {"CM": cm_strategy, "PM1": pm1_strategy, "PM2": pm2_strategy, "CBM": cbm_strategy}