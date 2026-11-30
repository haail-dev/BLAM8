"""Diary discovery through HTTP and disposable SQL: answers first, settings after."""
import json
from types import SimpleNamespace

import pytest

from app import concierge, guided_setup, llm, onboarding_state
from tests.test_guided_setup import guide_journey  # noqa: F401  (fixture)
from tests.test_agnostic_onboarding import cluster, database, journey  # noqa: F401  (fixtures)

WEEK = {d: ['09:00', '16:00'] for d in ('mon', 'tue', 'wed', 'thu', 'fri')}


def test_new_guide_scoped_diaries_finish_at_knowledge(guide_journey):
    from copy import deepcopy
    j = guide_journey
    context = onboarding_state.load(j.ctx)
    state = deepcopy(context['state'])
    state['guide'] = {**guided_setup.neutral(), 'charges_before_diary': True, 'final_knowledge': True,
                      'intro_ack': True, 'current': guided_setup.CRM_CHOICE}
    onboarding_state.save(j.ctx, context['state'], state)
    assert j.guide_action('relevance', 'off').json()['stop']['id'] == guided_setup.MONEY_CHOICE
    assert j.guide_action('relevance', 'off').json()['stop']['id'] == guided_setup.DIARY_CHOICE
    j.guide_action('relevance', 'needed')
    j.diary('choose', labels=['Site visits', 'Editing'], cards=True)
    j.diary('save_card', value=dict(takes_bookings=True, fields={}, services=[]))
    last = j.diary('save_card', value=dict(takes_bookings=False, fields={}, services=[])).json()
    assert last['discovery']['card']['continues_to_knowledge']
    final = j.diary('save_requirements', labels=['Site address']).json()
    assert final['guide']['status'] == 'finished'
    assert final['stop']['href'] == '/onboarding/knowledge'


@pytest.fixture
def at_discovery(guide_journey):
    """Records comes first; an owner not ready for it leaves each section for later."""
    j = guide_journey
    for _ in range(3):
        j.guide_action('relevance', 'deferred')
    assert j.state()['guide']['current'] == guided_setup.DIARY_CHOICE
    j.guide_action('relevance', 'needed')
    assert j.state()['guide']['current'] == guided_setup.DIARIES_STOP
    return j


@pytest.mark.parametrize('choice', ['off', 'deferred'])
def test_skip_whole_diary_then_revisit(guide_journey, choice):
    j = guide_journey
    j.guide_action('back')
    j.guide_action('relevance', 'deferred')
    before = j.state()
    assert before['guide']['current'] == guided_setup.DIARY_CHOICE
    j.guide_action('next', expected=400)
    if choice == 'off':
        assert say(j, 'No')['stop']['href'] == '/app/setup/charges'
    else:
        response = j.http.post('/app/setup/guide/diary-choice',
            data=dict(revision=before['revision'], choice=choice), follow_redirects=False)
        assert (response.status_code, response.headers['location']) == (303, '/app/setup/charges')
    saved = j.state()
    assert saved['diaries'] == before['diaries'] and saved['answers'] == before['answers']
    assert saved['guide'].get('diary') == before['guide'].get('diary')
    for sub in ('diary.activities','diary.time','diary.conditions'):
        assert saved['reviews'][sub]['state'] == choice
    assert saved['reviews']['records.progress'] == before['reviews']['records.progress']
    j.guide_action('back')
    assert j.state()['guide']['current'] == guided_setup.DIARY_CHOICE
    j.guide_action('relevance', 'needed')
    assert stop(j)['stop']['id'] == guided_setup.DIARIES_STOP
    assert 'diary.activities' not in j.state()['reviews']


