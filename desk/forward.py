"""馆务台经本机 HTTP 访问展台的申请接口与设备读面。"""
from http.client import HTTPException
import json
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from desk.collect import StationReadError
from web import Problem


class StationRequestMissing(Exception):
    """展台未查到该申请。"""


def _call_station(station_url, path, fields=None):
    url = station_url.rstrip('/') + path
    data = None if fields is None else urlencode(fields).encode('utf-8')
    request = Request(url, data=data, headers={'Accept': 'application/json'})
    try:
        with urlopen(request, timeout=3) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        try:
            payload = json.loads(error.read())
        except (OSError, ValueError):
            payload = None
        return error.code, payload
    except (OSError, HTTPException, ValueError) as error:
        raise StationReadError('无法访问展台申请接口') from error


def _error_message(payload, fallback):
    if isinstance(payload, dict) and isinstance(payload.get('error'), str):
        return payload['error']
    return fallback


def _checked_record(payload, station_id, request_id):
    if not isinstance(payload, dict):
        raise StationReadError('展台申请回应格式无效')
    try:
        record = {'station_id': payload['station_id'], 'request_id': payload['request_id'],
                  'receipt_id': payload['receipt_id'], 'caption_id': payload['caption_id'],
                  'state': payload['state'], 'sequence': payload['sequence']}
    except (KeyError, TypeError) as error:
        raise StationReadError('展台申请回应格式无效') from error
    valid = (record['station_id'] == station_id and record['request_id'] == request_id
             and type(record['receipt_id']) is int and record['receipt_id'] > 0
             and isinstance(record['caption_id'], str) and record['caption_id'].strip()
             and record['state'] in ('pending', 'not_displayed', 'displayed'))
    sequence = record['sequence']
    if record['state'] == 'displayed':
        valid = valid and type(sequence) is int and sequence > 0
    else:
        valid = valid and sequence is None
    if not valid:
        raise StationReadError('展台申请回应格式无效')
    return record


def post_display_request(station_url, station_id, request_id, receipt_id, caption_id):
    status, payload = _call_station(station_url, '/api/display-request',
                                    {'station_id': station_id, 'request_id': request_id,
                                     'receipt_id': receipt_id, 'caption_id': caption_id})
    if status == 404:
        raise StationRequestMissing(_error_message(payload, '展台未查到申请或字幕'))
    if status == 409:
        raise Problem(409, _error_message(payload, '展台已以其他参数登记该申请号'))
    if status not in (200, 202):
        raise StationReadError('展台申请接口暂不可用')
    return _checked_record(payload, station_id, request_id)


def get_display_request(station_url, station_id, request_id):
    status, payload = _call_station(
        station_url, '/api/display-request?' + urlencode({'station_id': station_id,
                                                          'request_id': request_id}))
    if status == 404:
        raise StationRequestMissing(_error_message(payload, '展台未查到该申请'))
    if status not in (200, 202):
        raise StationReadError('展台申请接口暂不可用')
    return _checked_record(payload, station_id, request_id)


def read_current_frame(station_url, station_id):
    """读取设备现画，暂不可取得时返回 None。"""
    try:
        status, payload = _call_station(
            station_url, '/api/current?' + urlencode({'station_id': station_id}))
    except StationReadError:
        return None
    if status != 200 or not isinstance(payload, dict):
        return None
    if (payload.get('station_id') != station_id or type(payload.get('sequence')) is not int
            or not isinstance(payload.get('lines'), list)
            or any(not isinstance(line, str) for line in payload['lines'])
            or not (payload.get('note') is None or isinstance(payload.get('note'), str))):
        return None
    return {'station_id': station_id, 'sequence': payload['sequence'],
            'lines': payload['lines'], 'note': payload['note']}
