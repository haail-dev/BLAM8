"""Native page/card/guide/sync integration over real HTTP and disposable SQL."""
import json
from pathlib import Path
import os
import shutil
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import time
from uuid import uuid4
import pytest
from fastapi import Request, Response
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from app import dashboard, db, device_sync as sync
from app.auth import TenantCtx, require_onboarded, require_tenant
from app.main import app
from tests.test_guided_setup import cluster,database,journey,guide_journey,model,change,seed_reviewed_voice
from tests.test_device_sync import Store
from tests.test_knowledge_guidance_browser import chromium_binary,devtools_port

ROOT=Path(__file__).resolve().parents[1]


def test_grouped_setup_nudge_enters_the_same_guide():
    result=subprocess.run([shutil.which('node'),str(ROOT/'tests/replays/guided_setup_entry.mjs')],
        cwd=ROOT,capture_output=True,text=True,timeout=15)
    assert result.returncode==0,result.stdout+result.stderr


@pytest.mark.parametrize('width,height,theme',[(390,844,'light'),(1280,900,'dark'),(320,640,'dark'),(768,900,'light')])
def test_real_diary_projections_edits_accept_and_device_restore(guide_journey,monkeypatch,tmp_path,width,height,theme):
    run_browser(guide_journey,monkeypatch,tmp_path,width,height,theme,'diary')


@pytest.mark.parametrize('area,width,height,theme',[('picker',940,900,'dark'),('records_resume',959,1039,'dark'),('records_empty',959,1039,'dark'),('records',390,844,'dark'),('records',820,1024,'dark'),('charges',1280,900,'light'),('deposit_resume',959,1039,'dark'),('contact_fields',820,1024,'dark'),('pipeline',820,1024,'dark'),('held_pipeline',820,1024,'dark')])
def test_records_and_charges_real_native_decision_journeys(guide_journey,monkeypatch,tmp_path,area,width,height,theme):
    run_browser(guide_journey,monkeypatch,tmp_path,width,height,theme,area)


@pytest.mark.parametrize('entry',['handoff','handoff_assistant'])
def test_knowledge_handover_to_real_diary_without_intake_redirect(guide_journey,monkeypatch,tmp_path,entry):
    run_browser(guide_journey,monkeypatch,tmp_path,940 if entry=='handoff_assistant' else 390,844,'light',entry)


@pytest.mark.parametrize('race', [True, 'inflight'])
def test_progress_poll_during_save_does_not_start_next_question(guide_journey,monkeypatch,tmp_path,race):
    run_browser(guide_journey,monkeypatch,tmp_path,940,844,'light','handoff_assistant',race=race)


@pytest.mark.parametrize('area', ['field_empty', 'field_failure'])
def test_field_suggestion_empty_and_failure_survive_reload(guide_journey,monkeypatch,tmp_path,area):
    run_browser(guide_journey,monkeypatch,tmp_path,940,844,'light',area)


@pytest.mark.parametrize('area,width', [('field_review_chat',940),('field_review_held',940),('field_review_held',390)])
def test_current_record_conversation_review_and_recovery(guide_journey,monkeypatch,tmp_path,area,width):
    run_browser(guide_journey,monkeypatch,tmp_path,width,844,'light',area)


@pytest.mark.parametrize('width,height', [(959,953),(390,844)])
def test_two_diary_reply_keeps_dock_in_place(guide_journey,monkeypatch,tmp_path,width,height):
    run_browser(guide_journey,monkeypatch,tmp_path,width,height,'dark','two_diaries')


def test_weekday_collection_projects_exact_members_without_serialising_proposals(guide_journey,monkeypatch,tmp_path):
    run_browser(guide_journey,monkeypatch,tmp_path,390,844,'light','hours')


def test_changed_knowledge_requires_visible_resolution_before_native_accept(guide_journey,monkeypatch,tmp_path):
    run_browser(guide_journey,monkeypatch,tmp_path,390,844,'light','knowledge_conflict')


@pytest.mark.parametrize('area,width,theme', [('recovery_reload',959,'dark'),('recovery_reload',390,'light'),('recovery_transcript',959,'dark'),('recovery_loading_failure',959,'dark'),('recovery_draft_failure',959,'dark')])
def test_recovery_first_paint_and_no_automatic_model_call(guide_journey,monkeypatch,tmp_path,area,width,theme):
    run_browser(guide_journey,monkeypatch,tmp_path,width,900,theme,area)


