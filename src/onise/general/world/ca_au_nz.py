"""Canada, Australia and New Zealand.

Canada has a public list of employers approved to hire from abroad, with the occupation (positive LMIAs):
likely  the employer was approved for this type of job, and the ad doesn't ask for people who already have the right to work
yes     the ad itself offers sponsorship, and a person has read it
Australia and New Zealand have no list that may be used, so only an ad's own offer counts, again once a person has read it:
the wording rule alone was wrong for about 4 offers in 10, so a new one waits in "maybe" and in to_read.json.

The rules are copied as they were from the scripts checked by hand on 23 December 2026 (jobs-test/countries, REPORT-B).
"""
from __future__ import annotations

import collections
import html
import json
import re

from onise.common import norm_name
from onise.general import care, whose
from onise.general.world.base import Verdict, quote
from onise.general.words import TAG
from onise.general.world.names import aliases, core, excluded, fieldof, key

I=re.I
# title -> (family, the Canadian occupation codes an employer must have been approved for)
F=[(n,re.compile(t,I),re.compile(o)) for n,t,o in [
('security',r"cyber|infosec|information security|(security|soc) (engineer|analyst|architect|consultant|specialist)|penetration test",r"2122[0-3]|2123|2222|20012"),
('data',r"\bdata (scientist|engineer|analyst|architect)|analytics (engineer|analyst|lead|manager)|business intelligence|\bbi (developer|analyst)|database (admin|engineer|developer)|\bdba\b",r"21211|21210|2122|21231|21232|20012"),
('qa',r"\b(qa|sdet)\b|(software|automation) test|test automation|software quality",r"22222|2123"),
('software',r"software|\bdeveloper\b(?!.*(business|real estate|property|land))|\bprogrammer|full.?stack|back.?end|front.?end|dev ?ops|site reliability|\bsre\b|(platform|cloud|web|mobile|ios|android|machine learning|ml|ai|firmware|embedded|kubernetes|infrastructure|integration|game|gameplay|engine|graphics|tools) (engineer|developer|programmer)|(java|python|\.net|c\+\+|golang|react|php|ruby) (engineer|developer)|engineer, (software|backend|frontend|platform)|machine learning|applied scientist|research engineer",r"2123|21211|21311|20012"),
('it systems',r"systems? (analyst|administrator|engineer)|solutions? (architect|engineer|consultant)|enterprise architect|\b(sap|erp|crm|salesforce|servicenow|workday|oracle|dynamics) |network (engineer|architect|administrator|analyst|specialist|technician)|\bit (support|analyst|manager|specialist|technician|consultant|lead|director|project|business)|technical support (engineer|specialist|analyst)|support engineer|help ?desk|business (systems )?analyst|implementation (consultant|specialist|engineer)|data cent(er|re) (engineer|technician)",r"2122|2123|2222|20012|21311"),
('architect (building)',r"(architectural|architect\b.*(licensed|project|intern)|(project|design|registered) architect\b)",r"21200|21201|22210"),
('civil engineering',r"(civil|structural|geotechnical|bridge|transportation|traffic|municipal|highway|water resources|wastewater|hydrotechnical) .{0,20}(engineer|designer|technologist)",r"21300|22300|2002|2001|22212"),
('electrical engineering',r"(electrical|electronics?|hardware|power systems?|protection|controls?|instrumentation|rf|fpga|asic|silicon|analog|pcb) .{0,20}(engineer|designer|technologist|technician)",r"21310|21311|22310|20010|22312"),
('mechanical engineering',r"(mechanical|hvac|piping|thermal|mechatronics|robotics) .{0,20}(engineer|designer|technologist|technician)",r"21301|22301|20010"),
('process and manufacturing engineering',r"(process|chemical|manufacturing|industrial|production|quality|continuous improvement|metallurg\w*) (engineer|technologist)",r"21320|21321|21322|22100|22302|20010|21301"),
('other engineering',r"(mining|geological|petroleum|environmental|aerospace|avionics|materials|project|design|field|reliability|commissioning|automation|validation|systems) engineer|engineering manager",r"213[0-9]{2}|2230|2231|20010"),
('drafting and survey',r"draft(er|sperson|ing)|\bcad (designer|technician)|bim (coordinator|technician|manager|modeller|modeler)|survey(or| technician| technologist)",r"2221|21203|22212|22213"),
('accounting',r"accountant|accounting|auditor|audit (senior|manager|associate)|controller|finance (manager|director|lead)|bookkeep|tax (manager|accountant|analyst|senior|specialist)",r"10010|11100|11101|12200|12011|13102"),
('finance analysis',r"(financial|finance|investment|credit|risk|equity|pricing) analyst|actuar|quantitative|\bquant\b|portfolio manager|underwriter",r"11101|11100|10010|21210|11109|12201|12202"),
('marketing and communications',r"marketing (manager|specialist|director|lead|strategist|analyst|coordinator)|\bseo\b|communications (manager|specialist|officer|advisor)|public relations|social media (manager|specialist|strategist)|content (strategist|marketer|manager)|brand manager|media (buyer|planner)",r"10022|11202"),
('hr',r"human resources|\bhr (manager|business partner|generalist|advisor|specialist)|recruiter|talent acquisition|people (partner|operations)",r"10011|11200|12101"),
('product and project',r"product manager|(project|program(me)?) manager|scrum master|product owner",r"20012|21221|21222|70010|11201|10022|20010"),
('consulting',r"(management|strategy|business|transformation) consultant",r"11201|21221"),
('tech sales',r"account (executive|manager)|business development|sales (engineer|manager|director)|customer success manager",r"60010|62100|41402|10022|00014"),
('design',r"(graphic|ux|ui|product|web|visual|interaction|motion|industrial|interior) designer|ux researcher|illustrator",r"5212|2123[34]|22211|53111"),
('media and games',r"animator|\bvfx\b|compositor|(3d|environment|character|concept|lighting|technical|fx) artist|video (editor|producer)|game designer|level designer|technical writer|rigger|layout artist",r"5212|5112|5211|21232|53111|51120"),
('teaching',r"professor|lecturer|\bteacher\b|faculty",r"41200|41201|41220|41221"),
('law',r"\blawyer|solicitor|legal counsel|\bcounsel\b|paralegal",r"41101|42200|10010"),
('science',r"\bscientist\b|chemist\b|biologist|geologist|geophysicist|research (associate|fellow)|postdoc",r"2110|2111|2112|21120|41201|41200|22110"),
('construction',r"construction (manager|project|superintendent|coordinator|engineer)|site (manager|superintendent|supervisor)|superintendent|estimator|quantity surveyor|project coordinator",r"70010|70011|72014|22303|22301|22302|22300|72020"),
('trades',r"electrician",r"72200|72201|72203"),('trades',r"welder",r"72106"),('trades',r"millwright",r"72400"),('trades',r"machinist",r"72100|72101"),
('trades',r"(automotive|diesel|heavy.?duty|truck|aircraft|heavy equipment) (service )?(technician|mechanic)",r"72401|72404|72410|72411"),('trades',r"carpenter|cabinet ?maker",r"72310|72311"),('trades',r"plumber|pipefitter",r"72300|72301"),
('driving',r"truck driver|class 1 driver|long haul",r"73300"),('chef',r"\b(sous |head |executive )?chef\b",r"62200|63200"),
]]
CARE_NOC={'29-1123':'31202','29-1122':'31203','29-1127':'31112','29-1126':'32103'}     # every dentist is 31110
def family(t):
    k,codes=care.look(t)
    if k: return k,re.compile('|'.join(CARE_NOC.get(c,'31110') for c in codes))
    for n,rx,o in F:
        if rx.search(t): return n,o
    return None,None
