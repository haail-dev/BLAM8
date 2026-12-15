"""Versioned local product articles and an offline-only index refresh contract.

Current runtime help reads this release's bundle. Legacy vector rows cannot
override it. Preparing a refresh never embeds, deletes, activates or writes.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from app import product_inventory, product_guides

FORMAT = 1
SCOPE = 'platform-help'


def digest(value):
    return sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def _launch_articles():
    # Deliberately independent of the historical archive. Only published topics
    # and the guides for the running profile can enter search or a seed export.
    topics = [
        ('what-is-blam8', 'What does BLAM8 do?',
         'BLAM8 helps you take an email enquiry through to a booking. It uses the prices and policies you save, checks your diary and prepares a reply for review. You can see the conversation and booking together.'),
        ('who-is-blam8-for', 'Who is BLAM8 for?',
         'Businesses that handle enquiries and bookings by email. Set up the services, availability and booking requirements that match your business.'),
        ('can-blam8-book-jobs-automatically', 'How does an email become a booking?',
         'When the request has enough detail and your diary is configured, BLAM8 can check availability and hold a suitable slot. It can ask for missing details. A hold is temporary. Check the proposed booking and your requirements before confirming.'),
        ('who-approves-what-the-ai-sends', 'Who decides what gets sent?',
         'Drafts are for review by default. You can edit a reply before sending. Connecting a mailbox does not enable automatic sending. Auto-send requires a separate choice and review rules still apply.'),
        ('does-blam8-work-with-outlook-and-gmail', 'Which inboxes work with BLAM8?',
         'You can connect a Microsoft or Google mailbox. Signing in is separate from giving BLAM8 permission to work with your email.'),
        ('why-is-google-sign-in-invite-only', 'Why might I need a Gmail invite?',
         'Signing in and connecting your customer inbox are separate. If the mailbox step asks for an invitation, enter your invite or request access there. You can also connect Microsoft instead.'),
        ('what-does-blam8-need', 'What Google access does BLAM8 need?',
         'Connecting Gmail asks to read email and send replies. Calendar access is optional. Choose Connect calendar in Diary to let BLAM8 read and update events. A plan change alone does not request more access.'),
        ('what-does-blam8-integrate-with', 'How do I connect a calendar?',
         product_guides.instructions('calendar')),
        ('does-blam8-hallucinate', 'Where do answers come from?',
         'Save your prices, policies and instructions in Knowledge. BLAM8 looks for relevant information when writing a reply. Check the draft against your rules, especially when details are missing or have changed.'),
        ('how-much-does-blam8-cost', 'How much does BLAM8 cost?',
         'Starter is {{product:price.email}}, Pro is {{product:price.starter}} and Pro + Concierge is {{product:price.concierge}} per month. An extra mailbox costs {{product:addon.mailbox}} per month. See Plans and billing for allowances.'),
        ('what-happens-to-my-data', 'How is my email used?',
         'BLAM8 processes email content to prepare replies. Messages can contain personal information. Review the privacy policy for how data is stored, processed and shared.'),
        ('can-staff-use-blam8-without-a-login', 'Can I add someone without a login?',
         product_guides.instructions('people')),
    ]
    return [{'id': 'help.' + slug, 'kind': 'help', 'slug': slug, 'title': title,
             'paragraphs': [answer], 'related': [['Privacy policy', '/privacy']] if slug == 'what-happens-to-my-data' else []}
            for slug, title, answer in topics]


def articles():
    from app.platform_public import resolve_data
    from app.config import settings
    rows = (_launch_articles() if settings.launch_schema else
            json.loads(Path(__file__).with_name('platform_articles.json').read_text(encoding='utf-8')))
    rows = resolve_data(rows)
    rows.extend({'id':'guide.'+r['id'],'kind':'guide','title':r['title'],
                 'paragraphs':[product_guides.instructions(r['id'])],'capability':r['id']}
                for r in product_inventory.runtime_entries())
    public_guides = {'packages':'packages-and-credits','progress':'progress-and-prerequisites',
                     'scheduling':'configure-booking-rules','product.help':'how-product-help-works',
                     'people':'configure-people-permissions'}
    titles={r['id']:r['title'] for r in product_inventory.runtime_entries()}
    rows.extend({'id':'help.'+slug,'kind':'help','title':titles[identity],
                 'paragraphs':[product_guides.instructions(identity)],'slug':slug,
                 'related':[['Capabilities and limitations','/capabilities']]}
                for identity,slug in public_guides.items())
    ids = [r['id'] for r in rows]
    if len(ids)!=len(set(ids)): raise ValueError('Product topic IDs must be unique.')
    if any(not r['paragraphs'] or any(not isinstance(p,str) or not p.strip() for p in r['paragraphs']) for r in rows):
        raise ValueError('Product topics require complete paragraphs.')
    return rows


def seed_sources():
    # Preserve the old named-source API, including its price-free KB contract.
    return {r['title']:'\n\n'.join(r['paragraphs']) for r in articles() if r['kind'] in {'kb','guide'}}


def public_topics():
    return [{'slug':r['slug'],'question':r['title'],'answer':r['paragraphs'],'related':r.get('related',[])}
            for r in articles() if r['kind']=='help']


def bundle(definition_version=None):
    if definition_version is None:
        from app.platform_capabilities import catalogue
        definition_version = catalogue()['definition_version']
    result = {'format':FORMAT,'scope':SCOPE,'definition_version':definition_version,'articles':articles()}
    return {**result,'version':digest(result)}


def manifest(pack):
    raw = {k:v for k,v in pack.items() if k!='version'}
    if pack.get('format')!=FORMAT or pack.get('scope')!=SCOPE or pack.get('version')!=digest(raw):
        raise ValueError('Incomplete or changed product bundle.')
    ids=[a['id'] for a in pack['articles']]
    if len(ids)!=len(set(ids)):raise ValueError('Duplicate product topic IDs.')
    return {'format':FORMAT,'scope':SCOPE,'version':pack['version'],
            'articles':{a['id']:digest(a) for a in pack['articles']}}


def refresh_plan(current=None, desired=None, *, tenant_id):
    from app.db import PLATFORM_TENANT_ID
    if tenant_id!=PLATFORM_TENANT_ID:
        raise ValueError('Product refresh is limited to the reserved platform namespace.')
    desired = bundle() if desired is None else desired
    target = manifest(desired)
    if current is not None and (current.get('scope')!=SCOPE or current.get('format')!=FORMAT
                                or current.get('tenant_id')!=tenant_id or not isinstance(current.get('articles'),dict)):
        raise ValueError('Unmanaged or foreign index requires separate inspection; no cleanup is authorised.')
    old=(current or {}).get('articles',{})
    new=target['articles']
    return {'tenant_id':tenant_id,'scope':SCOPE,'expected_version':(current or {}).get('version'),
        'desired_manifest':{**target,'tenant_id':tenant_id},
        'added':sorted(set(new)-set(old)), 'changed':sorted(k for k in set(new)&set(old) if new[k]!=old[k]),
        'retired':sorted(set(old)-set(new)), 'inspection_required':current is None,
        'publication':'offline-only; no embeddings, database changes or activation performed'}


def verify_complete(pack, receipt):
    """A partial/old receipt never counts as an activated complete version."""
    expected=manifest(pack)
    from app.db import PLATFORM_TENANT_ID
    return receipt.get('tenant_id')==PLATFORM_TENANT_ID and all(
        receipt.get(k)==expected[k] for k in ('format','scope','version','articles'))


def relevant(query, pack, limit=6, *, matches_only=False):
    import re
    terms = set(re.findall(r'[a-z]{3,}', str(query)[:4000].lower()))
    if matches_only:
        terms -= {"and", "are", "about", "can", "could", "does", "for", "from", "have",
                  "how", "our", "please", "the", "this", "that", "what", "with", "you",
                  "your", "would", "will", "should", "their", "thanks", "blam"}
    words = {w[:5] for w in terms}

    # No tenant/user data is a content source. Return whole authored paragraphs.
    def score(article):
        text = (article['title'] + ' ' + ' '.join(article['paragraphs'])).lower()
        return sum(word in text for word in words)
    ranked = sorted(pack['articles'], key=lambda a: (-score(a), a['id']))
    if matches_only:
        ranked = [a for a in ranked if score(a)]
    return deepcopy(ranked[:limit])
