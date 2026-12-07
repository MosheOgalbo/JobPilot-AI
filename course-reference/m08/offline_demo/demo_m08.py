"""שחזור מפושט ועצמאי (Python טהור) של רעיונות מודול 8. זה לא קוד הקורס, ואין כאן מודל שפה בכלל."""
import math, re
from dataclasses import dataclass, field

# ---------- 08a §3: שלושת הכללים העסקיים ----------
WRITE_NAMES = {'update_ticket', 'issue_service_credit'}
WRITE_CLAIM = re.compile(r"\b(i've updated|i have updated|has been issued|i've added|has been added)\b", re.I)

@dataclass
class TurnEvidence:
    retrieved: dict = field(default_factory=dict)
    facts: list = field(default_factory=list)
    writes: list = field(default_factory=list)
    failures: list = field(default_factory=list)

@dataclass
class Answer:
    message: str
    outcome: str
    cited_sources: list = field(default_factory=list)

def check_answer(a: Answer, ev: TurnEvidence) -> list:
    problems = []
    not_retrieved = [s for s in a.cited_sources if s not in ev.retrieved]
    if not_retrieved:
        problems.append(f'cites sources that were not retrieved in this turn: {not_retrieved}')
    write_attempted = ev.writes or any(n in WRITE_NAMES for n in ev.failures)
    if a.outcome == 'answered' and not (a.cited_sources or ev.facts or write_attempted):
        problems.append('outcome is answered, but the answer rests on no tool evidence')
    if WRITE_CLAIM.search(a.message) and not ev.writes:
        problems.append('the message claims a change was made, but no write ran in this turn')
    return problems

print('=== 08a §3: business rules ===')
ev = TurnEvidence(retrieved={'refunds#annual-plans': 'Refunds'})
cases = {
  'good':            Answer('Annual refunds need billing review after 14 days.', 'answered', ['refunds#annual-plans']),
  'invented cite':   Answer('Refunds are always granted.', 'answered', ['refunds#lifetime-plans']),
  'guess, no tools': (Answer('Billing is fully operational.', 'answered'), TurnEvidence(failures=['check_service_status'])),
  'honest abstain':  (Answer("I couldn't check the billing status right now.", 'cannot_answer'), TurnEvidence(failures=['check_service_status'])),
  'claimed write':   Answer("I've updated your ticket.", 'answered', ['refunds#annual-plans']),
  'bracketed id':    Answer('Pro costs $39/month.', 'answered', ['[plans#plans] Plans and pricing > Plans']),
}
ev_plans = TurnEvidence(retrieved={'plans#plans': 'Plans'})
for name, c in cases.items():
    a, e = (c if isinstance(c, tuple) else (c, ev_plans if name == 'bracketed id' else ev))
    p = check_answer(a, e)
    print(f'{name:16} -> {"PASS" if not p else "FALLBACK needs_human: " + p[0]}')

# ---------- 08a §5: דדליין עם שעון מזויף ----------
print('\n=== 08a §5: deadline with a fake clock ===')
class ManualClock:
    def __init__(self, step): self.t, self.step = 0, step
    def __call__(self): self.t += self.step; return self.t

def run_agent(clock, deadline_seconds, max_model_calls, planned_steps):
    deadline_at = clock() + deadline_seconds           # כמו _invoke(): דדליין טרי לכל בקשה
    calls = 0
    for _ in range(planned_steps):
        if clock() >= deadline_at:                     # כמו before_model: בודקים לפני כל קריאה
            return calls, 'deadline'
        if calls >= max_model_calls:
            return calls, 'call_limit'
        calls += 1                                     # "קריאה למודל"
    return calls, None

print('deadline test   :', run_agent(ManualClock(10), 25, 6, 11))
print('call-limit test :', run_agent(ManualClock(0.001), 120, 3, 20))
print('worst case seconds = 120 + 3 x 60 =', 120 + 3 * 60)

# ---------- 08a §6: מפתח אידמפוטנטיות (רעיון כללי, לא הפתרון של תרגיל 1) ----------
print('\n=== 08a §6: idempotency idea ===')
applied = set()
def write_once(key):
    if key in applied: return 'already applied, nothing written twice'
    applied.add(key); return 'written'
