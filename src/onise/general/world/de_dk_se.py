"""Germany, Denmark and Sweden: no usable list of sponsoring employers, so only an ad's own offer of visa or permit help counts.

yes  the ad offers visa or work permit help to the person applying (not as part of the job's duties)
no   the ad refuses

The rules are copied as they were from the scripts checked by hand on 23 December 2026 (jobs-test/countries, REPORT-C).
"""
from __future__ import annotations

import html
import re

from onise.general import care, whose
from onise.general.world.base import Verdict
from onise.general.words import TAG
from onise.general.world.names import core, excluded

I=re.I
def text(d):
    s=re.sub(r'<(br|/p|/li|/h\d|/div|/ul)[^>]*>','\n',html.unescape(d or ''),flags=re.I)
    s=TAG.sub(' ',s); return re.sub(r'[ \t\xa0]+',' ',html.unescape(s))
HEALTH2=re.compile(r"\w*(arzt|ärzt\w*|pflege\w*|pflegefach\w*|therapeut\w*|apotheke\w*)|\b(medizinische\w* fachangestellte\w*|mfa|zfa|heilerziehung\w*|hebamme|rettungssanitäter|notfallsanitäter|radiolog\w*|anästhesie\w*|sygeplej\w*|sjuksk\w*|tandlæge|tandläkare|läkare|læge|vårdbiträde|undersköterska|psycholog\w*)\b",I)
JUNK2=re.compile(r"\b(ausbildung|azubi\w*|auszubildende\w*|duales? studium|dual(e|er|en)? stud\w*|praktikum|praktikant\w*|aushilf\w*|befristet\w*|ferienjob|abschlussarbeit|masterarbeit|bachelorarbeit|thesis|werkstudent\w*|working student|student (job|worker|assistant)|initiativbewerbung|unsolicited|scholarships?|stipendi\w*|fellowship|talent (network|pool)|studiejob|studentermedhjælper|studentjobb?|sommarjobb|timanställ\w*|elev|lærling)\b",I)
AGENCY2=re.compile(r"persona service|4eign|globemee|karriere initiative|personal service|hello jobs|^hello$|ferchau|akkodis|lich weltweit|ultra group|trekki|\bclera\b|personaldienst|personalservice|personalvermitt|zeitarbeit|arbeitnehmerüberlassung|personalberatung|bemanning|rekrytering|rekruttering",I)
FLOOR2=re.compile(r"personlig\w* assist\w*|assistent\w* (sökes|till)|\b(helfer\w*|\w*hilfskraft|produktionshelfer|produktionsmitarbeiter\w*|lagermitarbeiter\w*|staplerfahrer\w*|gabelstaplerfahrer\w*|\w*packer\w*|möbelpacker|umzugsmitarbeiter\w*|reinigungskraft\w*|kommissionierer\w*|hausmeister\w*|taxiförare|taxichaufför\w*|köksbiträde|lokalvårdare|butikssäljare|check-?in agent)\b|vikari\w*",I)
def excl(t,co,ats,emp):
    t=t or ''
    if re.search(r'vollzeit|full[- ]?time',t,I): t=re.sub(r'teilzeit|part[- ]?time','',t,flags=I)
    if AGENCY2.search(co or ''): return 'staffing agency'
    x=excluded(t,co,ats,emp)
    if x: return x
    if HEALTH2.search(t) and not care.kind(t): return 'health or care'
    if JUNK2.search(t): return 'intern, part-time or temporary'
    if FLOOR2.search(t): return 'hourly shop-floor'
    return ''
V=r"(\bvisas?\b|\bvisum\w*|work permit|work authori[sz]ation|blue[ -]?card|blaue[n]? karte|immigration|aufenthalts(titel|erlaubnis|genehmigung)|arbeits(erlaubnis|genehmigung|visum)|arbejdstilladelse|opholdstilladelse|arbetstillstånd|uppehållstillstånd)"
H=r"(sponsor\w*|support\w*|assist\w*|help\w*|cover\w*|handle[sd]?\b|handling|take[sn]? care|offer\w*|provide[sd]?\b|providing|facilitat\w*|arrang\w*|pay(s)? for|paid|package|includ\w*|available|guidance|unterstütz\w*|hilf\w*|helfen|behilflich|übernehm\w*|begleit\w*|kümmern|sponsoring|bieten|hjælp\w*|støtte\w*|hjälp\w*|stöd\w*|stötta\w*|sponsr\w*|ordnar)"
OFF=[re.compile(H+r"[^.!?\n]{0,70}"+V,I), re.compile(V+r"[^.!?\n]{0,70}"+H,I), re.compile(r"(visa|visum)[\w-]*[- ]?(sponsor|support|unterstützung|service)",I),
     re.compile(r"relocat\w*[^.!?\n]{0,90}\bvisa|\bvisa[^.!?\n]{0,90}relocat",I), re.compile(r"need (a )?visa:\s*(no problem|we)",I)]