def test_existing_diary_session_resumes_its_saved_question(at_discovery):
    j = at_discovery
    j.diary('choose', labels=['Visits', 'Renewals'])
    j.diary('answer', state='answered', value='Service visit')
    state = j.state()
    state['guide']['decisions'].pop(guided_setup.DIARY_CHOICE)
    onboarding_state.save(j.ctx, j.state(), state)
    before = j.state()
    assert stop(j)['stop']['id'] == before['guide']['current']
    assert stop(j)['stop']['question_id'] == 'diary.starter'
    assert j.state() == before


def test_booking_goal_offers_a_diary_before_settings(at_discovery):
    from app import diary_discovery
    j = at_discovery
    context = onboarding_state.load(j.ctx)
    context['config']['goals'] = 'Answer enquiries, Manage bookings'
    state = context['state']
    diary_discovery.refresh(context, state)
    offers = state['guide']['diary']['suggestions']
    assert any(s['label'] == 'Customer bookings' and s['signal_ids'] == ['business:goals'] for s in offers)
    assert not state['diaries']


def test_saved_services_can_share_one_suggested_calendar():
    from app import diary_discovery
    pack = dict(date_sources=[], signals=[
        dict(kind='goal', id='business:goals', text='Manage bookings'),
        dict(kind='service', id='s1', value=dict(name='Full day')),
        dict(kind='service', id='s2', value=dict(name='Half day'))])
    options = diary_discovery.fallback_suggestions(pack, {'diaries': {}})
    assert [s['label'] for s in options] == ['Customer bookings']
    assert 'Full day, Half day' in options[0]['reason']


def test_mixed_diaries_keep_hours_for_the_booking_calendar(at_discovery):
    j = at_discovery
    j.diary('choose', labels=['Renewals', 'Appointments'])
    for value in ('A renewal date', 'from_records', 'not_recorded', 'A consultation', 'customers',
                  ['people'], 1, 'set_time', {'amount': 1, 'unit': 'hours'}, 'no', 'no'):
        j.diary('answer', state='answered', value=value)
    assert stop(j)['stop']['id'] == guided_setup.HOURS_STOP


def test_names_stay_on_picker_until_next(at_discovery):
    j = at_discovery
    added = j.diary('add_names', labels=['Visits', 'Renewals']).json()
    assert added['stop']['id'] == guided_setup.DIARIES_STOP
    assert [d['label'] for d in stop(j)['discovery']['diaries']] == ['Visits', 'Renewals']
    assert not added['discovery']['answer']
    j.diary('remove', diary=added['discovery']['diaries'][1]['id'])
    assert stop(j)['stop']['id'] == guided_setup.DIARIES_STOP
    assert j.diary('choose').json()['stop']['question_id'] == 'diary.example'


def test_requested_settings_offer_only_rendered_editors(at_discovery, monkeypatch):
    j = at_discovery
    before = j.state()
    calls = scripted(monkeypatch, dict(reply='Is that limit shared across both rooms?', answers=[],
        new_diaries=[], diary_sections=['Resource types', 'Party size', 'Unknown section']))
    r = j.http.post('/app/setup/guide/turn', json=dict(revision=before['revision'],
        stop=guided_setup.DIARIES_STOP, path='/app/diary/settings', history=[],
        question='Two rooms with twelve guests. How do I set the limit?',
        diary_sections=['Resource types', 'Party size']))
    assert r.status_code == 200, r.text
    assert r.json()['diary_sections'] == ['Resource types', 'Party size']
    assert j.state() == before
    assert calls[0]['output_config']['format']['schema']['properties']['diary_sections']['items']['enum'] == ['Resource types', 'Party size']


def scripted(monkeypatch, *replies):
    """Synthetic structured model replies, in order; an Exception entry raises."""
    calls, queue = [], list(replies)

    async def create(**kwargs):
        calls.append(kwargs)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(content=[SimpleNamespace(type='text', text=json.dumps(item))],
                               usage=SimpleNamespace(input_tokens=5, output_tokens=5), model='synthetic')
    monkeypatch.setattr(llm, 'create', create)
    monkeypatch.setattr(concierge, 'client', lambda: None)
    return calls


