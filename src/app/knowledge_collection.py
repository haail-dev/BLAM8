"""Bounded owner context for collection, never additional website evidence.

Only saved, tenant-scoped facts and review questions enter this projection.
Raw chat, credentials, customer records and suggested settings do not.
"""
import re
from html.parser import HTMLParser
from urllib.parse import unquote, urlparse


def subject_plan(config, review):
    """Bind each intended job to a current company note or an explicit owner answer."""
    from app.knowledge_review import fingerprint

    state = config.get('onboarding_state') or {}
    decisions = (state.get('guide') or {}).get('decisions') or {}
    scope = state.get('knowledge_scope') or {}
    goal_text = str(config.get('goals') or '').strip()
    goals = {g.strip().casefold() for g in goal_text.split(',') if g.strip()}
    targets = {}

    def add(question, search, labels=()):
        targets[question] = (search, labels)

    def selected(gate, goal):
        return decisions.get(gate) == 'needed' if gate in decisions else goal in goals

    diaries = [d for d in (state.get('diaries') or {}).values()
               if d.get('status') == 'confirmed' and d.get('takes_bookings')]
    if selected('choice.diary', 'manage bookings') or ('choice.diary' not in decisions and diaries):
        for diary in diaries or [{}]:
            label = diary.get('label') or 'a booking'
            add(f'What details does a customer need to request {label}?',
                'booking appointments reservations requirements how to book', (label + ' booking details',))
        add('How is a booking time agreed and confirmed?', 'availability booking confirmation scheduling', ('Booking times',))
    money = state.get('money_assistance') or {}
    money_selected = selected('orientation.money', 'follow up quotes') or (
        'orientation.money' not in decisions and money.get('mode') in ('track', 'review'))
    if money_selected and money.get('mode') != 'off':
        documents = set(money.get('documents') or ())
        if money.get('mode') == 'track':
            add('Which document details identify a financial record for tracking?', 'invoice reference tracking records')
        else:
            if 'quotes' in documents or (not documents and 'follow up quotes' in goals):
                add('When and how should an outstanding quote be followed up?', 'quote estimate follow up expiry validity')
            if documents.intersection({'invoices', 'payments'}) or not documents and 'follow up quotes' not in goals:
                add('What payment terms should customers receive?', 'invoices payments deposits terms', ('Invoice payment terms',))
    if decisions.get('choice.records') == 'needed':
        add('What customer details are needed to start the workflow?', 'customer details registration intake getting started')
    explicit_email = re.fullmatch(r'(?:answer|handle|automate) (?:customer )?(?:emails?|enquiries|inquiries|questions) (?:about|on) (.{2,200})',
                                  goal_text, re.IGNORECASE)
    if explicit_email and re.search(r"\b(?:except|exclude|excluding|not|never|without)\b", explicit_email[1], re.IGNORECASE):
        explicit_email = None
    inferred = [s.strip() for s in re.split(r',| and ', explicit_email[1], flags=re.IGNORECASE) if s.strip()] if explicit_email else []
    subjects = scope.get('subjects', inferred)
    for subject in subjects:
        if subject.casefold() not in {q.casefold() for q in targets}:
            add(subject, subject)
    # An unspecified email remit can cover any business subject. Ask once,
    # rather than requiring every catalogue topic or guessing from the industry.
    named_goals = {'manage bookings', 'follow up quotes'}
    needs_subjects = not targets or bool(goals - named_goals)
    clarify = not subjects and needs_subjects and not (targets and scope.get('use_setup_subjects'))
    notes = []
    accepted = {n.get('admitted_source'): n for r in review.get('reviews', [])
                if r['state'] == 'saved'
                for n in r['payload']['entries'] if n.get('admitted_source') and n.get('mailbox_id') is None}
    for source in review.get('sources', []):
        body = (source.get('content') or '').partition('\n\nSource evidence:')[0].strip()
        if source.get('mailbox_id') is not None or not body:
            continue
        name = source['source']
        note = accepted.get(name, {})
        provenance = [p for p in note.get('provenance', []) if isinstance(p, dict)]
        answered = {p['knowledge_subject'] for p in provenance if p.get('knowledge_subject')
                    and p.get('answer_hash') == fingerprint(body)}
        notes.append(dict(id=fingerprint(name, body), label=note.get('label', name), answered=answered,
                          body=body, setup_facts=[p['setup_fact'] for p in provenance if p.get('setup_fact')]))
    notes.sort(key=lambda note: (note['label'].casefold(), note['id']))
    # Only recognise a prior setup answer automatically if its accepted wording
    # and its original fact identity still match. Owners can link other wording.
    bindings = scope.get('evidence', {})
    items = []
    for question, (search, labels) in targets.items():
        key = fingerprint(question.casefold())
        evidence = next((n for n in notes if n['id'] == bindings.get(key)), None)
        if evidence is None:
            evidence = next((n for n in notes if key in n['answered'] or
                             any(fingerprint(label, n['body']) in n['setup_facts'] for label in labels)), None)
        items.append(dict(key=key, question=question, search=search, evidence=evidence['label'] if evidence else ''))
    return dict(items=items, clarify=clarify, subjects=subjects,
                notes=[dict(id=n['id'], label=n['label']) for n in notes],
                token=fingerprint(scope, items, clarify),
                ready=bool(items) and not clarify and all(i['evidence'] for i in items))