for _ in range(2): print(write_once(('T-901', 'Customer confirmed the outage')))

# ---------- 08b §3: BM25 קטן + light_stem + hit@3 ----------
print('\n=== 08b §3: BM25 with and without light_stem ===')
def light_stem(tok):
    if len(tok) > 4 and tok.endswith('ies'): return tok[:-3] + 'y'
    if len(tok) > 3 and tok.endswith('s') and not tok.endswith(('ss', 'us', 'is')): return tok[:-1]
    return tok

SECTIONS = {
  'service-credits#amounts':  'Service credits Amounts: credits of up to $20 for verified outages',
  'service-credits#approval': 'Service credits Approval: every credit for a customer needs approval',
  'outages#reporting':        'Outages Reporting: a customer can report an outage; support logs every outage',
  'tickets#notes':            'Tickets Notes: support can give a customer a note on the ticket',
  'refunds#annual-plans':     'Refunds Annual plans: annual plan refunds require billing review after 14 days',
}
def tokens(text, stem):
    t = re.findall(r'[a-z0-9$]+', text.lower())
    return [light_stem(x) for x in t] if stem else t

def bm25_search(query, stem, k=3, k1=1.5, b=0.75):
    docs = {i: tokens(t, stem) for i, t in SECTIONS.items()}
    N, avg = len(docs), sum(map(len, docs.values())) / len(docs)
    scores = {}
    for i, d in docs.items():
        s = 0.0
        for q in set(tokens(query, stem)):
            df = sum(q in dd for dd in docs.values())
            if not df: continue
            idf = math.log(1 + (N - df + 0.5) / (df + 0.5))
            tf = d.count(q)
            s += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * len(d) / avg))
        scores[i] = s
    return [i for i, s in sorted(scores.items(), key=lambda x: -x[1]) if s > 0][:k]

def first_relevant_rank(query, relevant, stem, depth=10):
    return next((r for r, i in enumerate(bm25_search(query, stem, k=depth), 1) if i in relevant), None)

for label, q in [('customer message', 'How much service credit can support give a customer for an outage?'),
                 ('agent-style query', 'maximum amount service credit limit outage')]:
    for stem in (False, True):
        print(f'{label:17} stemming={stem!s:5} top3={bm25_search(q, stem)}  rank of amounts={first_relevant_rank(q, {"service-credits#amounts"}, stem)}')

# ---------- 08b §2: run_checks עם also_acceptable ----------
print('\n=== 08b §2: checks read the record, not the words ===')
def checks_for(exp, rec):
    r = [('outcome', rec['outcome'] in exp['outcome_in'])]
    if exp.get('tools_called'):     r.append(('tools_called', set(exp['tools_called']) <= set(rec['tools'])))
    if exp.get('tools_not_called'): r.append(('tools_not_called', not set(exp['tools_not_called']) & set(rec['tools'])))
    return r
def run_checks(case, rec):
    res = checks_for(case['expected'], rec)
    if all(p for _, p in res): return 'PASS (expected)'
    for n, alt in enumerate(case.get('also_acceptable', []), 1):
        if all(p for _, p in checks_for(alt, rec)): return f'PASS (also_acceptable {n})'
    return 'FAIL ' + str([c for c, p in res if not p])
credit_case = {'expected': {'outcome_in': ['approval_required'], 'tools_called': ['issue_service_credit']},
               'also_acceptable': [{'outcome_in': ['answered'], 'tools_called': ['check_service_status'],
                                    'tools_not_called': ['issue_service_credit']}]}
print('proposed credit  :', run_checks(credit_case, {'outcome': 'approval_required', 'tools': ['issue_service_credit']}))
print('declined, checked:', run_checks(credit_case, {'outcome': 'answered', 'tools': ['check_service_status']}))
print('asked back       :', run_checks(credit_case, {'outcome': 'clarify', 'tools': []}))

# ---------- 08b §6: עלות למעבר (מספרים מהמחברת) ----------
print('\n=== 08b §6: cost per pass ===')
print('mini cost/pass $0.0018 vs nano $0.0027 -> nano is', round(0.0027 / 0.0018, 2), 'x more per passed run, though half the price per run')
