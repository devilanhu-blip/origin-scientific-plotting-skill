"""Frozen evidence set required at generation, worker exit and publication."""


def generated_names(plan):
    extra = ("calibration.json",) if "calibration" in plan["data_analysis"] else ()
    if plan["delivery"]["page"] == "85mm":
        extra += ("origin-original.pdf", "layout.json")
    return ("project.opju", "graph.png", "graph.pdf", *extra)