NEG=r"(\bnot\b|\bunable\b|\bcannot\b|can['’]t|won['’]t|don['’]t|doesn['’]t|isn['’]t|aren['’]t|\bno\b|\bwithout\b|\bnor\b|\bnever\b|\bkeine?\b|\bnicht\b|\binte\b|\bikke\b|\bingen\b)"
SP=r"(sponsor\w*|visa support|visa assistance|support\w*[^.!?\n]{0,25}(visa|work permit)|visa-?sponsoring)"
GV=r"(visum\w*|visa\b|visa-\w+|visas\b|aufenthalts\w*|arbeitserlaubnis\w*|arbeitsvis\w*)"
REF=[re.compile(NEG+r"[^.!?\n]{0,60}"+SP,I),
     re.compile(r"(sponsorship|visa|immigration)[^.!?\n]{0,100}\bnot\b[^.!?\n]{0,30}(available|offered|provided|sponsored|possible|supported)",I),
     re.compile(NEG+r"[^.!?\n]{0,60}\b(visa|visum)[^.!?\n]{0,40}(sponsor|support|assist|relocation)",I),
     re.compile(NEG+r"[^.!?\n]{0,140}\brequires? (visa )?sponsorship",I),
     re.compile(r"sponsorship is only (available|offered|possible) (in|within|for)(?![^.!?\n]*german)",I),
     re.compile(GV+r"[^.!?\n]{0,120}\b(nicht|keine?\w?)\b",I), re.compile(r"\b(nicht|keine?[nrms]?)\b[^.!?\n]{0,80}"+GV,I),
     re.compile(r"visa[^.!?\n]{0,60}covered by the (individual|candidate|applicant)|do not require a visa|passport is preferred|nur für bereits|(currently|already) authori[sz]ed to work[^.!?\n]{0,80}(only|full-time basis)",I),
     re.compile(r"(cannot|can not|inte|ikke)\b[^.!?\n]{0,50}(work permits?|arbetstillstånd|arbejdstilladelse|relocation)|inte möjlighet[^.!?\n]{0,60}(arbetstillstånd|sponsr)",I)]
REF+=[re.compile(r"(visa|visum)[ -]?support (is )?(unavailable|not available)|existing (eu )?(work )?visa",I),
     re.compile(r"based on business need|only in certain circumstances|visa arrangements for the taiwan|erbjuder (inte|ingen)\b[^.!?\n]{0,40}(visum|sponsr|arbetstillstånd)|not able to offer[^.!?\n]{0,40}(work permit|relocation or work permit) support",I)]
