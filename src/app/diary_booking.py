"""Resolve owner-confirmed diary requirements for an incoming booking enquiry."""
from copy import deepcopy

from app import onboarding_contract


def policies(state):
    diaries = onboarding_contract.active_diaries(state or {})
    if not any(d.get('takes_bookings') and d.get('requirements') for d in diaries):
        return []
    return [dict(id=d['id'], label=d['label'], takes_bookings=d['takes_bookings'],
                 services=d.get('services', []), requirements=d.get('requirements', []))
            for d in diaries if 'takes_bookings' in d]


def guidance(diaries):
    if not diaries:
        return ''
    rows = ['For a booking enquiry, identify the diary from the conversation or its linked service. '
            'Ask which diary only if unclear. Gather only its listed details. Ignore these rules for other enquiries.']
    for diary in diaries:
        if not diary['takes_bookings']:
            rows.append(diary['label'] + ': tracking only. Do not ask for booking details or place a booking here.')
            continue
        services = ', '.join(diary.get('services', []))
        rows.append(diary['label'] + (' (' + services + ')' if services else '') + ': '
                    + (', '.join(diary.get('requirements', [])) or 'no extra details'))
    return '\n'.join(rows)


def with_selector(tools, diaries):
    if not diaries:
        return tools
    tools = deepcopy(tools)
    for tool in tools:
        props = tool['input_schema']['properties']
        if tool['name'] == 'create_booking':
            props.setdefault('details', dict(type='object', description='Details supplied by the customer.'))
        if 'details' in props and tool['name'].startswith(('create_', 'hold_', 'offer_')):
            props['booking_diary'] = dict(type='string', enum=[d['label'] for d in diaries if d['takes_bookings']],
                description=guidance(diaries))
    return tools


def resolve(diaries, args):
    """An exact service link takes precedence. Unlinked requests need a diary identity."""
    service = ' '.join(str(args.get('service') or '').casefold().split())
    linked = next((d for d in diaries if service in [' '.join(s.casefold().split()) for s in d.get('services', [])]), None)
    selected = next((d for d in diaries if d['label'] == args.get('booking_diary')), None)
    if linked and args.get('booking_diary') and linked != selected:
        raise ValueError('The selected diary does not match this service.')
    diary = linked or selected
    if diary and not diary['takes_bookings']:
        raise ValueError('This diary tracks work without customer bookings.')
    if not diary:
        raise ValueError('Identify the booking diary before reserving a time.')
    return diary