def say(j, text, expected=200):
    d = j.http.get('/app/setup/guide/state').json()
    r = j.http.post('/app/setup/guide/turn', json=dict(revision=j.state()['revision'], stop=d['stop']['id'],
                    question=text, path=d['stop']['href'].split('#')[0], history=[]))
    assert r.status_code == expected, r.text
    return r.json()


def stop(j):
    return j.http.get('/app/setup/guide/state').json()


def answer(model_question, diary, value, state='answered'):
    return dict(question=model_question, diary=diary, state=state, value_json=json.dumps(value))


def key(question, scope_type, scope_id):
    return onboarding_state.key_for(question, scope_type, scope_id)


def diary_id(j, label):
    return next(d['id'] for d in j.state()['diaries'].values() if d['label'] == label)


def test_the_24_october_sentence_is_understood_and_saved(at_discovery, monkeypatch):
    j = at_discovery
    j.diary('choose', labels=['Repair visits'])
    repairs = diary_id(j, 'Repair visits')
    assert stop(j)['stop']['id'] == f'diary.ask.{repairs}.example'
    sentence = ("We arrange contractor visits ourselves, so we don't want appointments booked or confirmed for us. "
                "Our office hours are Monday to Friday, 9 to 4.")
    calls = scripted(monkeypatch, dict(reply='What kind of repair is typical?', new_diaries=[], answers=[
        answer('diary.starter', 'Repair visits', 'we_arrange'),
        answer('diary.hours', None, {'working': WEEK, 'contact_same': True})]))
    before = j.state()['revision']
    out = say(j, sentence)
    state = j.state()
    assert state['revision'] == before + 1
    assert state['answers'][key('diary.starter', 'diary', repairs)]['value'] == 'we_arrange'
    assert key('diary.hours', 'organisation', 'organisation') not in state['answers']  # hours stay a proposal
    assert state['guide']['diary']['prefills']['organisation']['diary.hours']['value']['working'] == WEEK
    assert out['reply'].startswith('Noted for Repair visits: you arrange these.')
    assert 'Monday to Friday, 09:00 to 16:00' in out['reply'] and 'What kind of repair' in out['reply']
    assert out['fallback'] is False and 'detail' not in out
    assert not (j.row('tenant_config', j.tenant) or {}).get('setup_cards') and j.row('scheduling_config', j.tenant) is None
    system = calls[0]['system'][0]['text']
    assert 'Do not propose settings' in system and 'DIARY CONTEXT' in system
    assert 'setup_changes' not in json.dumps(calls[0]['output_config'])


def test_several_answers_for_two_diaries_save_in_one_revision(at_discovery, monkeypatch):
    j = at_discovery
    j.diary('choose', labels=['Repair visits', 'Follow-ups'])
    repairs, follow = diary_id(j, 'Repair visits'), diary_id(j, 'Follow-ups')
    scripted(monkeypatch, dict(reply='', new_diaries=[], answers=[
        answer('diary.starter', repairs, 'we_arrange'), answer('diary.occupies', repairs, ['people']),
        answer('diary.starter', 'follow-ups', 'internal'), answer('diary.occupies', follow, ['nothing']),
        answer('diary.starter', 'Keys', 'internal'), answer('diary.capacity', repairs, 0)]))
    before = j.state()['revision']
    out = say(j, 'We arrange repairs with a contractor; follow-ups are just us and take no time.')
    state = j.state()
    assert state['revision'] == before + 1
    assert state['answers'][key('diary.occupies', 'diary', follow)]['value'] == ['nothing']
    assert state['answers'][key('diary.starter', 'diary', follow)]['value'] == 'internal'
    assert 'I wasn’t sure which diary “Keys” meant.' in out['reply']
    assert 'I couldn’t use your answer to' in out['reply']
    assert key('diary.capacity', 'diary', repairs) not in state['answers']


