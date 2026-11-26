from dataclasses import dataclass
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import urlopen

from desk.collect import StationConfirmation
from release.codec import decode_package
from release.package import CaptionPackage, find_caption


@dataclass(frozen=True)
class ReconciledDisplay:
    sequence: int
    receipt_id: int
    release_id: str
    caption_id: str
    revision_id: int
    paragraph_id: str
    source: str
    lines: tuple[str, ...]


class ReconciliationError(Exception):
    pass


def fetch_archive_package(archive_url: str, release_id: str) -> CaptionPackage:
    url = archive_url.rstrip('/') + '/release/package?' + urlencode({'release_id': release_id})
    try:
        with urlopen(url, timeout=3) as response:
            package = decode_package(response.read())
    except (OSError, HTTPException, ValueError) as error:
        raise ReconciliationError(f'无法领取封存发行 {release_id}') from error
    if package.release_id != release_id:
        raise ReconciliationError(f'领取到的发行号与 {release_id} 不符')
    return package


def reconcile_displays(archive_url: str, displays: tuple[StationConfirmation, ...]):
    packages = {}
    entries = []
    for item in displays:
        if item.release_id not in packages:
            packages[item.release_id] = fetch_archive_package(archive_url, item.release_id)
        try:
            caption = find_caption(packages[item.release_id], item.caption_id)
        except KeyError as error:
            raise ReconciliationError(f'发行归档缺少实显 #{item.sequence} 的字幕') from error
        if (item.revision_id, item.paragraph_id, item.source, item.lines) != (
                caption.revision_id, caption.paragraph_id, caption.source, caption.lines):
            raise ReconciliationError(f'实显 #{item.sequence} 的行文或出处与归档不符')
        entries.append(ReconciledDisplay(item.sequence, item.receipt_id, item.release_id, item.caption_id,
                                         caption.revision_id, caption.paragraph_id, caption.source, item.lines))
    return tuple(entries)