# Swedish / Danish: an offer needs an offering word next to the permit, not a request to show it
NORDIC=re.compile(r"(arbetstillstånd|uppehållstillstånd|arbejdstilladelse|opholdstilladelse)",I)
NOFFER=re.compile(r"(hjälp\w*|stöd (vid|med|till)|sponsr\w*|sponsor\w*|erbjud\w*|ordnar|hjælp\w*|tilbyde\w*|assist\w*)[^.!?\n]{0,60}(arbetstillstånd|uppehållstillstånd|visum|arbejdstilladelse|opholdstilladelse|immigration)|(arbetstillstånd|visum|arbejdstilladelse|immigration\w*)[^.!?\n]{0,30}(hjälp|hjælp|ordnas|sponsr)",I)
NORDICTXT=re.compile(r"\b(och|att|arbetstillstånd|arbejdstilladelse)\b")
NOTREF=re.compile(r"not only|no matter|not just|if you (do not|don't|are not|aren't)|don['’]t (have|hold|worry)|do not (have|hold) (a |the |an )?(valid )?(visa|work)|no visa (hassle|stress|worries)|not a (problem|barrier|blocker)|no problem|without (any )?(hassle|stress)|nicht nur|kein(e)? (problem|hürde|hindernis)|wenn du (noch )?(kein|nicht)|falls du (noch )?(kein|nicht)",I)
# sentences that describe the job's duties or ask for something, not an offer to the applicant
DUTY=re.compile(r"whether you|experience (in|with|\w+ing)|\bmanagement of\b|\b(owning|overseeing|reviewing)\b|\byou (guide|run|drive|manage|handle|take|ensure|build)\b|erfahrung|kenntnisse|verständnis|responsib|you('ll| will) (be )?(manag|support|handl|coordinat|advis|process|oversee|own|lead)|^\W*support(?! with)\b|^\W*(manage|coordinate|assist|advise|handle|process|oversee|prepare|provide|partner|register)\b|(customers|clients|students|members|travell?ers|guests)\b|bearbeit|sachbearbeit|beratung von|du (unterstützt|betreust)|dazu gehör|fügen .{0,40}bei|angeben\b|bitte .{0,60}(beifügen|einreichen|mitsenden)|(benötig\w*|erforderlich|voraussetzung|you (must|need)|must (have|hold|possess)|required to (have|hold))|also support their|expert for|strong focus|onboarding, visa",I)
FIRST=re.compile(r"\b(we|our|us|wir|unser\w*|vi)\b|relocation (package|support)|visa sponsorship (is )?available|you can count",I)
HRT=re.compile(r"\b(hr|human resources|people|personal\w*|mobility|immigration|recruit\w*|talent|consultant)\b",I)
DEMAND=re.compile(r"(aufenthalts\w*|arbeitserlaubnis|aufenthaltstitel\w*) (für|in) deutschland|(eine |einer )?(gültige[nr]?|bestehende[nr]?) (aufenthalts- (und|oder) )?(eu-)?arbeitserlaubnis|(du brauchst|du hast|du verfügst über) eine arbeitserlaubnis|arbetstillstånd \(PTW\)|arbeitserlaubnisverfahren",I)
CARD=re.compile(r"visa\s*®|\bvisa[- ]?(pre-?paid[- ]?)?(card|karte|debit|credit|kreditkarte|prepaid)\w*|\bvisacard|\b(als|per|mit) visa\b|mastercard[^.\n]{0,10}visa|visa[^.\n]{0,10}mastercard",I)
ELSE=re.compile(r"\bU\.?S\.?\b|united states|san francisco|new york|bay area|london|\bUK\b|netherlands|japan|delhi|österreich|schweiz|taiwan|thai")
HERE={'DE':re.compile(r"german|deutsch|berlin|munich|münchen|europe|\bEU\b",I),'DK':re.compile(r"denmark|danish|danmark|copenhagen|københavn|europe|\bEU\b",I),'SE':re.compile(r"sweden|swedish|sverige|stockholm|göteborg|europe|\bEU\b",I)}
ONLYDE=re.compile(r"(visas? (to|for) germany|for germany only)",I)
# "maybe" said politely is no offer (read 23 December 2026)
POLITE=re.compile(r"may be (able|discussed|possible|considered)|on an individual basis|whenever we can",I)
HEAD=re.compile(r"^\W*[A-Z /&-]+\W*$|(?i:sponsorship\W*:\W*$)")
def judge(d,cc,title,co):
    s=CARD.sub(' card ',text(d))
    if (co or '').startswith('Visa'): s=re.sub(r'Visa\b(?![ -]?(sponsor|support|assist))','Company',s)
    if re.search(r'\boch\b',s) and re.search(r'\batt\b',s): s=re.sub(r'\bvisa\b(?![ -]?(spons|support))','',s,flags=I)
    s=DEMAND.sub(' ',s)
    s=re.sub(r'visa sponsorship\W{0,6}:\W*(?=travel|flexible|shift|government|\n)','',s,flags=I)
    s=re.sub(r'(?=\b(Was wir bieten|Wir bieten|Was bieten|Das bieten))','\n',s)
    s=re.sub(r'(need (a )?visa)\?',r'\1:',s,flags=I)
    # answer boxes: put the label and its answer on one line
    s=re.sub(r'(sponsorship[^\n?:]{0,20}[?:])[\s*/]*\b(yes|no|ja|nein)\b',r'\1 \2\n',s,flags=I)
    if re.search(r'sponsorship[^\n?:]{0,20}[?:] (no|nein)\b',s,I): return [],['answer box: sponsorship No']
    offers=[]; refs=[]
    for x in re.split(r'\n+|\s*[•✅]\s*|(?=Bei uns )|(?<=[.!?])\s+(?=[A-ZÄÖÜÅÆØ*(])|(?<=[a-zäöüß)])- (?!oder\b|und\b)(?=[a-zäöüßA-ZÄÖÜ])',s):
        x=x.strip()
        if not x or not re.search(V+r"|sponsor|relocat",x,I): continue
        if any(r.search(x) for r in REF) and not NOTREF.search(x): refs.append(x); continue
        if HEAD.search(x) or POLITE.search(x) or whose.others(x,title): continue
        if re.search(r"sponsorship[^.!?\n]{0,30}\b(is )?(available|offered|provided)\b|sponsorship[^.!?\n]{0,30}[?:]\s*(yes|ja)\b|(we|we're able to|we are able to|able to|happy to|will|can) sponsor (your |the )?(work )?(visa|permit)",x,I) or any(r.search(x) for r in OFF):
            if ELSE.search(x) and not HERE[cc].search(x): continue
            if cc!='DE' and ONLYDE.search(x): continue
            first=re.search(r"\b(we|wir|vi)\b[^.!?]{0,60}(sponsor|unterstütz|support|offer|provide|help|hilf|hjælp|hjälp)",x,I)
            if DUTY.search(x) and not first and not re.search(r'unterstützung (beim|bei|mit) [^.]{0,40}visum|^\W*support with visa',x,I): continue
            if HRT.search(title or '') and not FIRST.search(x): continue
            if re.search(r'uppvisa|upp ditt|styrka att|undantagen från|giltigt arbetstillstånd|ditt arbetstillstånd|eget svar|valid work permit for denmark|service-support',x,I) and not re.search(r'sponsr|sponsor',x,I): continue
            if re.search(r'eget svar|international assignments',x,I): continue
            if NORDIC.search(x) and not NOFFER.search(x): continue
            if re.search(r'uppvisa|styrka|eget svar|besvara|kallas till intervju|vid intervju',x,I) and not NOFFER.search(x): continue
            m=re.search(V+r"|sponsor",x,I); i=max(0,(m.start() if m else 0)-140); offers.append(('…' if i else '')+x[i:i+300])
    return offers,refs