def test_free_text_on_the_diaries_question_names_diaries_only_from_owner_words(at_discovery, monkeypatch):
    j = at_discovery
    scripted(monkeypatch, dict(reply='Anything else?', new_diaries=[
        dict(label='Repair visits', example='Leaking tap'), dict(label='Compliance calendar', example=None)],
        answers=[answer('diary.starter', 'Repair visits', 'we_arrange')]))
    out = say(j, 'We keep a diary for repair visits.')
    state = j.state()
    labels = [d['label'] for d in state['diaries'].values()]
    assert labels == ['Repair visits'] and state['diaries'][diary_id(j, 'Repair visits')]['example'] == 'Leaking tap'
    assert [p['label'] for p in state['guide']['diary']['proposed_labels']] == ['Compliance calendar']
    # On the diaries question an answer is a hint for later, never saved.
    repairs = diary_id(j, 'Repair visits')
    assert key('diary.starter', 'diary', repairs) not in state['answers']
    assert state['guide']['diary']['prefills'][repairs]['diary.starter']['value'] == 'we_arrange'
    assert 'Noted a new diary: Repair visits.' in out['reply'] and 'Add it if that’s right' in out['reply']
    assert state['guide']['current'] == 'diary.discover.diaries'  # the list is not chosen yet
    j.diary('accept_label', label='Compliance calendar')
    assert len(j.state()['diaries']) == 2 and j.state()['guide']['current'] == guided_setup.DIARIES_STOP
    assert j.diary('choose').json()['stop']['id'].startswith('diary.ask.')


def test_controls_follow_the_skip_rules_and_reach_the_profile(at_discovery):
    j = at_discovery
    j.diary('choose', labels=['Renewals'])
    renewals = diary_id(j, 'Renewals')
    j.diary('answer', state='answered', value='Gas safety, 4 Elm Road')
    j.diary('answer', state='answered', value='from_records')
    assert stop(j)['stop']['id'] == f'diary.ask.{renewals}.date_source'
    assert stop(j)['discovery']['date_sources'][-1] == dict(id='not_recorded', label='A date we don’t record yet')
    j.diary('answer', state='answered', value='requirement_group:nope:x', expected=400)
    j.diary('answer', state='answered', value='not_recorded')
    d = stop(j)
    assert d['stop']['id'] == 'diary.profile'
    line = d['discovery']['profile']['diaries'][0]
    assert line['line'] == 'follows a date you don’t record yet' and line['support'] == 'from_records'
    assert 'follow dates' in d['discovery']['profile']['hours']
    j.diary('confirm')
    assert key('diary.hours', 'organisation', 'organisation') not in j.state()['answers']


def test_confirming_an_unbookable_profile_skips_booking_settings(at_discovery):
    j = at_discovery
    j.diary('choose', labels=['Repair visits'])
    for value in ('Leaking tap', 'we_arrange', ['people'], 1, 'window', {'amount': 2, 'unit': 'hours'}, 'no', 'someone_else', 'The resident'):
        j.diary('answer', state='answered', value=value)
    j.diary('answer', state='answered', value={'working': WEEK, 'contact_same': True})
    assert stop(j)['stop']['id'] == 'diary.profile'
    j.diary('confirm')
    state = j.state()
    assert state['capabilities']['time_occupancy'] == 'deferred'
    assert state['reviews']['diary.activities']['state'] == 'deferred'
    repairs = diary_id(j, 'Repair visits')
    assert state['diaries'][repairs]['status'] == 'confirmed'
    assert state['diaries'][repairs]['support']['reasons'] == ['third_party_agreement']
    ids = [s['id'] for s in guided_setup.steps({**onboarding_state.load(j.ctx), 'state': state})]
    assert not [i for i in ids if i.startswith('diary_settings/')]
    assert not (j.row('tenant_config', j.tenant) or {}).get('setup_cards') and j.row('scheduling_config', j.tenant) is None


