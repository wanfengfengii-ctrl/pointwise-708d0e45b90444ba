from dataclasses import asdict

from desk.collect import StationReadError, collect_session_displays, read_station_confirmations
from desk.handover import (EmptyHandoverError, read_handover, read_session_handover, sign_handover)
from desk.reconcile import ReconciliationError, reconcile_displays
from desk.sessions import get_session, list_sessions, open_session
from web import Page, caption_lines, field_input, hidden, link, one, positive_int, post_form, text


def render_desk(ctx, request):
    sessions = list_sessions(ctx.db)
    rows = ''.join(f'<li>{link("/desk/session", item.label, session_id=item.session_id)} · '
                   f'{text(item.station_id)} · {"已签" if item.state == "signed" else "待签"}</li>'
                   for item in sessions)
    fields = field_input('station_id', '展台号', 'screen-1') + field_input('label', '展次名称')
    lookup = ('<form method="get" action="/desk/handover">'
              + field_input('handover_id', '交班号', '', 'number') + '<button>查领交班</button></form>')
    return Page('馆务交班', post_form('/desk/open', '开场', fields) + lookup + f'<h2>展次</h2><ul>{rows}</ul>',
                {'sessions': [asdict(item) for item in sessions]})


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
