"""Offline documentation impact accounting. Review receipts are author evidence,
not a claim of human approval, deployment or successful model answers.
"""
from hashlib import sha256
import json
from pathlib import Path
from app import product_inventory, product_guides

ROOT = Path(__file__).resolve().parents[2]
SHARED = ('src/app/product_inventory.py','src/app/product_maintenance.py','src/app/platform_capabilities.py','src/app/product_guides.py',
          'src/app/platform_content.py','src/app/platform_articles.json','src/app/platform_help.py',
          'src/app/platform_public.py','src/app/platform_facts.py','src/app/help_center.py','src/app/platform_kb_content.py',
          'src/app/concierge_routes.py',
          'src/app/main.py','src/app/pages_index.py','src/app/templating.py','src/app/setup_catalogue.py','src/app/setup_rows.py',
          'src/app/people.py','src/app/config.py')
CURRENT_DOCS = {'README.md','docs/product-knowledge.md','docs/verified-behaviours.md'}
# Internal tools need review evidence without becoming public capabilities.
OPERATOR_SOURCES = {'src/app/admin_outreach.py': (
    'tests/test_admin_outreach.py', 'tests/test_admin_outreach_sql.py',
    'docs/operations/founder-outreach.md',
    'db/migrations/20261018_admin_outreach_egress.sql',
    'db/migrations/20261018_admin_outreach_egress_rollback.sql')}