@pytest.mark.parametrize('starter,occupies,shape,expect_notice,expect_hours,expect_mode', [
    ('customers', ['places'], 'days', True, True, True),
    ('we_arrange', ['people'], 'window', False, True, False)])
def test_a_ready_profile_opens_only_the_settings_it_needs(at_discovery, starter, occupies, shape, expect_notice,
                                                          expect_hours, expect_mode):
    j = at_discovery
    j.diary('choose', labels=['Work'])
    for value in ('One job', starter, occupies, 2, shape, {'amount': 1, 'unit': 'days'}, 'no', 'no'):
        j.diary('answer', state='answered', value=value)
    j.diary('answer', state='answered', value={'working': {'fri': ['22:00', '02:00']}}, expected=400)
    j.diary('answer', state='answered', value={'working': WEEK, 'contact_same': True})
    j.diary('confirm')
    state = j.state()
    assert state['capabilities']['time_occupancy'] == 'needed'
    ids = [s['id'] for s in guided_setup.steps({**onboarding_state.load(j.ctx), 'state': state})]
    assert ('diary_settings/min_notice_hours' in ids) is expect_notice
    assert ('diary_settings/working_days' in ids) is expect_hours
    # Booking layout matters for customer booking or work over several days, not an arranged window.
    assert ('diary_settings/stay_mode' in ids) is expect_mode
    assert state['guide']['current'] != 'diary.profile'


def test_adding_more_returns_to_the_list_and_confirm_belongs_to_the_summary(at_discovery):
    j = at_discovery
    j.guide_action('next', expected=400)  # the list must be chosen first
    j.diary('choose', labels=['Visits'])
    visits = diary_id(j, 'Visits')
    j.diary('confirm', expected=400)
    j.diary('add_more')
    assert j.state()['guide']['current'] == 'diary.discover.diaries'
    j.diary('choose', labels=['Stock takes'])
    assert len(j.state()['diaries']) == 2
    assert j.state()['guide']['current'] == f'diary.ask.{visits}.example'
    j.diary('choose', state='not_applicable', expected=400)


def test_model_failure_keeps_state_and_offers_the_controls(at_discovery, monkeypatch):
    j = at_discovery
    j.diary('choose', labels=['Visits'])
    scripted(monkeypatch, RuntimeError('offline'))
    before = j.state()
    out = say(j, 'They take an hour.')
    assert out['fallback'] is True and 'options shown' in out['reply']
    assert j.state() == before


def test_a_stale_revision_is_refused(at_discovery):
    j = at_discovery
    current = j.state()
    r = j.http.post('/app/setup/guide/diary', json=dict(revision=current['revision'] + 5, stop='diary.discover.diaries',
                                                        operation='choose', labels=['Visits']))
    assert r.status_code == 409 and j.state() == current


def test_removing_a_diary_updates_the_list_and_stops_its_answers_blocking(at_discovery):
    j = at_discovery
    j.diary('choose', labels=['Visits', 'Stock takes'])
    stock = diary_id(j, 'Stock takes')
    visits = diary_id(j, 'Visits')
    j.diary('answer', state='unknown')
    j.diary('remove', diary=visits)
    state = j.state()
    assert state['answers'][key('diary.list', 'organisation', 'organisation')]['value'] == [stock]
    unknown = state['answers'][key('diary.example', 'diary', visits)]
    assert unknown['state'] == 'unknown' and not guided_setup.discovery_counts(state, unknown)
    assert state['guide']['current'] == f'diary.ask.{stock}.example'