def run_browser(j,monkeypatch,tmp_path,width,height,theme,area,race=False):
    progress_calls=[]
    field_calls=[]
    if area.startswith('handoff'):
        from app import onboarding, onboarding_state, onboarding_routes
        from copy import deepcopy
        seed_reviewed_voice(j)
        monkeypatch.setattr(db, 'is_onboarded', lambda *a, **kw: False)
        monkeypatch.setattr(db, 'get_connection_status', lambda *a, **kw: True)
        from app import setup_held, voice_completion
        monkeypatch.setattr(setup_held, 'load', lambda *a, **kw: [])
        monkeypatch.setattr(setup_held, 'mark_used', lambda *a, **kw: None)
        def save_seeded_voice(ctx, expected, values):
            voice_completion.require(values)
            assert json.loads(expected) == voice_completion.snapshot(db.get_tenant_config(ctx.tenant_id, client=ctx.client))
            j.execute('update tenant_config set agent_name=%s,tone=%s,sign_off=%s where tenant_id=%s',
                      values['agent_name'], values['tone'], values['sign_off'], j.tenant)
        monkeypatch.setattr(voice_completion, 'save', save_seeded_voice)
        context=onboarding_state.load(j.ctx);state=deepcopy(context['state']);state.pop('guide')
        onboarding_state.save(j.ctx,context['state'],state)
        j.execute('alter table tenant_config add column if not exists business_brief text')
        j.execute('update tenant_config set business_brief=%s where tenant_id=%s','We inspect equipment.',j.tenant)
        monkeypatch.setattr(db,'set_onboarded',lambda *a,**k:None)
        monkeypatch.setattr(db,'upsert_tenant_config',lambda *a,**k:None)
        for name in ('list_bookings','list_email_log','list_branches','list_pallet_types'):
            monkeypatch.setattr(db,name,lambda *a,**k:[])
        monkeypatch.setattr(db,'module_active',lambda tid,module,**kw:module in ('scheduling','crm'))
        monkeypatch.setattr(db,'is_enterprise',lambda *a,**k:False)
        monkeypatch.setattr(db,'get_member',lambda *a,**k:{'role':'owner'})
        from app import setup_draft
        async def progress_options(tenant, pack, phase, saved):
            progress_calls.append(dict(at=time.time(),phase=phase,saved=saved))
            if phase == 'quiet':
                return [dict(days=9, reason='Follow up after nine days.')]
            return [dict(label='Request received', stage_type='active', reason='Track new requests.')]
        monkeypatch.setattr(setup_draft, 'progress_options', progress_options)
        from app import diary_discovery
        from types import SimpleNamespace
        async def calendar_options(*args):
            return ([dict(id='s1', label='Site visits', reason='You inspect equipment.', signal_ids=['business:brief'], seed={})],
                    SimpleNamespace(model='synthetic', usage=SimpleNamespace(input_tokens=4, output_tokens=4)))
        async def calendar_help(*args, sections=(), preview=False):
            if preview:
                return (dict(reply='', answers=[], new_diaries=[], requirements=[], evidence=[]),
                        SimpleNamespace(model='synthetic', usage=SimpleNamespace(input_tokens=4, output_tokens=4)))
            assert 'Party size' in sections and 'Resource types' in sections
            question, history = args[2:4]
            if question.startswith('Talk me through'):
                assert any('guest limit across two rooms' in turn['content'] for turn in history)
            reply = ('Which details do you need before a booking?' if 'booking requirements' in question
                     else 'Which days can customers book?' if 'time and availability' in question
                     else 'Is the guest limit shared across rooms?')
            return (dict(reply=reply, answers=[], new_diaries=[],
                         diary_sections=['Party size', 'Resource types']),
                    SimpleNamespace(model='synthetic', usage=SimpleNamespace(input_tokens=4, output_tokens=4)))
        monkeypatch.setattr(diary_discovery, 'suggest', calendar_options)
        monkeypatch.setattr(diary_discovery, 'interpret', calendar_help)
        # Exercise the actual incomplete-intake condition. Only the guided
        # orientation may render the Diary before its later intake step.
        monkeypatch.setattr(dashboard,'_intake_configured',lambda ctx:False)
        original_step=onboarding._step_ctx
        monkeypatch.setattr(onboarding,'_step_ctx',lambda *a,**kw:original_step(*a,**kw)|{'concierge_on':False})
        path='/onboarding/voice';view=onboarding.voice_get
        proposed=change('diary_settings',0,[dict(fields={'key':'stay_mode','value':False})])
    elif area=='two_diaries':
        j.execute('alter table tenant_config add column if not exists business_brief text')
        j.execute('update tenant_config set business_brief=%s where tenant_id=%s',
                  'We track the venue for weddings and coordinate arrivals with guests. Weddings never repeat. A contact number is required for each wedding.',j.tenant)
        from app import diary_discovery
        from types import SimpleNamespace
        for _ in range(3):
            j.guide_action('relevance', 'deferred')
        j.guide_action('relevance', 'needed')
        usage=SimpleNamespace(model='synthetic', usage=SimpleNamespace(input_tokens=4, output_tokens=4))
        async def options(*args):
            return [dict(id='s1',label='Appointments',reason='Customer bookings',signal_ids=['module:scheduling'],seed={})],usage
        async def two_diaries(*args, **kwargs):
            if kwargs.get('preview'):
                stop=args[1]
                if stop['title']=='Weddings' and stop['kind']=='diary_card':
                    return dict(reply='',new_diaries=[],answers=[
                        dict(diary='Weddings',question='diary.example',state='answered',value_json='"Venue details"'),
                        dict(diary='Weddings',question='diary.time_shape',state='answered',value_json='"set_time"'),
                        dict(diary='Weddings',question='diary.repeats',state='answered',value_json='"no"')],
                        evidence=[dict(key=k,signal_id='business:business_brief',excerpt=v,relation=r) for k,v,r in
                                  [('diary.example','track the venue','inference'),('diary.time_shape','coordinate arrivals','inference'),
                                   ('diary.repeats','Weddings never repeat','recall')]]),usage
                if stop['title']=='Weddings' and stop['kind']=='diary_requirements':
                    return dict(reply='',new_diaries=[],answers=[],requirements=['Venue address','Contact number'],
                                evidence=[dict(key=k,signal_id='business:business_brief',excerpt=v,relation=r) for k,v,r in
                                          [('Venue address','track the venue','inference'),
                                           ('Contact number','contact number is required','recall')]]),usage
                return dict(reply='',new_diaries=[],answers=[],requirements=[],evidence=[]),usage
            if args[2].startswith('I have two diaries'):
                return dict(reply='What goes in the first diary?',new_diaries=[],answers=[]),usage
            return (dict(reply='You keep the names of the couple, the venue and the date in Weddings. '
                               'You take only one couple per day, including half-day weddings. '
                               'Your editing diary tracks when the photographs need to be ready and '
                               'when each gallery is due for delivery. Who enters each wedding after the couple confirms?',
                         new_diaries=[dict(label='Weddings', example=None),
                                      dict(label='Editing & delivery', example=None)],
                         answers=[dict(diary='Weddings',question='diary.capacity',state='answered',value_json='1')]),
                    usage)
        monkeypatch.setattr(diary_discovery, 'suggest', options)
        monkeypatch.setattr(diary_discovery, 'interpret', two_diaries)
        path='/app/diary/settings';view=dashboard.diary_settings
        proposed=[]
    elif area=='hours':
        j.move('diary_settings/working_days');path='/app/diary/settings';view=dashboard.diary_settings
        proposed=change('diary_settings',0,[dict(fields={'key':'working_days','value':['mon','wed']})])
    elif area=='diary':
        j.move('diary_settings/min_notice_hours')
        path='/app/diary/settings';view=dashboard.diary_settings
        proposed=change('diary_settings',0,[dict(fields={'key':'min_notice_hours','value':24}),dict(fields={'key':'horizon_days','value':60})])
    elif area=='contact_fields':
        from app import setup_card_store
        def history(tid, page, before=None, **kwargs):
            rows = j.query('select revision,card from setup_card_revisions where tenant_id=%s and page=%s '
                           'and revision < %s order by revision desc limit 50', tid, page, before or 2147483647, all=True)
            return [dict(revision=rev, card=card) for rev, card in rows]
        monkeypatch.setattr(setup_card_store, 'history', history)
        monkeypatch.setattr(db, 'get_member', lambda *a, **kw: {'role':'owner'})
        j.guide_action('relevance', 'off')
        path='/app/crm/fields';view=dashboard.crm_fields_page
        proposed=change('crm_fields',0,[dict(name='contact_field',fields=dict(label='Phone number',
            required=False,probe_behaviour='passive',staff_can_see=False))])
    elif area=='deposit_resume':
        from tests.test_guided_setup import turn
        from app import onboarding_state
        from copy import deepcopy
        path='/app/invoices/settings';view=dashboard.invoice_settings_view
        stop='invoice_settings/default_deposit_percent'
        j.move(stop)
        proposed=change('invoice_settings',0,[dict(fields=dict(key='default_deposit_percent',value=None)),
                                               dict(fields=dict(key='deposit_on_confirm',value=False))])
        model(monkeypatch,proposed)
        turn(j,'Leave the deposit percentage blank and switch off deposits on confirmation.')
        j.move('explain.'+stop)
        context=onboarding_state.load(j.ctx)
        state=deepcopy(context['state'])
        state['guide']['decisions'][stop]='deferred'
        onboarding_state.save(j.ctx,context['state'],state)
        proposed=[]
    elif area in ('pipeline','held_pipeline'):
        j.move('relevance.records.progress')
        path='/app/crm/settings';view=dashboard.crm_settings_page
        proposed=change('crm_settings',0,[dict(name='stage',fields=dict(name=n)) for n in ('New enquiry','Quote sent','Booked','Declined')])
        if area=='held_pipeline':
            from tests.test_guided_setup import turn,accept_current
            j.move('crm_settings/quiet_days')
            model(monkeypatch,proposed)
            turn(j,'Track these four stages.')
            model(monkeypatch,change('crm_settings',1,[dict(fields=dict(key='quiet_days',value=7))]))
            turn(j,'Flag a contact after seven days.')
            reminder=next(line for line in j.row('tenant_config',j.tenant)['setup_cards']['crm_settings']['lines'] if line['name']=='setting')
            accept_current(j,'crm_settings',[reminder['id']])
            assert j.state()['guide']['current']=='crm_settings/stage'
    elif area.startswith('field_review_'):
        from app import setup_draft
        from tests.test_guided_field_review import seed_fields, proposed_fields, historic_proposal, groups
        seed_fields(j)
        field_baseline = groups(j)
        if area == 'field_review_held':
            historic_proposal(j, monkeypatch)
        path='/app/crm/fields';view=dashboard.crm_fields_page
        proposed=proposed_fields()
        async def fields(tenant, pack, current, existing):
            field_calls.append(current['label'])
            return dict(related=[dict(label='Reference', origin='inferred')], contact=[],company=[],deal=[])
        monkeypatch.setattr(setup_draft,'record_field_options',fields)
    elif area in ('field_empty','field_failure'):
        from app import setup_draft
        j.move('relevance.records.information')
        path='/app/crm/fields';view=dashboard.crm_fields_page
        proposed=[]
        async def fields(*args):
            field_calls.append(area)
            if area=='field_failure':
                raise RuntimeError('synthetic suggestion failure')
            return dict(contact=[],company=[],deal=[])
        monkeypatch.setattr(setup_draft,'record_field_options',fields)
    elif area=='picker':
        from app import setup_draft
        monkeypatch.setattr(db, 'get_member', lambda *args: {'role': 'owner'})
        path='/app/diary/dependants';view=dashboard.diary_dependants
        async def options(*args):
            return [dict(label=label, reason='Keep details for each one.') for label in ('Site', 'Unit')]
        monkeypatch.setattr(setup_draft,'record_type_options',options)
        async def field_options(tenant, pack, current, existing):
            field_calls.append(current['label'])
            label = {'Site': 'Access point', 'Equipment': 'Serial number'}[current['label']]
            return {'related': [dict(label=label, origin='inferred')],
                    'contact': [] if existing['contact'] else [dict(label='Phone number', origin='common')]}
        monkeypatch.setattr(setup_draft,'record_field_options',field_options)
        proposed=[]
    elif area.startswith('recovery_'):
        from tests.test_setup_save_recovery import seed_cleared_card
        j.move('dependants/group')
        if area not in ('recovery_transcript','recovery_draft_failure'):seed_cleared_card(j, revisions=4)
        path='/app/diary/dependants';view=dashboard.diary_dependants
        proposed=change('dependants',0 if area=='recovery_transcript' else 4,[dict(name='group',fields=dict(label=k,cardinality='many'))
                                      for k in ('Property','Resident','Contractor')])
    elif area in ('records_resume','records_empty'):
        from app import guided_setup
        from tests.test_guided_setup import turn
        path='/app/diary/dependants';view=dashboard.diary_dependants
        registry=guided_setup.registry
        def old_registry():
            stops=registry()
            stops['dependants/group']['catalogue']=['dependants/group']
            return stops
        with monkeypatch.context() as old:
            old.setattr(guided_setup,'registry',old_registry)
            j.move('dependants/group')
            kinds=['Property','Resident','Contractor']
            model(old,change('dependants',0,[dict(name='group',fields=dict(label=k,cardinality='many')) for k in kinds]))
            turn(j,'Keep a record for each of these types.')
            fields=[('Property','Address'),('Resident','Visit preference'),('Contractor','Trade'),('Resident','Property')]
            model(old,change('dependants',1,[dict(name='field',fields=dict(kind=k,label=v,type='text')) for k,v in fields]))
            turn(j,'Keep these details with their records.')
            j.guide_action('refresh_preview')
            assert len(j.state()['guide']['pending']['dependants/group']['ids'])==3
        if area=='records_empty':
            card=j.row('tenant_config',j.tenant)['setup_cards']['dependants']
            fields=[dict(op='remove',id=l['id']) for l in card['lines'] if l['name']=='field']
            response=j.http.post('/concierge/setup-cards/dependants/changes',json=dict(revision=card['revision'],changes=fields))
            assert response.status_code==200,response.text
        proposed=[]
    elif area=='records':
        from types import SimpleNamespace
        from app import setup_draft
        # On arrival the owner has not supplied Item or Reference yet. Replaying
        # their later revision-zero proposal here would make the real turn stale.
        async def ask_for_details(*args, **kwargs):
            return (dict(reply='Which records and details should I track?', setup_changes=[]),
                    SimpleNamespace(model='synthetic', usage=SimpleNamespace(input_tokens=4, output_tokens=4)))
        monkeypatch.setattr(setup_draft, 'draft', ask_for_details)
        j.move('dependants/field');path='/app/diary/dependants';view=dashboard.diary_dependants
        proposed=change('dependants',0,[dict(name='group',fields={'label':'Item','plural':'Items','cardinality':'many'}),
            dict(name='field',fields={'kind':'Item','label':'Reference','type':'text','required':False,'durability':'once','gate':False,'hint':''})])
    else:
        from app import guided_setup
        j.move(next(s['id'] for s in guided_setup.registry().values() if s['page']=='invoice_settings' and len(s['catalogue'])>3))
        path='/app/invoices/settings';view=dashboard.invoice_settings_view
        choices={'show_vat':False,'vat_rate':0,'prices_include_vat':False,'show_business_details':False,
            'show_payment_terms':True,'payment_terms':'On completion','default_quote_valid_days':30}
        proposed=change('invoice_settings',0,[dict(fields={'key':k,'value':v}) for k,v in choices.items()])
        if area=='knowledge_conflict':
            from copy import deepcopy
            from app import onboarding_state
            j.execute('insert into invoice_settings(tenant_id,payment_terms) values(%s,%s)',j.tenant,'Existing saved terms')
            q=dict(id='knowledge.payment-question',canonical='setting.invoice_settings.payment_terms',state='answered',
                   answer='Within 14 days',evidence_revision='v1',source_review='review')
            monkeypatch.setattr(onboarding_state,'knowledge_candidates',lambda _: [deepcopy(q)])
            j.guide_action('retry_knowledge')
            q.update(answer='Before work begins',evidence_revision='v2')
    j.execute((ROOT/'db/migrations/20261004_setup_forms.sql').read_text())
    j.execute((ROOT/'db/migrations/20261020_device_sync.sql').read_text())
    user=str(uuid4());ctx=TenantCtx(j.tenant,None,user)
    async def auth(request:Request,response:Response):
        request.state.tenant_id=j.tenant;request.state.user_email='owner@example.test'
        return ctx
    app.dependency_overrides[require_onboarded]=auth
    app.dependency_overrides[require_tenant]=auth
    monkeypatch.setattr(sync,'require_tenant',auth)
    monkeypatch.setattr(sync.settings,'device_sync_enabled',True)
    class Combined(Store):
        def rpc(self,name,args):
            if name in ('save_onboarding_state','change_setup_card','read_setup_cards','read_onboarding_operation',
                        'claim_setup_field_options','finish_setup_field_options'):return j.rpc.rpc(name,args)
            return super().rpc(name,args)
    monkeypatch.setattr(db,'db',lambda:Combined(((j.rpc.driver,j.rpc.dsn),j.tenant,user)))
    if area=='recovery_transcript':
        j.execute('insert into device_sync(tenant_id,user_id,channel,revision,payload) values(%s,%s,%s,1,%s::jsonb)',
                  j.tenant,user,'flow',json.dumps(dict(path='/app/diary/dependants',messages=[
                    dict(role='user',content='Keep the three related record types.',guide_stop='dependants/group'),
                    dict(role='assistant',content='The save could not be confirmed. Reload to check before retrying.',guide_stop='dependants/group')])))
    if area.startswith('field_review_'):
        j.execute('insert into device_sync(tenant_id,user_id,channel,revision,payload) values(%s,%s,%s,1,%s::jsonb)',
                  j.tenant,user,'flow',json.dumps(dict(path='/app/crm/fields',messages=[
                    dict(role='assistant',content='Earlier discussion about optional details. '*12,
                         guide_stop='relevance.records.information') for _ in range(4)] + [
                    dict(role='assistant',content='Kept that suggestion for Occupant; no settings were changed.',
                         guide_stop='relevance.records.information')])))
    monkeypatch.setattr(db,'calendar_connected',lambda *a,**k:False)
    monkeypatch.setattr(db,'list_mailboxes',lambda *a,**k:[dict(tenant_id=j.tenant,address='owner@example.test')])
    monkeypatch.setattr(db,'setup_has_booking_history',lambda *a,**k:False)
    model_calls=model(monkeypatch,proposed)
    if area in ('records_empty','recovery_reload','recovery_transcript'):
        # Opening the independent information picker is a legitimate later
        # workflow. Isolate its suggestion source from the recovery turn count.
        from app import setup_draft
        async def next_fields(*args):
            return {'contact': [], 'related': []}
        monkeypatch.setattr(setup_draft, 'record_field_options', next_fields)
    original_ctx=dashboard._ctx
    monkeypatch.setattr(dashboard,'_ctx',lambda active,ctx,**kw:original_ctx(active,ctx,**kw)|{
        'guided_setup_meta':j.state().get('guide'),'scheduling_on':True,'concierge_on':True,
        'device_sync_enabled':lambda:True})
    def render(handler):
        def page(request:Request):
            request.state.tenant_id=j.tenant;request.state.user_email='owner@example.test'
            response=handler(request,ctx=ctx)
            if area.startswith('handoff'):
                response.body = response.body.replace(b'</main>', b"""</main><script>
                  window.firstSetupLayout = {
                    width: document.querySelector('[data-onboarding-column]').getBoundingClientRect().width,
                    padding: parseFloat(getComputedStyle(document.body).paddingRight)
                  };
                </script>""")
            if area.startswith('handoff'):
                response.body=response.body.replace(b'</body>', b'''<script>
                  const loadingWidget=document.querySelector('[data-guide-loading]');
                  const nativeDiary=document.getElementById('diary-native-settings');
                  if(nativeDiary)window.initialDiaryHidden=getComputedStyle(nativeDiary).display==='none';
                  if(loadingWidget)window.initialTranscriptVisibility=getComputedStyle(loadingWidget.querySelector('#bc-messages')).visibility;
                </script></body>''')
            response.body=response.body.replace(b'<html lang="en"',('<html data-theme="'+theme+'" lang="en"').encode())
            response.headers['content-length']=str(len(response.body))
            response.set_cookie('bl_csrf','test-csrf')
            return response
        return page
    views={path:view}
    if area.startswith('handoff') or area=='two_diaries':
        from app import onboarding_routes
        views['/app/setup/charges']=lambda request,ctx:onboarding_routes.group_page(request,'charges',ctx=ctx)
        views['/app/setup/charges/preferences']=onboarding_routes.money_preferences_page
        views['/app/setup/charges/complete']=onboarding_routes.money_complete_page
    if area=='picker':views.update({'/app/crm/fields':dashboard.crm_fields_page,'/app/crm/settings':dashboard.crm_settings_page})
    if area in ('records','records_resume','records_empty','recovery_reload','recovery_transcript'):views['/app/crm/fields']=dashboard.crm_fields_page
    if area=='held_pipeline':views['/app/diary/dependants']=dashboard.diary_dependants
    if area=='records':views['/app/crm/settings']=dashboard.crm_settings_page
    if area=='contact_fields':views['/app/crm/settings']=dashboard.crm_settings_page
    if area.startswith('handoff'):views.update({'/app/setup/records':lambda request,ctx:onboarding_routes.group_page(request,'records',ctx=ctx),
        '/app/setup/diary':lambda request,ctx:onboarding_routes.group_page(request,'diary',ctx=ctx),
        '/app/diary/dependants':dashboard.diary_dependants,
        '/app/crm/fields':dashboard.crm_fields_page,'/app/crm/settings':dashboard.crm_settings_page,
        '/app/diary':dashboard.diary_view,'/app/diary/settings':dashboard.diary_settings})
    page_routes=[APIRoute(url,render(handler)) for url,handler in views.items()]
    for route in page_routes:app.router.routes.insert(0,route)
    requests=[]
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):self.dispatch()
        def do_POST(self):self.dispatch()
        def log_message(self,*a):pass
        def dispatch(self):
            started=time.time()
            body=self.rfile.read(int(self.headers.get('content-length',0)))
            if area=='recovery_draft_failure' and self.path=='/app/setup/guide/draft':
                requests.append(dict(path=self.path,method=self.command,status=503,started=started,
                    operation=self.headers.get('X-Blam8-Operation')))
                self.send_response(503);self.send_header('Content-Type','application/json');self.end_headers()
                self.wfile.write(b'{"detail":"The saved conversation could not be checked. Reload before requesting suggestions."}');return
            if area.startswith('recovery_') and self.path=='/app/setup/guide/state':
                # Hold the first paint long enough to expose any generic Help
                # header/form before the real guide has finished loading.
                __import__('time').sleep(.35)
                if area=='recovery_loading_failure':
                    self.send_response(503);self.end_headers();self.wfile.write(b'{"detail":"Synthetic load failure"}');return
            c=TestClient(app)
            try:result=c.request(self.command,self.path,content=body,headers=dict(self.headers),follow_redirects=False)
            finally:c.close()
            if self.path.startswith(('/device-sync/','/app/setup/','/concierge/','/onboarding/')):
                try:incoming=json.loads(body) if body else {};outgoing=result.json()
                except ValueError:incoming={};outgoing={}
                requests.append(dict(path=self.path,method=self.command,status=result.status_code,location=result.headers.get('location'),
                    started=started,finished=time.time(),response_revision=result.headers.get('X-Blam8-Revision'),
                    active_question=(outgoing.get('stop') or {}).get('id'),
                    error=outgoing.get('detail') if result.status_code>=400 else None,
                    revision=incoming.get('revision'),result_revision=outgoing.get('revision'),operation=self.headers.get('X-Blam8-Operation') or incoming.get('operation'),
                    patch_keys=sorted((incoming.get('patch') or {}).keys()),
                    channel=self.headers.get('X-Blam8-Channel'),workspace_revision=self.headers.get('X-Blam8-Revision')))
            self.send_response(result.status_code)
            for key,value in result.headers.multi_items():
                if key.lower() not in ('connection','transfer-encoding'):self.send_header(key,value)
            self.end_headers()
            try:self.wfile.write(result.content)
            except (BrokenPipeError,ConnectionAbortedError):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    profile=tmp_path/'profile'
    command=[chromium_binary(),'--headless=new','--no-sandbox','--disable-gpu','--disable-background-networking',
        '--disable-component-update','--disable-sync','--no-first-run','--no-proxy-server','--remote-debugging-port=0',
        '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--user-data-dir='+str(profile),
        f'http://127.0.0.1:{server.server_port}'+path]
    try:
        with (tmp_path/'chrome.log').open('w') as log:
            browser=subprocess.Popen(command,stdout=log,stderr=log)
            try:
                port=devtools_port(profile)
                with (tmp_path/'native.log').open('w') as native_log:
                    run=subprocess.run([shutil.which('node'),str(ROOT/'tests/replays/guided_setup_native.mjs'),str(port),str(server.server_port),
                        str(width),str(height),str(tmp_path),theme,area,'progress-race-inflight' if race=='inflight' else 'progress-race' if race else ''],stdout=native_log,stderr=subprocess.STDOUT,text=True,timeout=90)
                assert run.returncode==0,(tmp_path/'native.log').read_text(errors='replace')+'\n'+json.dumps(requests[-35:],indent=2)
            finally:
                if os.name=='nt':
                    subprocess.run(['taskkill','/PID',str(browser.pid),'/T','/F'],stdout=log,stderr=log,timeout=5)
                browser.kill();browser.wait(timeout=10)
        if area.startswith('handoff'):
            assert not any(r['operation']=='start' for r in requests)
            handoffs = [r['location'] for r in requests if r['path']=='/onboarding/voice' and r['method']=='POST' and r['status']==303]
            assert handoffs == ['/app/setup/records']
            from app import intake
            saved=j.row('scheduling_config',j.tenant)
            assert not intake.stay_mode(saved)
            assert not (saved or {}).get('intake_configured_at')
            assert next(d for d in j.state()['diaries'].values() if d['label']=='Inspections')['requirements']==['Access document']
            assert not any(r['operation']=='pause' for r in requests)
            assert j.state()['guide']['intro_ack'] is True
            assert {c:j.state()['capabilities'].get(c) for c in ('related_records','record_information','lifecycle')}=={
                'related_records':'off' if area=='handoff_assistant' else 'deferred',
                'record_information':'off' if area=='handoff_assistant' else 'deferred','lifecycle':'needed' if area=='handoff_assistant' else 'deferred'}
            if area=='handoff_assistant':
                assert j.query('select name,stage_type from crm_stages where tenant_id=%s',j.tenant,all=True)==[('Request received','active')]
                assert j.row('tenant_config',j.tenant)['crm_quiet_days']==9
                if race:
                    options=[r for r in requests if r['path']=='/app/setup/guide/progress-options']
                    assert len(options)==2 and all(r['status']==200 for r in options),options
                    assert not any(r['status']==409 for r in requests),requests
                    assert [call['phase'] for call in progress_calls]==['stages','quiet']
                    saves=[r for r in requests if r['path']=='/app/setup/guide/progress-choice']
                    assert len(saves)==3 and saves[0]['operation']==saves[1]['operation']
                    assert saves[0]['response_revision']==saves[1]['response_revision']
            assert j.state()['guide']['status']=='finished'
            assert not any(r['path']=='/app/setup/charges/complete' for r in requests)
            assert j.state()['guide']['decisions']['orientation.money']==('off' if area=='handoff_assistant' else 'deferred')
        elif area=='two_diaries':
            assert j.state()['money_assistance']['mode'] == 'review'
            assert j.state()['money_assistance']['documents'] == ['quotes']
            saved={d['label']:d for d in j.state()['diaries'].values()}
            assert sorted(saved)==['Client consultations','Editing & delivery','Weddings']
            assert saved['Weddings']['requirements']==(['Access notes','Venue'] if width==390 else ['Contact number','Venue'])
            assert not saved['Client consultations']['takes_bookings'] and not saved['Editing & delivery']['takes_bookings']
        elif area=='hours':
            saved=j.row('scheduling_config',j.tenant)
            assert saved['working_days']=='mon,wed'
        elif area=='diary':
            saved=j.row('scheduling_config',j.tenant)
            assert saved['min_notice_hours']==24 and saved['horizon_days']==45
            assert j.state()['guide']['decisions']['diary_settings/min_notice_hours']=='applied'
            turns=[r for r in requests if r['path']=='/app/setup/guide/turn']
            assert len(turns)==2 and turns[0]['operation']==turns[1]['operation']
            assert len(model_calls)==1
        elif area=='contact_fields':
            saved=j.query('select label from crm_field_definitions where tenant_id=%s', j.tenant, all=True)
            assert saved == [('Phone number',)]
            assert j.state()['guide']['decisions']['crm_fields/contact_field']=='applied'
            assert j.state()['guide']['decisions']['need.company_fields']=='needed'
            assert j.state()['guide']['decisions']['need.deal_fields']=='off'
        elif area in ('pipeline','held_pipeline'):
            saved=j.query('select name from crm_stages where tenant_id=%s order by name',j.tenant,all=True)
            assert saved==[('Booked',),('Declined',),('New enquiry',),('Quote sent',)]
            assert j.state()['guide']['decisions']['crm_settings/stage']=='applied'
        elif area=='picker':
            assert field_calls==['Site','Equipment']
            saved=j.query('select label from requirement_groups where tenant_id=%s order by display_order',j.tenant,all=True)
            assert saved==[('Site',),('Equipment',)]
            related=j.query('select label,fields from requirement_groups where tenant_id=%s order by display_order',j.tenant,all=True)
            assert [(name,[f['label'] for f in fields]) for name,fields in related]==[('Site',['Access point']),('Equipment',['Asset tag'])]
            assert j.query('select entity,label,probe_behaviour,required from crm_field_definitions where tenant_id=%s',j.tenant,all=True)==[('contact','Phone number','passive',False)]
            assert j.state()['guide']['current']=='relevance.records.progress'
        elif area.startswith('field_review_'):
            from tests.test_guided_field_review import groups
            saved = groups(j)
            assert saved[0] == field_baseline[0] and saved[2] == field_baseline[2]
            assert [f['label'] for f in saved[1][2]] == ['Contact phone','Access instructions']
            assert j.http.get('/app/setup/guide/state').json()['field_picker']['label'] == 'Supplier'
            assert len(model_calls) == int(area == 'field_review_chat')
            assert field_calls == (['Occupant','Supplier'] if area == 'field_review_chat' else ['Supplier'])
            assert not any(r['status'] >= 400 for r in requests)
            accepts = [r for r in requests if r['path']=='/concierge/setup-cards/dependants/accept']
            assert len(accepts) == 2 and accepts[0]['operation'] == accepts[1]['operation']
            assert accepts[0]['response_revision'] == accepts[1]['response_revision']
            saved = [(str(identity), label, fields) for identity, label, fields in saved]
        elif area in ('field_empty','field_failure'):
            assert field_calls==[area]
            saved=j.query('select count(*) from crm_field_definitions where tenant_id=%s',j.tenant)
            assert saved==(0,)
            assert j.state()['guide']['current']=='relevance.records.information'
        elif area in ('records_empty','recovery_reload','recovery_transcript','recovery_loading_failure','recovery_draft_failure'):
            saved=j.query('select label,cardinality,fields from requirement_groups where tenant_id=%s order by label',j.tenant,all=True)
            if area in ('recovery_loading_failure','recovery_draft_failure'):
                assert saved==[] and len(model_calls)==0
            else:
                assert saved==[('Contractor','many',[]),('Property','many',[]),('Resident','many',[])]
                assert j.state()['guide']['current']!='dependants/group'
                assert len(model_calls)==int(area.startswith('recovery_'))
            if area=='recovery_draft_failure':
                # Initial document plus the instrumented reload each make one
                # rejected HTTP request, and neither invokes the model.
                drafts=[r for r in requests if r['path']=='/app/setup/guide/draft']
                assert len(drafts)==2, drafts
                assert all(r['operation'] for r in drafts), drafts
                assert drafts[0]['operation']!=drafts[1]['operation'], drafts
            else:
                assert not any(r['path']=='/app/setup/guide/draft' for r in requests)
        elif area=='records_resume':
            saved=j.query('select label,fields from requirement_groups where tenant_id=%s',j.tenant,all=True)
            assert {k:[f['label'] for f in fs] for k,fs in saved}=={
                'Property':['Address'],'Resident':['Visit preference'],'Contractor':['Trade']}
            assert j.state()['guide']['decisions']['dependants/group']=='applied'
            assert j.state()['guide']['current']!='dependants/group'
        elif area=='records':
            turns = [r['status'] for r in requests if r['path']=='/app/setup/guide/turn']
            assert turns == [200], turns
            saved=j.query('select to_jsonb(g) from requirement_groups g where tenant_id=%s',j.tenant,all=True)
            assert len(saved)==1 and saved[0][0]['fields'][0]['label']=='Owner reference'
        elif area=='deposit_resume':
            saved=j.row('invoice_settings',j.tenant)
            assert saved['extras']['deposit_on_confirm'] is False
            assert saved['default_deposit_percent'] is None
            assert saved['show_vat'] is False and saved['payment_terms']==''
            assert j.state()['guide']['decisions']['invoice_settings/default_deposit_percent']=='applied'
        elif area=='knowledge_conflict':
            saved=j.row('invoice_settings',j.tenant)
            assert saved['payment_terms']=='Before work begins'
        else:
            saved=j.row('invoice_settings',j.tenant)
            assert saved['payment_terms']=='After completion' and saved['show_vat'] is False
        (tmp_path/'durable-state.json').write_text(json.dumps(dict(state=j.state(),settings=saved),indent=2),encoding='utf-8')
    finally:
        (tmp_path/'request-trace.json').write_text(json.dumps(requests,indent=2),encoding='utf-8')
        receipts=j.query('select id,channel,started_at,response is null,response->>\'status\' from device_sync_operations where tenant_id=%s order by started_at',j.tenant,all=True)
        (tmp_path/'operation-receipts.json').write_text(json.dumps(receipts,default=str,indent=2),encoding='utf-8')
        (tmp_path/'progress-model-calls.json').write_text(json.dumps(progress_calls,indent=2),encoding='utf-8')
        (tmp_path/'field-model-calls.json').write_text(json.dumps(field_calls,indent=2),encoding='utf-8')
        server.shutdown();server.server_close();worker.join(timeout=5)
        for route in page_routes:app.router.routes.remove(route)