# hand-reviewed: the job is not in the labelled country, or not an employer offer
NOTHERE=re.compile(r"betterhomes|5R People|^ANYDAY|max weber stiftung|KLETOR|ManTech",I)
LEFT_OUT=re.compile(r'^Ryd Naglar',I)
NOTHERE_T={('TUI AG','Kinderbetreuer')}
GY=re.compile(r"(communication skills?|advanced|fluent|fluency|proficien\w*)\b[^.\n]{0,40}\b(german (and|&) english|english (and|&) german)|deutschkenntnisse|deutsche sprachkenntnisse|(sehr gute|gute|fließende|verhandlungssichere) deutsch|deutsch(kenntnisse)? (auf )?(mind\w* )?[bc][12]|deutsch in wort und schrift|fluen\w*[^.\n]{0,30}\bgerman\b|\bgerman\b[^.\n]{0,20}\b(fluen\w*|proficien\w*|native|c1|c2|b2)\b|(native|proficien\w*|business[- ]level|professional working)[^.\n]{0,30}\bgerman\b|\bgerman\b[^.\n]{0,30}(required|mandatory|is a must)",I)
GN=re.compile(r"(no|without)( any)? german (language )?(skills? )?(is )?(required|needed|necessary)|german[^.\n]{0,40}\b(is )?(not (required|needed|necessary|a requirement)|a plus|a bonus|nice[- ]to[- ]have|optional|beneficial|advantageous)|deutschkenntnisse[^.\n]{0,40}(von vorteil|nicht (erforderlich|notwendig))|you (do not|don't) need (to speak )?german",I)
def german(t,d):
    s=t+'\n'+text(d)
    if GN.search(s): return 'no'
    return 'yes' if GY.search(s) else 'not stated'


def prepare(x, official=None):
    x['official'] = []      # the field is worked out only for a job that is shown: it is the slow part
    why = excl(x['title'], x['company'], x['system'], x['employment'])
    if why:
        return why, False
    if NOTHERE.search(x['company'] or '') or any(x['company'] == a and x['title'].startswith(b) for a, b in NOTHERE_T):
        return 'job not in the country (read by a person)', False
    if LEFT_OUT.search(x['company'] or ''):
        return 'left out after a person read its ads', False
    return '', False


def same(x):
    """One job per employer and title: the same post is often listed once for every city."""
    return core(re.sub(r'ATOSS Aloud GmbH - ', '', x['company'] or '')), re.sub(r'\W+', ' ', x['title'].lower()).strip()


def sort(x, d):
    if d is None or re.search(r'thai national holidays', d, I):
        return Verdict('', 'no offer in the ad')
    offers, refs = judge(d, x['cc'], x['title'], x['company'])
    if refs:
        return Verdict('no', 'says no, or needs existing work rights', refs[0][:200])
    if not offers:
        return Verdict('', 'no offer in the ad')
    needs = german(x['title'], d) if x['cc'] == 'DE' else ''
    return Verdict('yes', 'the ad offers visa or work permit help', max(offers, key=lambda s: ('sponsor' in s.lower(), -len(s)))[:310],
                   note={'yes': 'The ad asks for German', 'no': 'The ad says German is not needed'}.get(needs, ''))