def test_suggestions_keep_only_cited_trusted_facts(at_discovery, monkeypatch):
    j = at_discovery
    assert stop(j)['discovery']['suggestions'] == []  # nothing saved yet, so no fallback suggestion
    scripted(monkeypatch, dict(suggestions=[
        dict(label='Bookings', reason='You have diary booking.', signal_ids=['module:scheduling'], date_source=None, service=None),
        dict(label='Kennel stays', reason='Kennels usually do.', signal_ids=['industry:kennels'], date_source=None, service=None),
        dict(label='Repairs', reason='Mentioned once.', signal_ids=[], date_source=None, service=None),
        dict(label='Renewals', reason='Records.', signal_ids=['module:crm'], date_source='made_up', service=None)]))
    r = j.http.post('/app/setup/guide/diary/suggest', json=dict(revision=j.state()['revision'], stop='diary.discover.diaries',
                                                               operation='suggest'))
    assert r.status_code == 200, r.text
    suggestions = stop(j)['discovery']['suggestions']
    assert [(s['id'], s['label']) for s in suggestions] == [('s1', 'Bookings')]
    j.diary('choose', suggestions=['s1'])
    created = next(iter(j.state()['diaries'].values()))
    assert created['label_provenance'] == 'owner_selected_suggestion' and created['suggestion']['signal_ids'] == ['module:scheduling']


def test_suggested_service_offers_an_example_for_confirmation(at_discovery):
    j = at_discovery
    state = j.state()
    state['guide']['diary']['suggestions'] = [dict(id='s1', label='Visits', reason='A saved activity',
        signal_ids=['service:visits'], seed=dict(service='Site inspection'))]
    onboarding_state.save(j.ctx, j.state(), state)
    result = j.diary('choose', suggestions=['s1'], labels=['Internal dates']).json()
    assert len(result['discovery']['diaries']) == 2
    assert result['discovery']['prefill']['value'] == 'Site inspection'
    assert result['discovery']['answer'] is None
    j.diary('accept_prefill')
    identity = diary_id(j, 'Visits')
    assert j.state()['answers'][key('diary.example', 'diary', identity)]['value'] == 'Site inspection'


def test_unreadable_hours_keep_the_owners_words_as_a_proposal(at_discovery, monkeypatch):
    j = at_discovery
    j.diary('choose', labels=['Visits'])
    scripted(monkeypatch, dict(reply='', new_diaries=[], answers=[
        answer('diary.hours', None, {'working': {'fri': ['22:00', '02:00']}})]))
    out = say(j, 'Usually\x0bevenings, Friday 10pm till 2am')
    prefill = j.state()['guide']['diary']['prefills']['organisation']['diary.hours']
    assert prefill['value'] is None and prefill['words'] == 'Usually evenings, Friday 10pm till 2am'
    assert 'check them with you on the hours question' in out['reply']


def test_requirements_continue_to_next_booking_diary_before_charges(at_discovery):
    j = at_discovery
    j.diary('choose', labels=['Consultations', 'Delivery', 'Sessions'], cards=True)
    for booking in (True, False, True):
        view = j.diary('save_card', value=dict(takes_bookings=booking, fields={}, services=[])).json()
    assert view['stop']['title'] == 'Consultations'
    assert view['discovery']['card']['continues_to_charges'] is False
    view = j.diary('save_requirements', labels=[]).json()
    assert view['stop']['title'] == 'Sessions'
    assert view['discovery']['card']['continues_to_charges'] is True
    assert guided_setup.unresolved_required(onboarding_state.load(j.ctx), 'diary.conditions') == [view['stop']['id']]
    assert j.diary('save_requirements', labels=[]).json()['stop']['id'] == 'orientation.money'
    assert guided_setup.unresolved_required(onboarding_state.load(j.ctx), 'diary.conditions') == []