EXTRA_H=re.compile(r"\b(health ?care|medical|clinical|patient|veterinar\w*|social worker|disability|aged care|massage|embalm|esthetic|aesthetic\w*)\b",I)
EXTRA_X=re.compile(r"\b(on[- ]call|relief|locum|co[- ]?op|graduate program|vacationer|temps? plein ou partiel|temporaire|stage|stagiaire|temps partiel|emploi étudiant|saisonnier|general laborer)\b",I)
STAFF_B=re.compile(r"lancesoft|bevertec|insight global|procom|s\.i\. systems|akkodis|experis|solution sft|astra north|aston carter|actalent",I)
PT=re.compile(r"\bPT\b|\(\d+[- ]hour\)|\bsessional\b|charg[ée] de cours|\b(back of house|line cook|prep cook|cook)\b",I)
def drop(title,company,ats,emp):
    if PT.search(title or ""): return "intern, part-time or temporary"
    if STAFF_B.search(company or ""): return "staffing agency"
    r=excluded(title,company,ats,emp or '')
    if r: return r
    if EXTRA_H.search(title or '') and not care.kind(title): return 'health or care'
    if EXTRA_X.search(title or ''): return 'intern, part-time or temporary'
    return ''
F+=[(n,re.compile(t,I),re.compile(o)) for n,t,o in [
('software',r"d[ée]veloppeu|programmeu|ing[ée]nieur.{0,20}logiciel",r"2123|21211|21311|20012"),
('data',r"analyste.{0,15}donn[ée]es|scientifique.{0,10}donn[ée]es",r"21211|2122|21231|21232"),
('it systems',r"analyste.{0,20}(syst[èe]mes|affaires|TI\b|informatique)|architecte.{0,20}(solution|logiciel|cloud|infonuagique)|technicien.{0,20}(informatique|r[ée]seau|TI\b)|administrateur.{0,10}(syst[èe]me|r[ée]seau)",r"2122|2123|2222|20012|21311"),
('civil engineering',r"ing[ée]nieur.{0,30}(civil|structur|g[ée]otechni|transport|municipal|b[âa]timent)",r"21300|22300|20010"),
('mechanical engineering',r"(ing[ée]nieur|technicien|concepteur).{0,30}m[ée]canique",r"21301|22301|20010"),
('electrical engineering',r"(ing[ée]nieur|technicien|concepteur).{0,30}([ée]lectri|[ée]lectroni|automatisation)",r"21310|21311|22310|20010"),
('other engineering',r"^ing[ée]nieur|charg[ée].{0,6} d.ing[ée]nierie",r"213[0-9]{2}|20010"),
('drafting and survey',r"dessinateur|arpenteur",r"2221|22212|22213|21203"),
('accounting',r"comptab|v[ée]rificat",r"10010|11100|12200|12011|13102"),
('product and project',r"(charg[ée]|gestionnaire|directeur|directrice|chef).{0,8}(\(e\) )?de projet",r"20012|21221|21222|70010|11201|10022|20010"),
('hr',r"ressources humaines|recruteu|acquisition de talents",r"10011|11200|12101"),
('trades',r"m[ée]canicien.{0,30}(lourd|camion|automobile|v[ée]hicule)|(heavy.?duty|heavy equipment|motor vehicle|truck|transport|trailer).{0,30}mechanic",r"72401|72410|72411"),
('trades',r"roofer",r"73110"),('trades',r"drywall",r"73102"),('trades',r"concrete finisher",r"73100"),('trades',r"insulator",r"72321"),('trades',r"\bpainter\b|peintre",r"73112"),
('trades',r"[ée]lectricien",r"72200|72201"),('trades',r"soudeu",r"72106"),
('admin',r"administrative (assistant|officer|coordinator)|office (manager|administrator)|adjoint.{0,6} administrati|executive assistant",r"13100|13110|13111|13101|12100|12010|10019"),
]]
def text(d):
    t=html.unescape(html.unescape(d or ''))
    t=re.sub(r'(?i)</?(p|br|li|div|h\d|ul|ol|tr)\b[^>]*>','\n',t); t=TAG.sub(' ',t)
    t=t.replace('\\n','\n').replace('**','').replace('\xa0',' ').replace('’',"'")
    return re.sub(r'[ \t]+',' ',t)
