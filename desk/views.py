from dataclasses import asdict

from desk.collect import StationReadError, collect_session_displays, read_station_confirmations
from desk.forward import (StationRequestMissing, get_display_request, post_display_request,
                          read_current_frame)
from desk.handover import (EmptyHandoverError, read_handover, read_session_handover, sign_handover)
from desk.reconcile import ReconciliationError, reconcile_displays
from desk.requests import (delete_desk_request, find_desk_request, insert_desk_request,
                           update_desk_request)
from desk.sessions import get_session, list_sessions, open_session
from web import Page, Problem, caption_lines, field_input, hidden, link, one, positive_int, post_form, text


REQUEST_STATE_LABELS = {'pending': '待核', 'not_displayed': '确实未显示', 'displayed': '已显示'}


def render_desk(ctx, request):
    sessions = list_sessions(ctx.db)
    rows = ''.join(f'<li>{link("/desk/session", item.label, session_id=item.session_id)} · '
                   f'{text(item.station_id)} · {"已签" if item.state == "signed" else "待签"}</li>'
                   for item in sessions)
    fields = field_input('station_id', '展台号', 'screen-1') + field_input('label', '展次名称')
    lookup = ('<form method="get" action="/desk/handover">'
              + field_input('handover_id', '交班号', '', 'number') + '<button>查领交班</button></form>')
    apply_fields = (field_input('station_id', '展台号', 'screen-1') + field_input('request_id', '申请号')
                    + field_input('receipt_id', '实收号', '', 'number') + field_input('caption_id', '字幕号'))
    apply_form = post_form('/desk/display-request', '提交换句申请', apply_fields)
    request_lookup = ('<form method="get" action="/desk/display-request">'
                      + field_input('station_id', '展台号', 'screen-1') + field_input('request_id', '申请号')
                      + '<button>查单</button></form>')
    body = (post_form('/desk/open', '开场', fields) + lookup + '<h2>换句申请</h2>' + apply_form
            + request_lookup + f'<h2>展次</h2><ul>{rows}</ul>')
    return Page('馆务交班', body, {'sessions': [asdict(item) for item in sessions]})


def _entries_html(entries):
    return '<ol>' + ''.join(
        f'<li><p>实显 #{entry.sequence} · 字幕 {text(entry.caption_id)} · 修订 {entry.revision_id}</p>'
        f'<p>{text(entry.paragraph_id)} · {text(entry.source)}</p>{caption_lines(entry.lines)}</li>'
        for entry in entries) + '</ol>'


def _handover_page(record, status=200):
    body = (f'<p>展次 {record.session_id} · 展台 {text(record.station_id)}</p>'
            f'<p>确认范围 ({record.lower_bound}, {record.upper_bound}]</p>{_entries_html(record.entries)}')
    return Page(f'固定交班 {record.handover_id}', body, asdict(record), status)


def _session_page(session, *, entries=(), upper_bound=None, status=200, error=None):
    notice = f'<p role="alert">{text(error)}</p>' if error else ''
    review = _entries_html(entries) if entries else '<p>目前没有可核对的实显明细。</p>'
    body = (f'{notice}<p>待签 · 展台 {text(session.station_id)} · 开场确认上界 {session.lower_bound}</p>'
            f'<h2>实显核对</h2>{review}'
            + post_form('/desk/sign', '签存交班', hidden('session_id', session.session_id)))
    data = {**asdict(session), 'upper_bound': upper_bound, 'entries': [asdict(entry) for entry in entries]}
    if error:
        data['error'] = error
    return Page(session.label, body, data, status)


def submit_open_session(ctx, request):
    station_id = one(request.form, 'station_id')
    label = one(request.form, 'label')
    snapshot = read_station_confirmations(ctx.station_url, station_id)
    session = open_session(ctx.db, station_id, label, snapshot.upper_bound)
    return _session_page(session, upper_bound=session.lower_bound, status=201)


def render_session(ctx, request):
    session = get_session(ctx.db, positive_int(request.query, 'session_id'))
    if session.state == 'signed':
        return _handover_page(read_session_handover(ctx.db, session.session_id))
    try:
        snapshot = collect_session_displays(ctx.station_url, session)
        entries = reconcile_displays(ctx.archive_url, snapshot.displays)
    except (StationReadError, ReconciliationError) as error:
        return _session_page(session, error=str(error))
    return _session_page(session, entries=entries, upper_bound=snapshot.upper_bound)


