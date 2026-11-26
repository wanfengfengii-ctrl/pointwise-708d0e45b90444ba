from dataclasses import dataclass
from http.client import HTTPException
import json
from urllib.parse import urlencode
from urllib.request import urlopen

from desk.sessions import ExhibitSession


@dataclass(frozen=True)
class StationConfirmation:
    sequence: int
    receipt_id: int
    release_id: str
    caption_id: str
    revision_id: int
    paragraph_id: str
    source: str
    lines: tuple[str, ...]


@dataclass(frozen=True)
class StationConfirmationSnapshot:
    station_id: str
    upper_bound: int
    displays: tuple[StationConfirmation, ...]


class StationReadError(Exception):
    pass


def _confirmation(raw):
    item = StationConfirmation(**raw)
    integers = (item.sequence, item.receipt_id, item.revision_id)
    labels = (item.release_id, item.caption_id, item.paragraph_id, item.source)
    if (any(type(value) is not int or value <= 0 for value in integers)
            or any(not isinstance(value, str) or not value.strip() for value in labels)
            or not isinstance(item.lines, list) or not item.lines
            or any(not isinstance(line, str) for line in item.lines)):
        raise ValueError('确认记录字段无效')
    return StationConfirmation(**{**raw, 'lines': tuple(item.lines)})


def read_station_confirmations(station_url: str, station_id: str) -> StationConfirmationSnapshot:
    url = station_url.rstrip('/') + '/api/confirmed?' + urlencode({'station_id': station_id})
    try:
        with urlopen(url, timeout=3) as response:
            raw = json.load(response)
        if raw['station_id'] != station_id or not isinstance(raw['displays'], list):
            raise ValueError('展台确认快照的展台号或记录格式不符')
        displays = tuple(_confirmation(item) for item in raw['displays'])
        sequences = {item.sequence for item in displays}
        upper = raw['upper_bound']
        if type(upper) is not int or len(sequences) != len(displays) or upper != max(sequences, default=0):
            raise ValueError('确认快照的序号或上界无效')
    except (OSError, HTTPException, ValueError, TypeError, KeyError) as error:
        raise StationReadError(f'无法读取展台 {station_id} 的确认快照') from error
    return StationConfirmationSnapshot(station_id, upper, displays)


def collect_session_displays(station_url: str, session: ExhibitSession) -> StationConfirmationSnapshot:
    snapshot = read_station_confirmations(station_url, session.station_id)
    if snapshot.upper_bound < session.lower_bound:
        raise StationReadError('确认快照上界早于开场游标')
    in_range = (item for item in snapshot.displays if session.lower_bound < item.sequence <= snapshot.upper_bound)
    return StationConfirmationSnapshot(snapshot.station_id, snapshot.upper_bound,
                                       tuple(sorted(in_range, key=lambda item: item.sequence)))
