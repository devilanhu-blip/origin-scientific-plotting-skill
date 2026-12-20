"""Frozen evidence set required at generation, worker exit and publication."""


def generated_names(plan):
    extra = ("calibration.json",) if "calibration" in plan["data_analysis"] else ()
    if "optical" in plan["data_analysis"]:
        extra += ("optical.json","optical.txt")
    if "inverse" in plan["data_analysis"]:
        extra += ("inverse.json","inverse.txt")
    if "arrhenius" in plan["data_analysis"]:
        extra += ("arrhenius.json","arrhenius.txt")
    if "replicates" in plan["data_analysis"]:
        extra += ("replicates.json","replicates.txt")
    job = plan["data_analysis"].get("job")
    if job:
        extra += ("job.json","job.txt")
        if job["baseline"]=="endpoints":
            extra += ("corrected.png","corrected.pdf")
            if plan["delivery"]["page"] in ("85mm","16:9"):
                extra += ("corrected-layout.json",)
            if plan["delivery"]["page"]=="85mm":
                extra += ("corrected-origin-original.pdf",)
    if plan["delivery"]["page"] == "85mm":
        extra += ("origin-original.pdf", "layout.json")
    if plan["delivery"]["page"] == "16:9":
        extra += ("layout.json",)
    return ("project.opju", "graph.png", "graph.pdf", *extra)