def test_three_diaries_review_settings_then_only_applicable_requirements(at_discovery):
    from app import diary_booking
    j = at_discovery
    labels = ['Client consultations', 'Weddings', 'Editing and delivery']
    view = j.diary('choose', labels=labels, cards=True).json()
    for name, starter, booking in zip(labels, ['internal', 'we_arrange', 'from_records'], [False, True, False]):
        current = view['stop']
        assert (current['kind'], current['title'], current['href']) == ('diary_card', name, '/app/diary/settings')
        assert stop(j)['stop'] == current
        view = j.diary('save_card', value=dict(takes_bookings=booking, services=[],
            fields={'diary.starter': starter, 'diary.capacity': 1, 'diary.time_shape': 'days'})).json()
    assert (view['stop']['kind'], view['stop']['title']) == ('diary_requirements', 'Weddings')
    assert view['discovery']['card']['continues_to_charges'] is True
    assert [d['takes_bookings'] for d in view['discovery']['diaries']] == [False, True, False]
    j.diary('save_requirements', labels=['Venue', 'venue'], expected=400)
    assert stop(j)['stop'] == view['stop']
    assert j.diary('save_requirements', labels=['Venue']).json()['stop']['id'] == 'orientation.money'
    rules = diary_booking.policies(j.state())
    assert [(d['label'], d['requirements']) for d in rules if d['takes_bookings']] == [('Weddings', ['Venue'])]
    assert 'Editing and delivery: tracking only' in diary_booking.guidance(rules)
    with pytest.raises(ValueError, match='without customer bookings'):
        diary_booking.resolve(rules, {'booking_diary':'Client consultations'})


@pytest.mark.parametrize('names,focus', [(['Visits'],'Visits'), (['Reminders','Visits'],'Visits')])
def test_named_review_opens_selected_diary_with_volunteered_detail(at_discovery, monkeypatch, names, focus):
    j = at_discovery
    j.diary('add_names', labels=names)
    scripted(monkeypatch, dict(reply='How long is a visit?', new_diaries=[], answers=[
        dict(diary=focus, question='diary.capacity', state='answered', value_json='1')]))
    result = say(j, 'I only take one visit at a time.')
    assert result['stop']['kind'] == 'diaries' and 'How long' not in result['reply']
    j.diary('choose', cards=True, label='Not selected', expected=400)
    opened = j.diary('choose', cards=True, label=focus).json()
    assert (opened['stop']['kind'], opened['stop']['title']) == ('diary_card',focus)
    assert [d['label'] for d in opened['discovery']['diaries']] == names
    capacity = next(f for f in opened['discovery']['card']['fields'] if f['key']=='diary.capacity')
    assert capacity['suggestion'] == 1 and capacity['value'] is None


def test_checked_offer_receives_details_before_next(at_discovery, monkeypatch):
    j = at_discovery
    offer = dict(id='s1', label='Visits', reason='A saved activity',
                 signal_ids=['service:visits'], seed=dict(service='Site inspection'))
    state = j.state()
    state['guide']['diary']['suggestions'] = [offer]
    onboarding_state.save(j.ctx,j.state(),state)
    shown = stop(j)
    scripted(monkeypatch, dict(reply='How long?',new_diaries=[],
        answers=[answer('diary.capacity',offer['label'],2)]))
    result = j.http.post('/app/setup/guide/turn',json=dict(revision=shown['revision'],stop=shown['stop']['id'],
        path='/app/diary/settings',question='Two at once.',diary_suggestions=[offer['id']]))
    assert result.status_code == 200
    assert result.json()['stop']['kind'] == 'diaries' and 'How long?' not in result.json()['reply']
    opened = j.diary('choose',cards=True).json()
    assert opened['stop']['title'] == offer['label']
    assert next(f for f in opened['discovery']['card']['fields'] if f['key']=='diary.capacity')['suggestion'] == 2


