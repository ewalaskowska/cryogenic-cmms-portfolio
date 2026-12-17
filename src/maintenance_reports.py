"""Records of the CMMS: the dictionaries shared by all strategies and the maintenance reports.

The maintenance_policy.py of each failure mode decides what happens to the items (the logic of the strategies);
this file only fills the records. Every report has the same fields (REPORT_TEMPLATE), whatever
the maintenance activity, so all reports of a realization go to one list and the number of
reports of each kind can be read from it directly.

Naming: *_time is a moment on the time axis of the system (hours since the start of the system
lifetime), *_h is a duration (number of hours that passed).
"""
from config import config_common as C
from config import config_f1 as F


# --- Dictionaries shared by all strategies --------------------------------------------------
# Each template lists the fields of one record. A new record is made as a copy,
# e.g. report = dict(REPORT_TEMPLATE), and then its fields are filled in. A copy is needed
# because appending the template itself would put the same dictionary in the list many times.

# One installed item (bearing, seal, ...) from its installation to its removal
INSTALLATION_TEMPLATE = {
    "item_id": None,            # number of the item in the realization: 1, 2, ...
    "installed_time": None,     # moment of the installation
    "removed_time": None,       # moment of the removal, None if it is alive at the end of the system lifetime
    "age_h": None,              # age at the removal, or the censored age at the end of the system lifetime
    "ended_by": None,           # "corrective", "planned" or "censored"
    "HI_at_end": None,          # health indicator at the removal or at the end of the system lifetime
}

# One maintenance work order
REPORT_TEMPLATE = {
    "report_id": None,                  # number of the work order: 1, 2, ...
    "item_id": None,                    # installed item the work order refers to
    "maintenance_activity": None,       # "corrective", "planned_replacement", "condition_based_replacement", "service", ...
    "activity_requested_time": None,    # failure, alert or scheduled date of the planned work
    "activity_performed_time": None,    # work finished, the compressor runs again
    "wait_h": None,                     # compressor stopped, waiting for the crew (0 for planned work)
    "work_h": None,                     # work time
    "downtime_h": None,                 # stop of the compressor (0 for work in a planned shutdown)
    "crew": None,                       # "fast", "slow", "workshop" (own crew) or "planned"
    "quench": None,                     # True if the downtime is longer than the quench limit
    "cost_part": None,                  # new part (bearing, seal, ...)
    "cost_labour": None,                # crew rate times work time
    "cost_downtime": None,              # lost production
    "cost_quench": None,                # quench penalty
    "cost_helium": None,                # helium lost (F2: leak of the removed seal over its life and while waiting)
    "cost_total": None,                 # sum of the costs above
}

# One alert raised by the monitoring of a health indicator (CBM)
ALERT_TEMPLATE = {
    "item_id": None,            # installed item the alert refers to
    "alert_time": None,         # moment of the alert (F1: end of the month whose mean H1 reached the alert level)
    "HI_value": None,           # value of the indicator that raised the alert (F1: monthly mean of H1)
    "outcome": None,            # "replaced", "failed_during_lead_time" or "pending" (replacement after the end of the system lifetime)
}

# One realization: the history of one compressor over the system lifetime.
# The lists and the indicator array are made new in each strategy (None here), so that two
# realizations never share the same list.
REALIZATION_TEMPLATE = {
    "HI": None,                     # health indicator of the compressor (H1 hourly, H3 daily, ...), NaN during downtime;
                                    # a dictionary {indicator: array} if the failure mode has several (F5: H4, H5)
    "installations": None,          # list of installation dictionaries
    "maintenance_reports": None,    # list of report dictionaries
    "alerts": None,                 # list of alert dictionaries, empty for CM, PM1, PM2
    "n_items": None,                # number of items used (bearings, seals, ...)
    "n_corrective": None,           # number of corrective repairs
    "n_planned": None,              # number of planned replacements
    "n_service": None,              # number of yearly services
    "n_quench": None,               # number of quenches
    "total_downtime_h": None,       # sum of the downtimes
    "availability": None,           # 1 - total_downtime_h / system lifetime
    "monitoring_cost": None,        # CBM only, 0 otherwise
    "total_cost": None,             # sum of cost_total of all reports + monitoring_cost
}


# --- Installed items -------------------------------------------------------------------------------

