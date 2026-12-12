"""Frozen evidence set required at generation, worker exit and publication."""


def generated_names(plan):
    extra = ("calibration.json",) if "calibration" in plan["data_analysis"] else ()
    return ("project.opju", "graph.png", "graph.pdf", *extra)