def sents(t): return [s.strip() for s in re.split(r'\n|(?<=[.!?;])\s+(?=[A-Z0-9•\-*(À-Ö])',t) if s.strip()]
CTRY=r"(canada|australia|new zealand|aotearoa|the country|this country|nz\b)"
NOSP=re.compile(r"\b(no|not|unable|cannot|can't|won't|will not|don't|doesn't|does not|do not|is not|are not|not able|not in a position|not currently|unfortunately)\b[^.]{0,70}\bsponsor(?!(s|ed|ing)? (local|community|event|team|the ))(ship)?|\bsponsorship\b[^.]{0,50}\b(not (be )?(available|offered|provided|possible|considered|supported)|unavailable)|without (the )?(need|requirement) (for|of) [^.]{0,40}sponsor|without [^.]{0,30}(visa |employer |immigration )sponsorship|sponsorship[^.?]{0,40}(\?|:)\s*no\b|\bno (visa|sponsorship)|(LMIA|work permits?)[^.]{0,30}(not (be )?(available|offered|provided|supported))|(do|does|will|can)( not|n't)[^.]{0,40}(support|provide|offer)[^.]{0,30}(LMIA|visa|work permit)|(pas|aucun)[^.]{0,40}(parrainage|EIMT|permis de travail)",I)
RIGHTS=re.compile(r"(must|required|requires|requirement|need(s|ed)? to|should|only (applicants|candidates|those)|applicants? (are|who)|open (only )?to)[^.]{0,80}\b(eligib\w*|authori[sz]\w*|entitle\w*|permitted|permission|legal\w*|right|rights)\b[^.]{0,40}\b(to )?(work|live)\b"
 r"|(must|required to|need to)[^.]{0,60}\b(citizen\w*|permanent residen\w*|PR status|work rights|working rights|work (permit|visa))"
 r"|\b(have|hold|holding|possess\w*|with)\b[^.]{0,30}\b(full|unrestricted|valid|existing|current|permanent|appropriate|legal)\b[^.]{0,30}\b(work(ing)? rights|rights? to (live and )?work|work (permit|visa|authori[sz]ation)|eligibility to work)"
 r"|(citizens?(hip)?|permanent residents?) (only|is required|required|is essential|are eligible)"
 r"|\b(legally )?(eligible|authori[sz]ed|entitled) to work in "+CTRY+
 r"|(eligibility|authori[sz]ation|right|rights) to work in [^.]{0,30}(is )?(required|essential|mandatory|a must)"
 r"|(australian|canadian|new zealand|nz) citizen(ship)? (required|is required|is a (requirement|condition))|\b(NV1|NV2|baseline) (security )?clearance|obtain[^.]{0,40}(baseline|NV1|negative vetting)"
 r"|(autoris|admissib|l[ée]galement)[^.]{0,40}travailler au canada|droit de travailler au canada",I)