# Bind the separate, invitation-only pilot to its own checks. It has no
# entry in the public capability inventory or routes in the main app.
_WHATSAPP_EVIDENCE = (
    'deploy/whatsapp/build.sh', 'docs/operations/whatsapp-pilot.md',
    'tests/test_whatsapp_isolation.py', 'tests/test_whatsapp_pilot.py',
    'tests/test_whatsapp_calls.py', 'tests/test_whatsapp_live.py',
    'tests/test_whatsapp_crm.py', 'tests/test_whatsapp_crm_database.py',
    'db/migrations/20261216_whatsapp_crm.sql', 'db/migrations/20261216_whatsapp_crm_rollback.sql',
    'tests/test_whatsapp_call_ending.py', 'tests/test_whatsapp_receipts.py',
)
OPERATOR_SOURCES.update(dict.fromkeys((
    'src/app/whatsapp.py', 'src/app/whatsapp_pilot.py',
    'src/app/whatsapp_concierge.py', 'src/app/whatsapp_voice.py',
    'src/app/whatsapp_transcribe.py', 'src/app/whatsapp_calls.py',
    'src/app/whatsapp_call_audio.py', 'src/app/whatsapp_live.py',
    'src/app/whatsapp_crm.py',
    'src/app/whatsapp_call_ending.py', 'src/app/whatsapp_receipts.py',
), _WHATSAPP_EVIDENCE))
# Additional runtime sources associated with feature evidence but excluded from
# the product catalogue so review metadata cannot change its serialized content.
SOURCE_CAPABILITIES = {
    'src/app/notify_prefs.py': 'installable',
    'src/app/deck.py': 'owner.assistant',
    'src/app/debrief.py': 'owner.assistant',
    'src/app/catchup.py': 'owner.assistant',
    'src/app/jobs/morning_debrief.py': 'owner.assistant',
    'src/app/templates/app/_settings_icons.html': 'product.help',
    'src/app/templates/app/_automation.html': 'scheduling',
    'src/app/static/workspace.css': 'product.help',
    'src/app/static/workspace.js': 'scheduling',
    'src/app/booking_confirm.py': 'scheduling',
    'src/app/static/settings.css': 'product.help',
    'src/app/static/settings_directory.js': 'product.help',
    'src/app/portal_data.py': 'portal',
    'src/app/portal_chat.py': 'portal',
    'src/app/portal_self_service.py': 'portal',
    'src/app/static/portal_self_service.js': 'portal',
    'src/app/static/portal_self_service.css': 'portal',
    'src/app/templates/portal.html': 'portal',
    'src/app/product_knowledge.py': 'product.help',
    'scripts/knowledge/seed_tenant_kb.py': 'product.help',
    'tests/test_shared_product_knowledge.py': 'product.help',
    'src/app/static/onboarding_workspace.css': 'product.help',
    'src/app/gmail.py': 'mailboxes',
    'src/app/sms.py': 'extensions',
    'src/app/templates/privacy.html': 'extensions',
    'src/app/billing_routes.py': 'billing',
    'src/app/stripe_webhook.py': 'billing',
    'src/app/journey.py': 'installable',
    'src/app/templates/login.html': 'installable',
    'src/app/templates/pages.html': 'installable',
    'src/app/templates/onboarding/industry.html': 'product.help',
    'docs/operations/launch-schema.md': 'extensions',
    'tests/test_launch_schema.py': 'extensions',
    "src/app/security.py": "installable",
    "src/app/templates/_theme_head.html": "installable",
    "src/app/templates/app/_avatar.html": "people",
    "src/app/templates/app/_conversation_list.html": "email",
    "src/app/templates/app/conversations.html": "email",
    "src/app/templates/app/conversation.html": "email",
    "src/app/templates/app/_thread.html": "email",
    'src/app/crm_routes.py': 'crm',
    'src/app/crm_sequences.py': 'crm',
    'src/app/templates/app/crm_contact.html': 'crm',
    'src/app/templates/app/crm_contacts.html': 'crm',
    'src/app/templates/app/crm_locked.html': 'crm',
    'src/app/templates/app/home.html': 'crm',
    'src/app/static/tour.js': 'crm',
    'src/app/templates/app/invoices.html': 'money',
    'src/app/templates/billing/plans.html': 'billing',
    'src/app/templates/security.html': 'billing',
    'db/migrations/20261210_starter_crm.sql': 'crm',
    'docs/starter-crm-rollout.md': 'crm',
    'tests/test_starter_crm_database.py': 'crm',
    'tests/test_crm_gating.py': 'crm',
    'tests/test_crm_sequences.py': 'crm',
    'tests/test_plan_modules.py': 'billing',
    'src/app/jobs/ready_reminders.py': 'extensions',
    'tests/test_stock_settlement_database.py': 'extensions',
    'db/migrations/20261204_stock_settlement.sql': 'extensions',
    'db/migrations/20261204_stock_settlement_rollback.sql': 'extensions',
    'docs/operations/stock-settlement.md': 'extensions',
    'src/app/admin.py': 'extensions',
    'src/app/shop_routes.py': 'extensions',
    'src/app/jobs/release_stale_reservations.py': 'extensions',
    'src/app/templates/admin/tenant.html': 'extensions',
    'src/app/templates/app/modules.html': 'extensions',
    'src/app/templates/app/shop_home.html': 'extensions',
    'src/app/templates/app/shop_products.html': 'extensions',
    'src/app/templates/app/shop_stock_in.html': 'extensions',
    'src/app/templates/app/shop_transactions.html': 'extensions',
    'tests/test_storefront.py': 'extensions',
    'docs/operations/stock-control.md': 'extensions',
    'src/app/wholesale_standing.py': 'automation.scheduled',
    'src/app/wholesale_routes.py': 'automation.scheduled',
    'src/app/templates/app/wholesale_standing.html': 'automation.scheduled',
    'tests/test_wholesale.py': 'automation.scheduled',
    'src/app/concierge_checks.py': 'owner.assistant',
    'src/app/concierge_responsibilities.py': 'owner.assistant',
    'docs/operations/booking-responsibilities.md': 'owner.assistant',
    'src/app/requirement_evidence.py': 'scheduling',
    'src/app/requirement_mail.py': 'owner.assistant',
    'src/app/jobs/send_appointment_reminders.py': 'scheduling',
    'src/app/static/concierge_status.js': 'owner.assistant',
    'src/app/concierge_work.py': 'owner.assistant',
    'src/app/concierge_coverage.py': 'owner.assistant',
    'docs/operations/concierge-evidence-coverage.md': 'owner.assistant',
    'src/app/concierge_records.py': 'owner.assistant',
    'tests/test_concierge_records.py': 'owner.assistant',
    'docs/operations/record-discovery.md': 'owner.assistant',
    'src/app/concierge_discovery.py': 'owner.assistant',
    'docs/operations/concierge-work-retrieval.md': 'owner.assistant',
    'src/app/guards.py': 'owner.assistant',
    'src/app/telephone_routes.py': 'owner.assistant',
    'src/app/telephone_live_routes.py': 'owner.assistant',
    'src/app/telephone_live.py': 'owner.assistant',
    'src/app/templates/app/_crm_nav.html': 'outreach',
    'docs/operations/internal-tools-and-chat-refresh.md': 'owner.assistant',
    'src/app/setup_field_suggestions.py': 'product.help',
    'src/app/money_policy.py': 'money',
    'src/app/concierge_draft.py': 'email',
    'src/app/concierge_reply.py': 'owner.assistant',
    'src/app/record_edits.py': 'scheduling',
    'src/app/deposits.py': 'money',
    'src/app/invoice_chase.py': 'money',
    'src/app/jobs/check_overdue_invoices.py': 'automation.scheduled',
    'src/app/jobs/check_quote_chases.py': 'automation.scheduled',
    'src/app/jobs/deposit_lifecycle.py': 'automation.scheduled',
    'src/app/jobs/raise_balances.py': 'automation.scheduled',
    'src/app/quote_autodraft.py': 'money',
    'src/app/sms.py': 'mailboxes',
    'src/app/templates/app/money_setup_preferences.html': 'money',
    'src/app/templates/app/money_preference_fields.html': 'money',
    'src/app/templates/app/money_setup_complete.html': 'product.help',
    'src/app/auth.py': 'product.help',
    'src/app/templates/_gmail_gate.html': 'mailboxes',
    'src/app/templates/app/_invoice_preview.html': 'money',
    'src/app/knowledge_collection.py': 'knowledge.review',
    'src/app/knowledge_comparison.py': 'knowledge.review',
    'src/app/voice_completion.py':'product.help',
    'src/app/static/voice_completion.js':'product.help',
    'src/app/static/onboarding_field_guide.js':'product.help',
    'src/app/static/onboarding_story.js':'product.help',
    'src/app/static/onboarding_story.css':'product.help',
    'src/app/templates/onboarding/_story.html':'product.help',
    'src/app/templates/onboarding/voice.html':'product.help',
    'docs/operations/knowledge-voice-review.md':'knowledge.review',
    'src/app/templates/app/crm_fields.html': 'crm',
    'src/app/templates/app/crm_settings.html': 'crm',
    'src/app/templates/oauth_result.html': 'mailboxes',
    'src/app/templates/app/diary.html': 'scheduling',
    'src/app/templates/app/draft_review.html': 'email',
    'src/app/guided_setup.py': 'product.help',
    'src/app/diary_discovery.py': 'product.help',
    'src/app/diary_profile.py': 'product.help',
    'src/app/diary_support.py': 'product.help',
    'src/app/setup_context.py': 'product.help',
    'src/app/setup_inference.py': 'product.help',
    'src/app/setup_wording.py': 'product.help',
    'src/app/setup_draft.py': 'product.help',
    'src/app/guided_setup_routes.py': 'product.help',
    'src/app/static/diary_onboarding.js': 'product.help',
    'src/app/static/guided_setup.js': 'product.help',
    'src/app/static/guided_record_picker.js': 'product.help',
    'src/app/static/guided_progress_picker.js': 'product.help',
    'src/app/static/guided_field_picker.js': 'product.help',
    'src/app/record_field_picker.py': 'product.help',
    'src/app/static/guided_setup.css': 'product.help',
    'src/app/static/proposal_forms.js': 'product.help',
    'src/app/templates/app/guided_setup.html': 'product.help',
    'docs/guided-setup.md': 'product.help',
    'src/app/onboarding_contract.py': 'product.help',
    'src/app/onboarding_state.py': 'product.help',
    'src/app/onboarding_routes.py': 'product.help',
    'src/app/templates/app/crm_setup_choice.html': 'product.help',
    'src/app/templates/app/onboarding_group.html': 'product.help',
    'src/app/static/onboarding_group.css': 'product.help',
    'src/app/templates/onboarding/interview.html': 'product.help',
    'docs/agnostic-onboarding.md': 'product.help',
    'src/app/knowledge_owner_corrections.py': 'knowledge.review',
    'src/app/knowledge_note_edits.py': 'knowledge.review',
    'src/app/knowledge_note_structure.py': 'knowledge.review',
    'src/app/knowledge_sample.py': 'knowledge.review',
    'src/app/templates/onboarding/_sample_enquiry.html': 'knowledge.review',
    'src/app/knowledge_coverage.py': 'knowledge.review',
    'src/app/device_sync.py': 'product.help',
    'src/app/static/device_sync.js': 'product.help',
    'docs/operations/device-sync.md': 'product.help',
    'src/app/db.py': 'owner.assistant',
    'src/app/static/live.js': 'owner.assistant',
    'src/app/events.py': 'owner.assistant',
    'src/app/model_routing.py': 'email',
    'src/app/llm.py': 'billing',
    'src/app/crm_extract.py': 'crm',
    'src/app/voice_learning.py': 'email',
    'src/app/jobs/send_reminders.py': 'scheduling',
    'src/app/booking_policy.py': 'scheduling',
    'src/app/booking_automation.py': 'scheduling',
    'src/app/working.py': 'email',
    'src/app/jobs/nudge_offered_slots.py': 'scheduling',
    'src/app/templates/app/settings.html': 'email',
    'src/app/templates/app/mailbox_settings.html': 'email',
    'src/app/diary_booking.py': 'scheduling',
    'src/app/setup_handoff.py': 'scheduling',
    'src/app/static/concierge_panel.js': 'owner.assistant',
    'src/app/static/concierge_sidebar.js': 'owner.assistant',
    'src/app/static/concierge_discovery.css': 'owner.assistant',
    'src/app/templates/app/_concierge_panel.html': 'owner.assistant',
    'src/app/templates/app/_concierge_history.html': 'owner.assistant',
    'src/app/static/concierge_busy.css': 'product.help',
    'src/app/static/voice-live.js': 'owner.assistant',
    'src/app/static/voice-gptlive.js': 'owner.assistant',
    'src/app/gptlive.py': 'owner.assistant',
    'src/app/templates/app/diary_dependants.html': 'subjects',
    'src/app/requirement_groups.py': 'subjects',
    'src/app/templates/app/invoice_settings.html': 'money',
    # Sign-in for the installed iOS apps (docs/architecture/native-sign-in.md).
    'src/app/auth_routes.py': 'installable',
    'src/app/native_auth.py': 'installable',
    'docs/architecture/native-sign-in.md': 'installable',
    # Layouts outside the catalogue that carry the browser-tab icon (tests/test_tab_icon.py).
    'src/app/templates/admin/base.html': 'installable',
    'src/app/templates/admin/login.html': 'installable',
    'src/app/templates/app/driver.html': 'installable',
    'src/app/templates/partner/home.html': 'installable',
    'src/app/templates/partner/join.html': 'installable',
    'src/app/templates/partner/terms.html': 'installable',
}


