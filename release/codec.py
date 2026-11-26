from dataclasses import asdict
from hashlib import sha256
import json

from proof.screen import ScreenSpec
from release.package import Caption, CaptionPackage, validate_package


PACKAGE_FORMAT_VERSION = 1


class PackageFormatError(ValueError):
    pass


def _json_bytes(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def _payload(package):
    return {'version': PACKAGE_FORMAT_VERSION, 'package': asdict(package)}


def canonical_payload(package: CaptionPackage) -> bytes:
    return _json_bytes(_payload(validate_package(package)))


def encode_package(package: CaptionPackage) -> bytes:
    digest = sha256(canonical_payload(package)).hexdigest()
    return _json_bytes({**_payload(package), 'sha256': digest})


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'字段重复：{key}')
        result[key] = value
    return result


def _decode_caption(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get('lines'), list):
        raise ValueError('字幕的行文须为数组')
    return Caption(**{**raw, 'lines': tuple(raw['lines'])})


def decode_package(wire: bytes) -> CaptionPackage:
    try:
        envelope = json.loads(wire.decode('utf-8'), object_pairs_hook=_unique_object)
        if not isinstance(envelope, dict) or set(envelope) != {'version', 'package', 'sha256'}:
            raise ValueError('包外层格式无效')
        version = envelope['version']
        if type(version) is not int or version != PACKAGE_FORMAT_VERSION:
            raise ValueError('不支持的字幕包版本')
        raw = envelope['package']
        if not isinstance(raw, dict) or not isinstance(raw.get('captions'), list):
            raise ValueError('字幕包须包含字幕数组')
        package = CaptionPackage(**{**raw, 'screen': ScreenSpec(**raw['screen']),
                                    'captions': tuple(map(_decode_caption, raw['captions']))})
        if sha256(canonical_payload(package)).hexdigest() != envelope['sha256']:
            raise ValueError('字幕包内容摘要不匹配')
    except (ValueError, TypeError, KeyError, RecursionError) as error:
        raise PackageFormatError(f'字幕包无效：{error}') from error
    return package