OFFER=re.compile(r"(visa|employer|immigration|work permit) sponsorship (is |may be |can be |will be )?(available|offered|provided|possible|considered|supported|on offer|for)|sponsorship (is )?(available|offered|provided|on offer)\b[^.]{0,60}|sponsorship[^.?:]{0,30}[?:]\s*(yes|available)\b"
 r"|\b(we|the company|company|employer)\b[^.]{0,40}\b(offer|offers|provide|provides|support|supports|sponsor|sponsors|assist with|can assist|will assist|happy to sponsor|open to sponsor\w*)\b[^.]{0,60}\b(visas?|sponsorship|work permit|LMIA|482|AEWV|immigration)\b"
 r"|\b(open to|able to|willing to|happy to|can|will) sponsor\w*\b[^.]{0,60}(visa|candidate|applicant|482|right (person|candidate)|international|overseas)?"
 r"|(visa|482|AEWV|work permit|immigration|LMIA)[^.]{0,30}(sponsorship|support|assistance)\b[^.]{0,30}(available|offered|provided|for (the |an? )?(right|suitable|successful|eligible|exceptional)|on offer)?"
 r"|(sponsorship|sponsor) (for |of )?(the |an? )?(right|suitable|successful|eligible|exceptional) (candidate|applicant|person)"
 r"|\bLMIA\b[^.]{0,30}(available|approved|support|provided|offered|assistance)|(assistance|support|help) (with|for) (your )?(visa|work permit|immigration|LMIA)"
 r"|accredited employer[^.]{0,80}(visa|AEWV|overseas|international|support)|(AEWV|accredited employer work visa)[^.]{0,60}(support|available|welcome|consider)",I)