def submit_handover(ctx, request):
    session_id = positive_int(request.form, 'session_id')
    try:
        record = sign_handover(ctx.db, ctx.station_url, ctx.archive_url, session_id)
    except EmptyHandoverError as error:
        return _session_page(get_session(ctx.db, session_id), status=409, error=str(error))
    except (StationReadError, ReconciliationError) as error:
        return _session_page(get_session(ctx.db, session_id), status=503, error=str(error))
    return _handover_page(record)


def render_handover(ctx, request):
    return _handover_page(read_handover(ctx.db, positive_int(request.query, 'handover_id')))


def _display_request_page(record, current, notice=None):
    alert = f'<p role="alert">{text(notice)}</p>' if notice else ''
    state = REQUEST_STATE_LABELS[record.state]
    outcome = state if record.sequence is None else f'{state} · 实显序号 #{record.sequence}'
    application = (f'<p>展台 {text(record.station_id)} · 实收 {record.receipt_id} · '
                   f'固定字幕 {text(record.caption_id)}</p><p>办理状态：{text(outcome)}</p>')
    if current is None:
        frame = '<p>设备现画暂不可用。</p>'
    else:
        frame = (f'<h2>设备现画 · #{current["sequence"]}</h2>'
                 + caption_lines(current['lines']) if current['lines']
                 else f'<h2>设备现画 · #{current["sequence"]}</h2><p>展屏尚未显示字幕。</p>')
    data = {'application': asdict(record), 'current': current}
    if notice:
        data['error'] = notice
    status = 202 if record.state == 'pending' else 200
    return Page(f'换句申请 {record.request_id}', alert + application + frame, data, status)


def _refresh_desk_request(ctx, record):
    """向展台核对待核申请，只凭展台经本机 HTTP 给出的结果结单。"""
    try:
        fresh = get_display_request(ctx.station_url, record.station_id, record.request_id)
    except StationRequestMissing:
        return record, '展台未查到该申请，继续留待核'
    except StationReadError:
        return record, '展台暂不可达，申请继续留待核'
    return update_desk_request(ctx.db, record.station_id, record.request_id,
                               fresh['state'], fresh['sequence']), None


def submit_display_request(ctx, request):
    station_id = one(request.form, 'station_id')
    request_id = one(request.form, 'request_id')
    receipt_id = positive_int(request.form, 'receipt_id')
    caption_id = one(request.form, 'caption_id')
    record = find_desk_request(ctx.db, station_id, request_id)
    notice = None
    if record is not None:
        if (record.receipt_id, record.caption_id) != (receipt_id, caption_id):
            raise Problem(409, f'申请 {request_id} 已登记，实收号或字幕号与原件不符')
        if record.state == 'pending':
            record, notice = _refresh_desk_request(ctx, record)
    else:
        record = insert_desk_request(ctx.db, station_id, request_id, receipt_id, caption_id)
        try:
            fresh = post_display_request(ctx.station_url, station_id, request_id,
                                         receipt_id, caption_id)
            record = update_desk_request(ctx.db, station_id, request_id,
                                         fresh['state'], fresh['sequence'])
        except StationRequestMissing as error:
            delete_desk_request(ctx.db, station_id, request_id)
            raise KeyError(error.args[0])
        except Problem:
            delete_desk_request(ctx.db, station_id, request_id)
            raise
        except StationReadError:
            notice = '展台暂不可达，申请留待核'
    current = read_current_frame(ctx.station_url, station_id)
    return _display_request_page(record, current, notice)


def render_display_request(ctx, request):
    station_id = one(request.query, 'station_id')
    request_id = one(request.query, 'request_id')
    record = find_desk_request(ctx.db, station_id, request_id)
    if record is None:
        raise KeyError(f'馆务台未查到申请 {request_id}')
    notice = None
    if record.state == 'pending':
        record, notice = _refresh_desk_request(ctx, record)
    current = read_current_frame(ctx.station_url, station_id)
    return _display_request_page(record, current, notice)