def test_legacy_answers_and_suggested_card_values_survive_review(at_discovery, monkeypatch):
    j = at_discovery
    j.diary('choose', labels=['Sessions'])
    j.diary('answer', state='answered', value='An appointment')
    view = j.diary('review_cards').json()
    ident = view['stop']['diary']
    known = {f['key']: f for f in view['discovery']['card']['fields']}
    assert known['diary.example']['value'] == 'An appointment'
    j.execute('alter table tenant_config add column if not exists business_brief text')
    j.execute('update tenant_config set business_brief=%s where tenant_id=%s','We hold two sessions at a time.',j.tenant)
    scripted(monkeypatch, dict(reply='', new_diaries=[], answers=[
        answer('diary.capacity',ident,2),answer('diary.time_shape',ident,'days'),answer('diary.repeats',ident,'monthly')],
        evidence=[dict(key='diary.capacity',signal_id='business:business_brief',excerpt='two sessions at a time',relation='recall'),
                  dict(key='diary.time_shape',signal_id='business:business_brief',excerpt='all day',relation='inference')]))
    response = j.http.post('/app/setup/guide/diary/suggest', json=dict(revision=view['revision'],
        stop=view['stop']['id'], operation='suggest'))
    assert response.status_code == 200
    preview = response.json()
    assert preview['revision'] == view['revision']
    fields={f['key']:f for f in preview['discovery']['card']['fields']}
    assert fields['diary.capacity']['suggestion'] == 2 and fields['diary.capacity']['earlier_source'] == 'About you'
    assert fields['diary.capacity']['suggestion_source'] == 'recall'
    assert fields['diary.time_shape']['suggestion'] is None and fields['diary.repeats']['suggestion'] is None
    assert 'diary.capacity' not in {a['question'] for a in j.state()['answers'].values()}
    j.diary('save_card', value=dict(fields={'diary.example':'An appointment','diary.capacity':3},
                                    takes_bookings=False))
    assert j.state()['guide']['current'] == 'orientation.money'
    assert next(a['value'] for a in j.state()['answers'].values() if a['question']=='diary.capacity') == 3


def test_enquiry_gathers_only_named_diary_details_without_live_scheduling(monkeypatch):
    from app import db, pipeline
    monkeypatch.setattr(db, 'active_modules', lambda tid: [])
    state = {'diaries':{
        'w':dict(id='w',order=1,status='confirmed',label='Weddings',takes_bookings=True,
                 services=['Half day','Full day'],requirements=['Venue']),
        'e':dict(id='e',order=2,status='confirmed',label='Editing',takes_bookings=False)}}
    tools, executor, _, _, flags = pipeline._scheduling_setup(
        't1', None, None, None, booking_cfg={}, diary_state=state)
    assert tools is None and executor is None and flags['gather_intake']
    assert 'Weddings (Half day, Full day): Venue' in flags['intake']
    assert 'Editing: tracking only' in flags['intake']


def test_requirement_preview_can_use_its_own_confirmed_diary_answers():
    from app.diary_discovery import earlier_source
    signal = dict(kind='answer', value=dict(question='diary.example',
                  scope_type='diary', scope_id='visits', value='A repair visit'))
    stop = dict(kind='diary_requirements', diary='visits')
    assert earlier_source(signal, stop) == 'This diary'
    assert earlier_source(signal, dict(kind='diary_requirements', diary='other')) is None
    assert earlier_source(signal, dict(kind='diary_card', diary='visits')) is None


def test_empty_diary_preview_skips_model_without_eligible_evidence(at_discovery, monkeypatch):
    from app import diary_discovery, setup_context
    j = at_discovery
    view = j.diary('choose', labels=['Visits'], cards=True).json()
    monkeypatch.setattr(setup_context, 'build', lambda context: {'signals': []})
    async def unexpected(*args, **kwargs):
        pytest.fail('An empty evidence pack must not call the model')
    monkeypatch.setattr(diary_discovery, 'interpret', unexpected)
    result = j.http.post('/app/setup/guide/diary/suggest',
        json=dict(revision=view['revision'], stop=view['stop']['id'], operation='suggest'))
    assert result.status_code == 200
    assert result.json()['diary_check'] == 'empty'
    assert j.state()['revision'] == view['revision']