BENIGN=re.compile(r"event sponsor|sponsor(ship)?s? (of )?(local|community|events?|teams?|sports?)|(clearance) sponsorship|sponsorship (sales|manager|revenue|opportunit|package|activation|deals?)|executive sponsor|project sponsor|travel visa|business visa",I)
def judge(d):
    t=text(d); ref=[]; off=[]; rights=[]
    for s in sents(t):
        if BENIGN.search(s) and not re.search(r'visa sponsorship|work permit|LMIA',s,I): continue
        m=NOSP.search(s)
        if m: ref.append(s[:300]); continue
        if RIGHTS.search(s) and not s.endswith('?'): rights.append(s[:300])
        if OFFER.search(s) and not s.endswith('?'): off.append(s)
    # answer boxes split across lines
    if re.search(r'sponsorship[^\n?:]{0,60}[?:]\s*\n?\s*no\b',t,I): ref.append('sponsorship answer box: No')
    box=re.search(r'[^\n.?:]{0,60}sponsorship[^\n?:]{0,60}[?:]\s*\n?\s*yes\b',t,I)
    if box and not ref: off.append(re.sub(r'\s+',' ',box[0]).strip())
    return t,ref,rights,off
PLACE={
'CA':r"canada|\b(ontario|quebec|québec|british columbia|alberta|manitoba|saskatchewan|nova scotia|new brunswick|newfoundland|prince edward|yukon|nunavut|northwest territories)\b|\b(ON|QC|BC|AB|MB|SK|NS|NB|NL|PE|NT|YT|NU)\b|toronto|montr[ée]al|vancouver|calgary|ottawa|edmonton|winnipeg|mississauga|halifax|waterloo|kitchener|victoria|markham|brampton|laval|longueuil|burnaby|richmond hill|saskatoon|regina|hamilton|\bCAN\b|\bca$",
'AU':r"australia|\bAUS?\b|\b(NSW|VIC|QLD|WA|SA|ACT|TAS|NT)\b|new south wales|queensland|victoria|tasmania|sydney|melbourne|brisbane|perth|adelaide|canberra|darwin|hobart|gold coast|newcastle|geelong|parramatta",
'NZ':r"new zealand|\bNZL?\b|auckland|wellington|christchurch|hamilton|tauranga|dunedin|queenstown|waikato|canterbury|otago|nelson|napier|palmerston|rotorua|manukau"}
USA=re.compile(r"united states|\bUSA\b|\bU\.S\.|San (Francisco|Jose|Diego|Mateo)|Los Angeles|Palo Alto|Mountain View|Sunnyvale|Santa (Clara|Monica)|Irvine|Sacramento|California",0)
def incountry(cc,loc,region):
    s=(loc or '')+' | '+(region or '')
    hit=re.search(PLACE[cc],s,0 if False else I) if cc!='CA' else (re.search(PLACE['CA'].split(r'|\b(ON')[0],s,I) or re.search(r'\b(ON|QC|BC|AB|MB|SK|NS|NB|NL|PE|NT|YT|NU)\b',s) or re.search('toronto'+PLACE['CA'].split('toronto')[1],s,I))
    if not hit: return False
    if cc=='CA' and USA.search(s) and not re.search(r'canada',s,I): return False
    return True
NOSP2=re.compile(r"not (generally )?eligible for[^.]{0,30}(visa|immigration|employer)?[ -]?sponsor|(does|do) not have an? (positive )?(labour market impact|LMIA)|without (a |an )?LMIA support",I)
CLEAR=re.compile(r"(secret|top[- ]secret|NATO|NV1|NV2)[- ]?(level )?(security )?(clearance|cleared)|\bsecret[- ]cleared|controlled goods|(must|require)[^.]{0,60}(canadian|australian|new zealand) citizen",I)
_j=judge
def judge(d):
    t,ref,rights,off=_j(d)
    ref=ref+[s[:300] for s in sents(t) if NOSP2.search(s)]
    if CLEAR.search(t): ref.append('needs citizen-only clearance')
    return t,ref,rights,off
NOSP3=re.compile(r"not (be )?(offering|providing) (visa|immigration|work permit|sponsorship)|unable to (provide|offer) (immigration|visa|work permit)|not eligible for[^.]{0,40}(immigration|visa)|immigration sponsorship is not",I)
_j3=judge
def judge(d):
    t,ref,rights,off=_j3(d)
    return t,ref+[s[:300] for s in sents(t) if NOSP3.search(s)],rights,off
NOSP4=re.compile(r"cannot accept[^.]{0,120}sponsor|(visa|sponsor)[^.]{0,30}(support|sponsorship)? (is )?not (currently )?available|unlikely that we will be able to support a visa",I)
_j4=judge
def judge(d):
    t,ref,rights,off=_j4(d)
    return t,ref+[s[:300] for s in sents(t) if NOSP4.search(s)],rights,off

