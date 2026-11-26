from dataclasses import asdict
import json

from release.codec import PackageFormatError
from station.device import DeviceNoReply, DeviceRefused
from station.display import display_caption, read_current_frame
from station.history import read_confirmed_snapshot
from station.intake import ReceiptConflictError, list_receipts, receive_package
from station.requests import place_display_request, read_display_request
from web import Page, RawResponse, caption_lines, hidden, one, positive_int, post_form, text


def _station_id(ctx, request):
    station_id = one(request.query, 'station_id', ctx.station_id)
    if station_id != ctx.station_id:
        raise KeyError(f'未知展台 {station_id}')
    return station_id


def _selection_form(receipt):
    options = []
    for caption in receipt.package.captions:
        preview = ' '.join(caption.lines)[:32]
        options.append(f'<option value="{text(caption.caption_id)}">'
                       f'{text(caption.caption_id)} · {text(preview)}</option>')
    fields = (hidden('receipt_id', receipt.receipt_id) + '<label>固定字幕<select name="caption_id">'
              + ''.join(options) + '</select></label>')
    return (f'<section><h3>实收 {receipt.receipt_id} · {text(receipt.package.release_id)}</h3>'
            + post_form('/station/display', '显示字幕', fields) + '</section>')


def _station_page(ctx, *, status=200, error=None, shown=None, received=None):
    frame = read_current_frame(ctx.device)
    confirmed = read_confirmed_snapshot(ctx.db, ctx.station_id)
    receipts = list_receipts(ctx.db)
    feedback = ''
    if error:
        feedback = f'<p role="alert">{text(error)}</p>'
    elif shown:
        feedback = f'<p role="status">已确认实显 {shown.sequence} · {text(shown.caption_id)}</p>'
    elif received:
        feedback = f'<p role="status">实收 {received.receipt_id} 可用</p>'
    current = caption_lines(frame.lines) if frame.lines else '<p>展屏尚未显示字幕。</p>'
    recent = ''.join(f'<li>#{item.sequence} · {text(item.caption_id)} · {text(item.source)}'
                     f'{caption_lines(item.lines)}</li>' for item in confirmed.displays)
    upload = ('<form method="post" action="/station/upload" enctype="multipart/form-data">'
              '<label>字幕包文件<input name="package" type="file" accept=".json,application/json" required></label>'
              '<button>上传字幕包</button></form>')
    body = (f'{feedback}<p>展台 {text(ctx.station_id)}</p><h2>设备现画 · #{frame.sequence}</h2>{current}'
            f'<h2>字幕包</h2>{upload}' + ''.join(map(_selection_form, receipts))
            + f'<h2>已确认实显</h2><ol>{recent}</ol>')
    data = {'station_id': ctx.station_id, 'current': asdict(frame), 'confirmed': asdict(confirmed),
            'receipts': [asdict(receipt) for receipt in receipts]}
    if error:
        data['error'] = error
    if shown:
        data['display'] = asdict(shown)
    if received:
        data['receipt'] = asdict(received)
    return Page('现场字幕展台', body, data, status)


def submit_upload(ctx, request):
    if request.upload is None:
        raise ValueError('请选择字幕包文件')
    try:
        receipt = receive_package(ctx.db, request.upload)
    except PackageFormatError as error:
        return _station_page(ctx, status=400, error=str(error))
    except ReceiptConflictError as error:
        return _station_page(ctx, status=409, error=str(error))
    return _station_page(ctx, received=receipt)


def render_station(ctx, request):
    _station_id(ctx, request)
    return _station_page(ctx)


def submit_display(ctx, request):
    receipt_id = positive_int(request.form, 'receipt_id')
    caption_id = one(request.form, 'caption_id')
    try:
        shown = display_caption(ctx.db, ctx.device, ctx.station_id, receipt_id, caption_id)
    except KeyError as error:
        return _station_page(ctx, status=404, error=error.args[0])
    except DeviceRefused as error:
        return _station_page(ctx, status=409, error=str(error))
    except DeviceNoReply as error:
        return _station_page(ctx, status=504, error=str(error))
    return _station_page(ctx, shown=shown)


def current_frame_response(ctx, request):
    station_id = _station_id(ctx, request)
    data = {'station_id': station_id, **asdict(read_current_frame(ctx.device))}
    return RawResponse(json.dumps(data, ensure_ascii=False).encode('utf-8'), 'application/json')


def _display_request_response(record):
    status = 202 if record.state == 'pending' else 200
    payload = json.dumps(asdict(record), ensure_ascii=False).encode('utf-8')
    return RawResponse(payload, 'application/json', status=status)


def submit_display_request(ctx, request):
    station_id = one(request.form, 'station_id')
    if station_id != ctx.station_id:
        raise KeyError(f'未知展台 {station_id}')
    record = place_display_request(ctx.db, ctx.device, station_id, one(request.form, 'request_id'),
                                   positive_int(request.form, 'receipt_id'), one(request.form, 'caption_id'))
    return _display_request_response(record)


def render_display_request(ctx, request):
    station_id = _station_id(ctx, request)
    record = read_display_request(ctx.db, ctx.device, station_id, one(request.query, 'request_id'))
    return _display_request_response(record)


def confirmed_displays_response(ctx, request):
    snapshot = read_confirmed_snapshot(ctx.db, _station_id(ctx, request))
    return RawResponse(json.dumps(asdict(snapshot), ensure_ascii=False).encode('utf-8'), 'application/json')