def context_notes(notes, budget=4800):
    """Only complete notes fit the setup preview. Search remains independent."""
    from app.knowledge import searchable_text
    selected = []
    for note in notes:
        text = searchable_text(note.get('text') or '')
        if text and len(text) <= budget:
            selected.append({'source': note['source'], 'text': text})
            budget -= len(text)
        if len(selected) == 12:
            break
    return selected


def context_for(config, review, *, from_settings=False):
    from app.knowledge import searchable_text
    facts = []
    omitted = 0
    for label, value in [('Business brief', review.get('brief') or config.get('business_brief')),
                         ('Owner goals', config.get('goals'))]:
        if isinstance(value, str) and value.strip():
            facts.append({'label': label, 'content': value.strip()[:2000]})
    for note in review.get('sources', []):
        # A business-wide capture must not import another mailbox's private facts.
        if note.get('mailbox_id') is None:
            text = searchable_text(note.get('content') or '')
            if len(text) > 2000:
                omitted += 1
                continue
            facts.append({'label': str(note.get('source', 'Saved note'))[:160], 'content': text})
    questions = []
    from app.knowledge_review import topic_view
    explicit = {q.get('question') for row in review.get('reviews', [])
                for q in row.get('payload', {}).get('questions', [])}
    for topic in topic_view(review)['topics']:
        for question in topic['questions']:
            if question['status'] == 'unknown' and question['question'] in explicit:
                questions.append(question['question'][:300])
    # Explicit budgets; these hints never claim that omitted context was examined.
    plan = subject_plan(config, review)
    gaps = [i for i in plan['items'] if not i['evidence']]
    return {**({'include_other_facts': True} if from_settings else {}),
            'priority_subjects': [i['search'] for i in (plan['items'] if from_settings else gaps)],
            'questions_to_answer': {i['key']: i['question'] for i in gaps},
            'saved_context': facts[:12], 'open_questions': list(dict.fromkeys(questions))[:20],
            'omitted_notes': omitted + max(0, len(facts)-12), 'omitted_questions': max(0, len(set(questions))-20)}


def terms(text):
    framing = set('a an the and or of to for we our us you your is are be it its this that with in on at from by as have has will can do does what when where how which'.split())
    return {word for word in re.findall(r'[^\W_]+', text.casefold()) if len(word) > 2 and word not in framing}


class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items, self.href, self.label = [], None, []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.href = dict(attrs).get('href')
            self.label = []

    def handle_data(self, text):
        if self.href is not None:
            self.label.append(text)

    def handle_endtag(self, tag):
        if tag == 'a' and self.href is not None:
            self.items.append((self.href, ' '.join(self.label)))
            self.href = None


def relevance(url, label, context):
    """Rank public links with local hints; no context is sent in HTTP requests."""
    words = terms(unquote(urlparse(url).path) + ' ' + label)
    questions = terms(' '.join(context.get('open_questions', [])))
    known = terms(' '.join(n['label'] + ' ' + n['content'] for n in context.get('saved_context', [])))
    focus = terms(' '.join(context.get('priority_subjects', [])))
    return 10 * len(words & focus) + 3 * len(words & questions) + len(words & known)