def installation_record(item_id, installed_time, removed_time, age_h, ended_by, HI_at_end):
    """One item (bearing, seal, ...) installed in the compressor.

    removed_time is None and ended_by is "censored" for the item that is still running at the
    end of the system lifetime; its age_h is then the censored age."""
    installation = dict(INSTALLATION_TEMPLATE)
    installation["item_id"] = item_id
    installation["installed_time"] = installed_time
    installation["removed_time"] = removed_time
    installation["age_h"] = age_h
    installation["ended_by"] = ended_by
    installation["HI_at_end"] = HI_at_end
    return installation


def alert_record(item_id, alert_time, HI_value, outcome):
    """One alert raised from a health indicator (F1: monthly mean of H1, CBM)."""
    alert = dict(ALERT_TEMPLATE)
    alert["item_id"] = item_id
    alert["alert_time"] = alert_time
    alert["HI_value"] = HI_value
    alert["outcome"] = outcome
    return alert


# --- Maintenance reports --------------------------------------------------------------------

def corrective_report(failure_time, item_id, report_id, repair):
    """Corrective repair after a failure.

    repair is the result of corrective_repair(rng) in maintenance_policy.py: waiting time for
    the crew, work time and the rate of the crew. The failure is the request; the compressor is
    stopped from the failure until the end of the repair."""
    downtime_h = repair["wait_h"] + repair["work_h"]

    report = dict(REPORT_TEMPLATE)
    report["report_id"] = report_id
    report["item_id"] = item_id
    report["maintenance_activity"] = "corrective"
    report["activity_requested_time"] = failure_time
    report["activity_performed_time"] = failure_time + downtime_h
    report["wait_h"] = repair["wait_h"]
    report["work_h"] = repair["work_h"]
    report["downtime_h"] = downtime_h

    if repair["rate_per_h"] == F.F1_CREW_FAST_RATE_PER_H:
        report["crew"] = "fast"
    else:
        report["crew"] = "slow"

    report["quench"] = downtime_h > F.F1_QUENCH_LIMIT_H

    report["cost_part"] = F.F1_BEARING_COST
    report["cost_labour"] = repair["rate_per_h"] * repair["work_h"]
    report["cost_downtime"] = F.F1_DOWNTIME_COST_PER_DAY * downtime_h / 24
    if report["quench"]:
        report["cost_quench"] = F.F1_QUENCH_PENALTY
    else:
        report["cost_quench"] = 0
    report["cost_helium"] = 0
    report["cost_total"] = (report["cost_part"] + report["cost_labour"]
                            + report["cost_downtime"] + report["cost_quench"])
    return report


def service_report(service_time, item_id, report_id):
    """Yearly service (lubrication, cleaning, oil adjustment), done in a planned shutdown of the
    plant: the compressor would not run anyway, so there is no downtime and no lost production."""
    report = dict(REPORT_TEMPLATE)
    report["report_id"] = report_id
    report["item_id"] = item_id
    report["maintenance_activity"] = "service"
    report["activity_requested_time"] = service_time
    report["activity_performed_time"] = service_time + F.F1_SERVICE_H
    report["wait_h"] = 0
    report["work_h"] = F.F1_SERVICE_H
    report["downtime_h"] = 0
    report["crew"] = "planned"
    report["quench"] = False
    report["cost_part"] = 0
    report["cost_labour"] = F.F1_SERVICE_RATE_PER_H * F.F1_SERVICE_H
    report["cost_downtime"] = 0
    report["cost_quench"] = 0
    report["cost_helium"] = 0
    report["cost_total"] = report["cost_labour"]
    return report


