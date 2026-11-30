"""Section two selects optional fields for saved record types and CRM entities."""
from hashlib import sha256
import json

from fastapi import HTTPException
from app import crm_fields, requirement_groups, setup_forms

STOP = 'relevance.records.information'
SECTION = 'records.information'
ENTITIES = ('contact', 'company', 'deal')


def related_groups(context):
    if context['state']['capabilities'].get('related_records') != 'needed':
        return []
    return sorted(context['groups'], key=lambda row: (row.get('display_order') or 0, str(row['id'])))


def group_version(group):
    fields = group.get('fields') or []
    return sha256(json.dumps(fields, sort_keys=True, default=str).encode()).hexdigest()


def view(context):
    state = context['state']
    progress = state.get('guide') or {}
    if (progress.get('current') != STOP or progress.get('status') not in ('active', 'paused')
            or 'crm' not in context['modules']):
        return None
    groups = related_groups(context)
    done = progress.get('field_picker_round', {})
    for index, group in enumerate(groups, start=1):
        identity = str(group['id'])
        if identity not in done:
            current = dict(group=identity, label=group['label'], number=index, total=len(groups),
                           version=group_version(group), saved=[f['label'] for f in group.get('fields') or []])
            review = scoped_review(context, group)
            if review:
                current['review'] = review
            return current
    return dict(group='', label='', number=0, total=0, version='', saved=[])


def scoped_review(context, group):
    """Project existing linked lines onto their verified saved record, without writing."""
    state = context['state']
    link = state['guide']['pending'].get('dependants/field')
    card = (context['config'].get('setup_cards') or {}).get('dependants') or {}
    if not link or link['card_id'] != card.get('id'):
        return None
    proposal = state['proposals'].get(link['proposal']) or {}
    if proposal.get('status') != 'proposed':
        return None
    ids = [line['id'] for line in card.get('lines', [])
           if line['id'] in link['ids'] and line['name'] == 'field'
           and line['status'] in ('held', 'proposed')
           and requirement_groups._norm(line['fields'].get('kind', '')) == requirement_groups._norm(group['label'])]
    if ids:
        return dict(card_id=card['id'], ids=ids, decision='dependants/field')


def plan(snapshot, current, choices):
    """Append to the original fields and validate every selection before the single settings write."""
    operations = []
    for scope, names in choices.items():
        if scope not in ENTITIES and not (scope == 'related' and current['group']):
            raise ValueError('Choose fields on the current record.')
        names = [' '.join(name.split()) for name in names]
        if any(not name or len(name) > 60 for name in names):
            raise ValueError('Give each selected field a name of up to 60 characters.')
        if scope == 'related':
            group = next((row for row in snapshot['groups'] if str(row['id']) == current['group']), None)
            if not group or group_version(group) != current['version']:
                raise HTTPException(409, 'This record changed. Reload to review its fields.')
            fields = list(group.get('fields') or [])
            keys = {f.get('key') or requirement_groups.key_for(f['label']) for f in fields}
            for name in names:
                field = requirement_groups.clean_field(dict(label=name, required=False))
                if field['key'] in keys or len(fields) >= requirement_groups.MAX_FIELDS:
                    raise ValueError('Choose distinct fields within the limit for this record type.')
                keys.add(field['key'])
                fields.append(field)
            if names:
                operations.append(setup_forms.operation('requirement_groups', dict(fields=fields), group['id']))
        else:
            saved = [f for f in snapshot['definitions'] if f['entity'] == scope]
            for name in names:
                definition = crm_fields.validate_definition(scope, name, 'text', [], '', probe_behaviour='passive')
                field = crm_fields.prepare_field(definition, saved)
                saved.append(field)
                operations.append(setup_forms.operation('crm_field_definitions', field))
    return operations