NOSP5=re.compile(r"years? (of )?(continuous |consecutive )?(canad(a|ian) residen|residen\w+ in (canada|australia|new zealand))",I)
_j5=judge
def judge(d):
    t,ref,rights,off=_j5(d)
    return t,ref+[s[:300] for s in sents(t) if NOSP5.search(s)],rights,off

# from reading what the first full runs queued (23 December 2026): refusals the rules missed, and "maybe" said politely, which is no offer
NOSP6=re.compile(r"\bno (LMIA|labour market impact assessment)|(does|do|did) not (possess|hold|provide|offer|have)[^.]{0,30}(LMIA|labour market impact)|not able to (assist|help|support)[^.]{0,50}(work permit|visa|immigration)",I)
POLITE=re.compile(r"not (automatic|guaranteed)|(support|sponsorship|assistance|visa|permit)s?\b[^.]{0,40}\bmay ?be (available|offered|considered|provided|possible)|case[- ]by[- ]case|on an individual basis|where possible|possibility of|\bmay (support|consider|offer|sponsor)|for US[- ]based roles|San Francisco|(HR|human resources|people|employee) (duties|operations)",I)
_j6=judge
def judge(d):
    t,ref,rights,off=_j6(d)
    return t,ref+[s[:300] for s in sents(t) if NOSP6.search(s)],rights,[s for s in off if not POLITE.search(s)]

TH={'AB':37.5,'BC':38.4,'MB':31.33,'NB':31.73,'NL':33.6,'NS':31.96,'ON':36.92,'PE':31.2,'QC':36.0,'SK':34.62,'YT':45.6,'NT':48,'NU':45}
def hourly(a):
    hi=a.get('salary_max') or a.get('salary_min'); p=(a.get('salary_period') or '').lower()
    if not hi: return None
    if 'hour' in p: return hi
    if 'year' in p or 'annu' in p or hi>15000: return hi/2080 if hi>15000 else None
    return None
def underpaid(cc,a):
    h=hourly(a)
    if h is None or h<10: return False
    if cc=='AU' and (a.get('salary_currency') or 'AUD')=='AUD': return h*2080<79423 and h*1976<79423
    if cc=='CA' and (a.get('salary_currency') or 'CAD')=='CAD':
        pv=a.get('prov') or []
        return len(pv)==1 and h<TH[pv[0]]
    return False
HAND={'RBC':['Royal Bank of Canada'],'Desjardins':['Fédération des caisses Desjardins du Québec','Groupe Technologies Desjardins inc.'],
'Stantec':['Stantec Consulting Ltd.'],'WSP':['WSP Canada Inc.'],'Amazon':['Amazon Canada Fulfillment Services, ULC','Amazon Development Centre Canada ULC','Amazon Web Services Canada, Inc.'],
'BDO':['BDO Canada LLP'],'uOttawa':['University of Ottawa'],'University of British Columbia':['University of British Columbia, Faculty Relations'],
'MDA Space':['MDA'],'Airbus':['Société en commandite Airbus Canada','Airbus Atlantique Canada Inc.'],'Ubisoft':['Ubisoft Divertissements Inc.'],'EXP':['EXP Services Inc.']}
WAITING = 'the ad seems to offer sponsorship; a person should read it first'
FIELDS = {'security':'tech','data':'tech','qa':'tech','software':'tech','it systems':'tech','accounting':'finance','finance analysis':'finance',
          'marketing and communications':'sales and marketing','tech sales':'sales and marketing','hr':'business','product and project':'business',
          'consulting':'business','admin':'business','design':'design and media','media and games':'design and media','trades':'trades and manual',
          'driving':'transport','chef':'hospitality','teaching':'teaching','law':'law','science':'science','construction':'construction'}
PROVINCES = {'Newfoundland and Labrador':'NL','Prince Edward Island':'PE','Nova Scotia':'NS','New Brunswick':'NB','Quebec':'QC','Québec':'QC','Ontario':'ON',
             'Manitoba':'MB','Saskatchewan':'SK','Alberta':'AB','British Columbia':'BC','Yukon':'YT','Northwest Territories':'NT','Nunavut':'NU'}