def planned_replacement_report(requested_time, work_start_time, item_id, report_id,
                               in_planned_shutdown):
    """Planned replacement of the F1 bearing before its failure.

    PM2: the replacement age is known in advance, so the work is scheduled in a planned shutdown
         (in_planned_shutdown = True): no downtime, no lost production. requested_time and
         work_start_time are both the date of the replacement.
    CBM: the replacement follows an alert raised from H1, so it is not in a planned shutdown
         (in_planned_shutdown = False): the compressor stops for the work. requested_time is the
         alert, work_start_time is the alert plus the lead time; during the lead time the
         compressor still runs, so the lead time is not downtime."""
    work_h = F.F1_PLANNED_REPLACEMENT_H

    report = dict(REPORT_TEMPLATE)
    report["report_id"] = report_id
    report["item_id"] = item_id
    if in_planned_shutdown:
        report["maintenance_activity"] = "planned_replacement"          # PM: scheduled replacement
    else:
        report["maintenance_activity"] = "condition_based_replacement"  # CBM: replacement after an alert
    report["activity_requested_time"] = requested_time
    report["activity_performed_time"] = work_start_time + work_h
    report["wait_h"] = 0
    report["work_h"] = work_h

    if in_planned_shutdown:
        report["downtime_h"] = 0
    else:
        report["downtime_h"] = work_h

    report["crew"] = "planned"
    report["quench"] = False
    report["cost_part"] = F.F1_BEARING_COST
    report["cost_labour"] = F.F1_PLANNED_RATE_PER_H * work_h
    report["cost_downtime"] = F.F1_DOWNTIME_COST_PER_DAY * report["downtime_h"] / 24
    report["cost_quench"] = 0
    report["cost_helium"] = 0
    report["cost_total"] = (report["cost_part"] + report["cost_labour"]
                            + report["cost_downtime"] + report["cost_quench"])
    return report


def make_report(report_id, item_id, maintenance_activity, requested_time, work_start_time,
                wait_h, work_h, downtime_h, crew, quench,
                cost_part, cost_labour, cost_downtime, cost_quench, cost_helium):
    """Any maintenance report from its values; the total cost is the sum of the parts.

    Used by the failure modes whose reports are not built by the F1 functions above
    (their costs are in their own config)."""
    report = dict(REPORT_TEMPLATE)
    report["report_id"] = report_id
    report["item_id"] = item_id
    report["maintenance_activity"] = maintenance_activity
    report["activity_requested_time"] = requested_time
    report["activity_performed_time"] = work_start_time + work_h
    report["wait_h"] = wait_h
    report["work_h"] = work_h
    report["downtime_h"] = downtime_h
    report["crew"] = crew
    report["quench"] = quench
    report["cost_part"] = cost_part
    report["cost_labour"] = cost_labour
    report["cost_downtime"] = cost_downtime
    report["cost_quench"] = cost_quench
    report["cost_helium"] = cost_helium
    report["cost_total"] = cost_part + cost_labour + cost_downtime + cost_quench + cost_helium
    return report


# --- Realization ---
# Maintenance activities of all failure modes, grouped for the counts of a realization
CORRECTIVE_ACTIVITIES = {"corrective", "corrective_cleaning"}      # after a failure
PLANNED_REPLACEMENT_ACTIVITIES = {"planned_replacement",           # renewal before a failure: on a schedule (PM)
                                  "condition_based_replacement"}   # or after an alert (CBM)
SERVICE_ACTIVITIES = {"service", "cleaning"}                        # periodic work that does not renew the item-------------------------------------------------------------------------

def realization_summary(HI_compressor, installations, maintenance_reports, alerts, monitoring_cost):
    """One realization: the records of the compressor over the system lifetime and the numbers
    counted from them. The same for every strategy: what differs between the strategies is only
    what is in the lists (e.g. no planned replacements in CM, no alerts outside CBM)."""
    total_downtime_h = 0
    total_cost = monitoring_cost                    # monitoring is paid whatever happens to the items
    n_corrective = 0
    n_planned = 0
    n_service = 0
    n_quench = 0
    for report in maintenance_reports:
        total_downtime_h = total_downtime_h + report["downtime_h"]
        total_cost = total_cost + report["cost_total"]
        if report["maintenance_activity"] in CORRECTIVE_ACTIVITIES:
            n_corrective = n_corrective + 1
        if report["maintenance_activity"] in PLANNED_REPLACEMENT_ACTIVITIES:
            n_planned = n_planned + 1
        if report["maintenance_activity"] in SERVICE_ACTIVITIES:
            n_service = n_service + 1
        if report["quench"]:
            n_quench = n_quench + 1

    realization = dict(REALIZATION_TEMPLATE)
    realization["HI"] = HI_compressor
    realization["installations"] = installations
    realization["maintenance_reports"] = maintenance_reports
    realization["alerts"] = alerts
    realization["n_items"] = len(installations)
    realization["n_corrective"] = n_corrective
    realization["n_planned"] = n_planned
    realization["n_service"] = n_service
    realization["n_quench"] = n_quench
    realization["total_downtime_h"] = total_downtime_h
    realization["availability"] = 1 - total_downtime_h / C.SYSTEM_LIFETIME_H
    realization["monitoring_cost"] = monitoring_cost
    realization["total_cost"] = total_cost
    return realization