def operator_signature(source, root=ROOT):
    files = (source, *OPERATOR_SOURCES[source])
    return sha256(json.dumps({name: (root/name).read_text(encoding='utf-8-sig').replace('\r\n','\n')
                             for name in files}, sort_keys=True).encode()).hexdigest()


def validate_operator_reviews(receipt, root=ROOT):
    records = receipt.get('operator_sources', {})
    errors = []
    if set(records) != set(OPERATOR_SOURCES):
        errors.append('Operator source review coverage changed.')
    for source in OPERATOR_SOURCES:
        record = records.get(source, {})
        if record.get('signature') != operator_signature(source, root):
            errors.append('Stale operator source review: ' + source)
        if len(record.get('reason', '').strip()) < 30:
            errors.append('Explain the operator source disposition: ' + source)
    return errors


def source_files(row, root=ROOT):
    files=set(row['implementation']+row['documentation'])
    files.update(name for name, capability in SOURCE_CAPABILITIES.items()
                 if capability == row.get('id') and (root/name).is_file())
    files.update(p for p in SHARED if (root/p).is_file())
    files.update(p.relative_to(root).as_posix() for p in (root/'src/app').glob('setup_card_*.py'))
    # These templates consume shared values; they must be reviewed when their
    # commercial claims change, including visible text and structured data.
    files.update(p.relative_to(root).as_posix() for p in (root/'src/app/templates').glob('*.html')
                 if any(token in p.read_text(encoding='utf-8') for token in
                        ('product_price','product_value','product_plans','product_commission',
                         'public_capabilities','_product_pricing.html')))
    return sorted(files)