class Official:
    """Canada's list. official(company) -> the entries (name, occupations) it is listed under, or None."""

    def __init__(self, rows, period='', reject=()):
        self.reject, self.period, self.memo = set(reject), period, {}
        self.full, self.short, self.whole, by_name = collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(list), {}
        for name, detail in rows:
            e = {'name': name, 'noc': json.loads(detail)['noc']}
            by_name[name] = e
            self.whole[norm_name(name)].append(e)
            for a in aliases(name):
                if key(a):
                    self.full[key(a)].append(e)
                if core(a):
                    self.short[core(a)].append(e)
        self.hand = {k: [by_name[n] for n in v if n in by_name] for k, v in HAND.items()}

    def __call__(self, company):
        if company not in self.memo:
            self.memo[company] = self._find(company or '')
        return self.memo[company]

    def _find(self, company):
        if company in self.reject:
            return None
        if self.hand.get(company):
            return self.hand[company]
        if not core(company):   # only generic words left ("DAC Group" = "PLC Group"): demand the full name
            return self.whole.get(norm_name(company))
        k = core(company)
        return self.full.get(key(company)) or (self.short.get(k) if len(k) >= 4 else None)


def provinces(x):
    s = (x['location'] or '')+' , '+(x['region'] or '')
    return sorted({v for k, v in PROVINCES.items() if re.search(r'\b'+k+r'\b', s, I)} | set(re.findall(r'\b(NL|PE|NS|NB|QC|ON|MB|SK|AB|BC|YT|NT|NU)\b', s)))


def prepare(x, official):
    """Fills in the ad's list entries, field and approved occupations. Returns (why it is left out, should its text be read)."""
    why = drop(x['title'], x['company'], x['system'], x['employment'])
    if why:
        return why, False
    name, codes = family(x['title'])
    x['field'] = fieldof(x['title'])[0]
    if x['field'] == 'other':
        x['field'] = FIELDS.get(name, 'engineering' if name else 'other')
    x['skilled'] = x['field'] != 'other'
    entries = (official(x['company']) if official else None) or []
    x['official'] = [e['name'] for e in entries]
    x['noc'] = sorted({n for e in entries for n in e['noc'] if codes and codes.match(n[:5])})
    x['prov'] = provinces(x)
    return '', bool(x['noc'])


def same(x):
    return (x['official'] or [x['company'] or ''])[0].lower(), x['title'].lower().strip(), (x['location'] or '').lower()


def sort(x, d, read=None):
    """`read` is a person's decision on this ad's offer: True, False, or None when nobody has read it."""
    cc, listed = x['cc'], bool(x['noc'])
    if d is None and listed:
        return Verdict('maybe', 'ad text could not be read')
    if d is None:
        return Verdict('maybe', 'approved to hire from abroad, but not for this type of job') if x['official'] else Verdict('', 'not on an official list, and no offer in the ad')
    t,ref,rights,off=judge(d)
    off=[s for s in off if not whose.others(s, x['title'])]
    if ref:
        return Verdict('no', 'says no, or needs existing work rights', ref[0][:200])
    if rights and not off:
        return Verdict('no', 'says no, or needs existing work rights', rights[0][:200])
    if not listed and not off:
        return Verdict('maybe', 'approved to hire from abroad, but not for this type of job') if x['official'] else Verdict('', 'not on an official list, and no offer in the ad')
    if not listed and not x['skilled']:
        return Verdict('', 'title not a skilled job we recognise')
    if not incountry(cc,x['location'],x['region']):
        return Verdict('', 'location not confirmed in the country')
    if underpaid(cc,x) and (cc=='AU' or not off):
        return Verdict('', 'stated pay below the visa rate')
    if off and read:
        return Verdict('yes', 'the ad offers sponsorship', quote(off[0]))
    if listed:
        return Verdict('likely', 'official list and occupation', waiting=bool(off and read is None), offer=quote(off[0]) if off else '')
    if read is False:
        return Verdict('', 'read by a person: not a real offer')
    return Verdict('maybe', WAITING, quote(off[0]), waiting=True, offer=quote(off[0]))


def evidence(x, v, official):
    return f'The Canadian government approved this employer to hire from abroad for this type of job ({official.period})', 'The ad itself does not promise sponsorship'
