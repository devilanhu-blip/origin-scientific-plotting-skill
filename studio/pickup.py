"""Local pickup of one checked publication. This module never runs or changes a task."""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import io
from pathlib import Path
import re
import secrets
import zipfile

from . import continuation, history, visual_review
from .selection import ChoiceError, require, redirected
from .workspace import JOB, root_path, safe_job

STALE = "文件、任务或目检记录已变化。请刷新列表，核对当前版本再取件。"
PAYLOAD = re.compile(r"delivery/(?:project\.opju|(?:graph|corrected)\.(?:png|pdf))")


def stamp(item):
    """A comparison value, never an authorization to use or publish an input."""
    check = item["local_review"]
    return check["state"] + ":" + check.get("sha256", "")


@dataclass(frozen=True)
class Reference:
    run: str
    published: str
    review: str

    @classmethod
    def from_view(cls, item):
        return cls(item["run_id"], item["published_sha256"], stamp(item))

    def check(self, item):
        require(self == Reference.from_view(item), STALE)


@dataclass(frozen=True)
class Grant:
    scope: str
    root: Path
    record: Reference
    path: str = ""
    digest: str = ""
    via: Reference | None = None


def grant(app, ticket):
    key = ("history-file/" if ticket.path else "delivery-set/") + secrets.token_urlsafe(18)
    app.access[key] = ticket
    if len(app.access) > 192:
        del app.access[next(iter(app.access))]
    return key


def retire(app, root, record):
    """Discard issued links together when a member of the checked set goes stale."""
    for grants in (app.access, app.files):
        for key, grant_info in list(grants.items()):
            if (grant_info.root == root and record in (grant_info.record, grant_info.via)):
                del grants[key]


def failed_ticket(app, ticket):
    """A stale link from another edition should not disable independent, valid copies."""
    if ticket.via is None:
        retire(app, ticket.root, ticket.record)
        return
    for ref in (ticket.via, ticket.record):
        try:
            ref.check(continuation._verified(ticket.root, ref.run, ref.published, False)[0])
        except history.FAILURES:
            retire(app, ticket.root, ref)
    # If both sides are now readable, the failed transition is still unusable.
    for key, other in list(app.access.items()):
        if (other.root == ticket.root and other.record == ticket.record and other.via == ticket.via):
            del app.access[key]


def failed_view(app, root, run, expected, data):
    if not isinstance(data.get("review"), str):
        return
    ref = Reference(run, expected, data["review"])
    link = data.get("via")
    if type(link) is dict and all(type(link.get(k)) is str
                                  for k in ("run_id", "published_sha256", "review")):
        origin = Reference(link["run_id"], link["published_sha256"], link["review"])
        if JOB.fullmatch(origin.run) and re.fullmatch("[0-9a-f]{64}", origin.published):
            failed_ticket(app, Grant(data["scope"], root, ref, via=origin))
            return
    retire(app, root, ref)


def serve_file(app, key):
    with app.lock:
        grants = app.access if key.startswith("history-file/") else app.files
        require(not app.closing and key in grants, "本版链接已失效。请从最近工作重新核对。")
        ticket = grants[key]
        try:
            return checked_file(app, ticket)
        except history.FAILURES as exc:
            failed_ticket(app, ticket)
            raise ChoiceError(STALE) from exc


def _confirm_scope(app, ticket):
    require(ticket.scope in ("current", "archive") and not app.closing, STALE)
    s = app.studio
    root = s.runs if ticket.scope == "current" else getattr(s, "archive", None)
    require(root is not None and root_path(root, exists=True) == ticket.root, STALE)
    folder = ticket.root / ticket.record.run
    safe_job(ticket.root, folder)
    return folder


def _bound(app, ticket):
    folder = _confirm_scope(app, ticket)
    record = ticket.record
    item, checked, plan, hashes = continuation._verified(ticket.root, record.run, record.published, True)
    require(checked == folder, STALE)
    record.check(item)
    if ticket.via:
        match = history.verify_related(ticket.root, record.run, record.published,
                                       ticket.via.run, ticket.via.published)
        ticket.via.check(match)
    return item, folder, plan, hashes


def _bytes(folder, path, expected):
    file = folder / path
    require(not redirected(file) and not redirected(file.parent)
            and file.resolve(strict=True).is_relative_to(folder.resolve(strict=True)), STALE)
    raw = file.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, STALE)
    return file, raw


def _finish(app, ticket, item, checked):
    folder = _confirm_scope(app, ticket)
    history._check_again(folder, checked)
    require(visual_review.status(ticket.root, item) == item["local_review"], STALE)
    if ticket.via:
        record = ticket.record
        match = history.verify_related(ticket.root, record.run, record.published,
                                       ticket.via.run, ticket.via.published)
        ticket.via.check(match)


def checked_file(app, ticket):
    """The old single-file link must also fail if its companion was replaced."""
    item, folder, _, hashes = _bound(app, ticket)
    require(ticket.path and hashes.get(ticket.path) == ticket.digest
            and any(row["path"] == ticket.path for row in item["files"]), STALE)
    if ticket.path.startswith("delivery/"):
        require(item["local_review"]["state"] in ("verified", "missing"), STALE)
    result = _bytes(folder, ticket.path, ticket.digest)
    _finish(app, ticket, item, hashes)
    return result


def can_collect(item):
    return item["action"] == "native" and not item.get("read_only") and (
        item["local_review"]["state"] in ("verified", "missing") and bool(item["delivery_files"]))


def bundle(app, key):
    """Create in memory only after an explicit local request for the selected files."""
    require(isinstance(key, str) and key.startswith("delivery-set/") and key in app.access, STALE)
    ticket = app.access[key]
    require(not ticket.path, STALE)
    try:
        item, folder, plan, hashes = _bound(app, ticket)
        require(can_collect(item), "这份记录当前无法作为一套工程与图件取用。")
        files = item["delivery_files"]
        wanted = ["delivery/" + name for name in plan["delivery"]["files"]]
        require("delivery/project.opju" in wanted and len(wanted) >= 2
                and len(wanted) == len(set(wanted)) == len(files)
                and [row["path"] for row in files] == wanted, STALE)
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as zipped:
            for row in files:
                path = row["path"]
                require(PAYLOAD.fullmatch(path) and row["purpose"] == "delivery"
                        and hashes[path] == row["sha256"], STALE)
                _, raw = _bytes(folder, path, row["sha256"])
                # Keep a task-specific directory, never absolute paths or operator names.
                zipped.writestr(zipfile.ZipInfo(folder.name + "/" + path), raw)
        _finish(app, ticket, item, hashes)
        return folder.name + "-delivery.zip", output.getvalue()
    except history.FAILURES as exc:
        failed_ticket(app, ticket)
        raise ChoiceError(STALE) from exc


def associated(runs, run, expected, review):
    before = Reference(run, expected, review)
    item = continuation._verified(runs, run, expected, False)[0]
    before.check(item)
    result = history.related_editions(runs, run, expected)
    before.check(continuation._verified(runs, run, expected, False)[0])
    return result


def related_source(runs, run, expected, link):
    require(type(link) is dict and set(link) == {"run_id", "published_sha256", "review"}
            and all(isinstance(v, str) for v in link.values())
            and JOB.fullmatch(link["run_id"]) and re.fullmatch("[0-9a-f]{64}", link["published_sha256"]), STALE)
    via = Reference(link["run_id"], link["published_sha256"], link["review"])
    match = history.verify_related(runs, run, expected, via.run, via.published)
    via.check(match)
    return via