def signature(row, root=ROOT):
    sources={name:sha256((root/name).read_text(encoding='utf-8-sig').replace('\r\n','\n').encode()).hexdigest()
             for name in source_files(row,root)}
    return sha256(json.dumps({'capability':row,'guide':product_guides.GUIDES[row['id']],
                             'sources':sources},sort_keys=True).encode()).hexdigest()


def commercial_surfaces(root=ROOT):
    """Derive affected public URLs from existing routes and shared-value users."""
    import ast
    source=(root/'src/app/main.py').read_text(encoding='utf-8')
    result=set()
    for node in ast.parse(source).body:
        if not isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):continue
        paths=[d.args[0].value for d in node.decorator_list if isinstance(d,ast.Call)
               and isinstance(d.func,ast.Attribute) and d.func.attr=='get' and d.args
               and isinstance(d.args[0],ast.Constant)]
        if not paths:continue
        uses='platform_public.' in (ast.get_source_segment(source,node) or '')
        for call in ast.walk(node):
            if isinstance(call,ast.Call) and isinstance(call.func,ast.Attribute) and call.func.attr=='TemplateResponse':
                for arg in call.args:
                    if not isinstance(arg,ast.Constant) or not isinstance(arg.value,str):continue
                    template=root/'src/app/templates'/arg.value
                    if template.is_file():
                        uses=uses or any(token in template.read_text(encoding='utf-8') for token in
                                         ('product_price','product_value','product_plans','product_commission','public_capabilities','_product_pricing.html'))
        if uses:result.update(p for p in paths if '{' not in p)
    for article in json.loads((root/'src/app/platform_articles.json').read_text(encoding='utf-8')):
        if article['kind']=='help' and any('{{product:' in p for p in article['paragraphs']):
            result.add('/help/'+article['slug'])
    return result


def expected_surfaces(row, root=ROOT):
    surfaces=set(row['documentation']+row['surfaces']+['agent:'+row['id']])
    return surfaces | commercial_surfaces(root) if row['id']=='billing' else surfaces


def validate_receipts(receipt, root=ROOT):
    errors=[]
    if receipt.get('format')!=1:return ['Unsupported product review receipt format.']
    records=receipt.get('capabilities',{})
    expected={r['id'] for r in product_inventory.entries()}
    if set(records)!=expected:errors.append('Capability review coverage changed; add or retire its specific review.')
    for row in product_inventory.entries():
        record=records.get(row['id'],{})
        if row['id'] not in product_guides.GUIDES:
            errors.append('Missing authored guide: '+row['id'])
            continue
        if record.get('signature')!=signature(row,root):errors.append('Stale source review: '+row['id'])
        surfaces=record.get('surfaces',{})
        if set(surfaces)!=expected_surfaces(row,root):errors.append('Missing or obsolete surface review: '+row['id'])
        for name,review in surfaces.items():
            if review.get('disposition') not in {'updated','generated','reviewed_unchanged'} or len(review.get('reason','').strip())<30:
                errors.append('Explain the specific surface disposition: '+row['id']+': '+name)
            evidence=review.get('evidence',[])
            if not evidence or any(not (root/p).resolve().is_relative_to(root.resolve()) or not (root/p).is_file() for p in evidence):
                errors.append('Missing surface review evidence: '+row['id']+': '+name)
    return errors


def check_change(paths, receipt, root=ROOT):
    errors=validate_receipts(receipt,root) + validate_operator_reviews(receipt,root)
    owned={name for row in product_inventory.entries() for name in source_files(row,root)}
    owned.update(SOURCE_CAPABILITIES)
    for name in paths:
        if name.startswith('src/app/') and name.endswith(('.py','.html','.json')) and name not in owned and name not in OPERATOR_SOURCES:
            errors.append('Map changed runtime source to a capability: '+name)
    return errors


def document_inventory(root=ROOT):
    rows=[]
    for path in sorted((root/'docs').rglob('*.md')):
        name=path.relative_to(root).as_posix()
        head=path.read_text(encoding='utf-8-sig')[:1000]
        status=('current' if name in CURRENT_DOCS else 'historical' if '/archive/' in name or head.startswith('> Historical reference.')
                else 'design' if 'SCOPE — DRAFT' in head else 'review_required')
        rows.append({'path':name,'status':status})
    return rows


def report(root=ROOT):
    receipt=json.loads((root/'docs/product-change-reviews.json').read_text(encoding='utf-8'))
    errors=product_inventory.validate(root=root)
    if set(product_guides.GUIDES)!={r['id'] for r in product_inventory.entries()}:
        errors.append('Authored guide coverage differs from the capability inventory.')
    errors.extend(validate_receipts(receipt,root))
    errors.extend(validate_operator_reviews(receipt,root))
    docs=document_inventory(root)
    return {'capabilities':len(product_inventory.entries()),'errors':errors,
            'documents':{status:sum(d['status']==status for d in docs)
                         for status in ('current','historical','design','review_required')}}
