"""Rules every country outside the US shares: employer names, the field and occupation of a title, and the ads left out.

Copied as they were from the scripts whose results were checked by hand on 23 December 2026 (jobs-test/countries).
Change a rule only with a test for the ad that made you change it.
"""
from __future__ import annotations

import re

from onise.common import norm_name
from onise.general import care, words

I=re.I
NO=re.compile(r"\b(assistants?|apprentic\w*|trainees?|interns?|internships?|placements?|technicians?|volunt\w*|supply|cover|tutors?|swim\w*|dance|yoga|pilates|gym\w*|fitness|music|instructors?|driv\w*|administrators?|coordinators?|co-ordinators?|sales|recruit\w*|support engineer|field|service engineer|maintenance|gas|smart meter|shift|multi.?skilled|install\w*|lift|hvac|refrigeration|heating|plumb\w*|boiler|cable|fibre|telecoms?|wind turbine|vehicle|workshop|mobile engineer|on.?call|cleaning|clerk|payable|receivable|payroll|bookkeep\w*|credit control\w*|teaching students?|student|initial teacher|teacher training|exam\w*|mentor|ambassador|estimator|buyer|planner|graduate scheme|summer)\b",I)
R=[('teaching','2316',r"\b(sen|send|semh|special (needs|school|educational)|autism|alternative provision)\b.*\bteacher|teacher.*\b(sen|send|semh|asd|special (needs|school|educational))\b"),
('teaching','2321',r"\b(head ?teacher|deputy head|assistant head|principal of|vice principal)"),
('teaching','2311',r"\b(professor|university lecturer|senior lecturer|assistant professor|associate professor|lecturer)\b"),
('teaching','2313',r"\bteachers? (of|in) |\b(maths|mathematics|science|physics|chemistry|biology|english|history|geography|mfl|french|spanish|computing|computer science|re|art|dt|pe|business|economics|psychology|secondary)( \w+)? teacher\b|head of (maths|mathematics|science|english|physics|chemistry|biology|computing|mfl|humanities)|subject (lead|leader)|second in"),
('teaching','2314',r"\b(class|classroom|primary|ks1|ks2|key stage (1|2|one|two)|year \d|eyfs|reception|main ?scale) ?(class )?teacher|^teacher\b|teacher (ks|key stage|year|eyfs)"),
('tech','2135',r"\b(cyber|information security|infosec|security (engineer|analyst|architect|consultant)|soc analyst|penetration tester|appsec)\b"),
('tech','2131',r"\b(it|digital|technology|technical|software) (project|programme|delivery) manager|scrum master"),
('tech','2133',r"\b(solutions?|enterprise|technical|data|cloud|software|systems?|security|integration|salesforce|sap|azure|aws|infrastructure|network|it|ai) architect\b|\bbusiness analyst|systems analyst"),
('tech','2136',r"\b(qa|software test|test automation|automation test|quality assurance) (engineer|analyst|lead|tester)|software tester|\bsdet\b"),
('tech','2137',r"\bnetwork (engineer|architect|security)"),
('tech','2134',r"\b(software|full.?stack|back.?end|front.?end|web|java|javascript|python|\.net|c#|c\+\+|php|ruby|golang|go|node|react|ios|android|mobile|devops|site reliability|sre|platform|cloud|data|machine learning|ml|ai|applied ai|forward deployed|embedded software|integration|salesforce|sap|power platform|dynamics|servicenow|firmware|infrastructure|kubernetes|analytics|database|etl|game\w*|unity|unreal) (\w+ )?(engineer|developer|programmer)\b|\bdeveloper\b(?!.*(business|property|land))|engineering manager.*software|software engineering"),
('tech','2433',r"\bdata scientist|machine learning scientist|research scientist.*(ai|machine learning)"),
('finance','2423',r"\btax\b.*(manager|adviser|advisor|accountant|consultant|associate|senior|specialist|analyst|partner|director)|\b(senior|corporate|international|vat|indirect) tax\b"),
('finance','2433',r"\bactuar\w+|economist|statistician"),
('finance','2421',r"\b(accountant|financial controller|finance business partner|auditor|audit (manager|senior|associate|partner)|finance manager|group finance|management accounting)\b"),
('finance','2422',r"\b(financial analyst|finance analyst|investment (analyst|associate|manager)|equity (research|analyst)|credit (risk )?analyst|fp&a|portfolio manager|quantitative (analyst|researcher)|risk analyst|treasury (analyst|manager)|financial (adviser|advisor|planner)|m&a|corporate finance)\b"),
('finance','1131',r"\b(finance director|director of finance|chief financial|head of finance|cfo)\b"),
('engineering','2121',r"\b(civil|structural|geotechnical|highways?|bridges?|tunnel\w*|drainage|water|transport(ation)?|rail|coastal|flood|infrastructure design|site) (\w+ )?engineer|\bstructures engineer"),
('engineering','2126',r"\b(aerospace|aeronautical|aerodynamic\w*|stress|airworthiness|avionics|propulsion|flight \w+) engineer"),
('engineering','2124',r"\b(electronics?|hardware|rf|fpga|asic|semiconductor|analogue|analog|radar|power electronics) (\w+ )?engineer"),
('engineering','2123',r"\b(electrical|high voltage|hv|power systems?|protection|control (and|&) instrumentation|c&i|ec&i|instrumentation) (\w+ )?engineer"),
('engineering','2122',r"\b(mechanical|building services|public health|thermal|hydraulic|mep|m&e) (\w+ )?engineer"),
('engineering','2125',r"\b(process|production|manufacturing|chemical|industrial|validation|industrialisation) (\w+ )?engineer"),
('engineering','2481',r"\b(quality|supplier quality) engineer"),
('engineering','2127',r"\bproject engineer"),
('engineering','2129',r"\b(design|systems?|safety|reliability|control|controls|materials|environmental|acoustic|fire|nuclear|marine|test|requirements|r&d|automation|robotics|simulation|product|principal|senior|lead|chartered) engineer\b"),
('engineering','2451',r"\b(architect)\b"),('engineering','2453',r"\bquantity surveyor")]
R=[(f,s,re.compile(p,I)) for f,s,p in R]

R+=[(f,c,re.compile(p,I)) for f,c,p in [
('law','2411',r"\bbarrister"),('law','2412',r"\b(solicitor|lawyer|legal counsel|general counsel|counsel)\b"),('law','2419',r"\b(paralegal|conveyancer|(patent|trade ?mark) attorney)\b"),
('science','2111',r"\b(analytical|r&d|synthetic|medicinal|process|development|formulation|senior|research)? ?chemist\b"),('science','2112',r"\b(biologist|microbiologist|pharmacologist|agronomist|plant scientist|zoologist|bioinformatician)\b"),('science','2113',r"\b(biochemist|biotechnologist)\b"),('science','2114',r"\b(geologist|geophysicist|hydrogeologist|hydrologist|meteorologist|physicist)\b"),('science','2115',r"\b(archaeologist|epidemiologist|gis (analyst|specialist|consultant)|behavioural scientist)\b"),('science','2151',r"\b(ecologist|ecological consultant|conservation officer)\b"),('science','2152',r"\b(environmental (consultant|scientist|manager|specialist|advisor)|sustainability (manager|consultant|officer|lead)|energy manager)\b"),('science','2161',r"\b(laboratory manager|r&d manager|research and development manager)\b"),('science','2162',r"\b(research (associate|fellow|scientist)|postdoc\w*|post-doctoral)\b"),
('construction','2454',r"\b(building|land|chartered|valuation|commercial|rural|property|hydrographic|general practice|engineering) surveyor\b"),('construction','2455',r"\b(construction (project )?manager|contracts manager|transport planner)\b"),('construction','2452',r"\b(town planner|planning officer|urban designer|architectural technologist)\b"),('construction','2481',r"\bplanning engineer"),
('business','2431',r"\b(management|strategy|business|transformation) consultant\b"),('business','2439',r"\bpolicy (officer|adviser|advisor|manager|lead)\b"),('business','2440',r"\b(risk manager|business change manager|change manager)\b"),('business','2482',r"\b(regulatory affairs|compliance (manager|officer|lead)|quality assurance (manager|specialist|officer))\b"),('business','1136',r"\b(hr director|head of (hr|people)|learning (and|&) development manager)\b"),('business','1134',r"\b(procurement manager|head of procurement|procurement director)\b"),('business','2434',r"\b(research analyst|intelligence analyst|market intelligence)\b"),('business','1121',r"\b(production|factory|manufacturing|plant) manager\b"),
('tech','2132',r"\b(technical product manager|digital product manager|it manager|it service (delivery )?manager|software development manager)\b"),('tech','2139',r"\b(it|sap|erp|crm|technology|oracle|salesforce) consultant\b"),('design and media','2141',r"\b(ux|ui|ux/ui|ui/ux|user experience|product|web|interaction|service) designer\b|ux researcher"),
('design and media','2142',r"\b(graphic|motion|multimedia|3d|vfx|creative) (designer|artist|animator)\b|\banimator\b"),('design and media','2491',r"\b(managing|news|commissioning|sub|senior|deputy|content) editor\b"),('design and media','2492',r"\b(journalist|reporter|correspondent)\b"),('design and media','2493',r"\b(pr manager|communications (officer|manager)|press officer|social media manager|public relations)\b"),('design and media','2494',r"\b(creative director|fundraising manager)\b"),('design and media','3416',r"\b(producer|art director)\b"),
('sales and marketing','1132',r"\b(marketing director|sales director|head of (marketing|sales))\b"),('sales and marketing','2432',r"\b(marketing|commercial) manager\b"),('sales and marketing','3556',r"\b(business development manager|account manager|brand manager|account executive)\b"),
('finance','3531',r"\b(broker|trader)\b"),('finance','3534',r"\b(credit manager|claims manager|relationship manager)\b"),
('social and community','2461',r"\bsocial worker\b"),('social and community','2462',r"\bprobation officer"),('social and community','2471',r"\blibrarian\b"),('social and community','2472',r"\b(curator|archivist|conservator)\b"),
('transport','3511',r"\b(pilot|first officer|air traffic controller|flying instructor)\b"),('transport','1241',r"\b(fleet|distribution|depot|airport|transport) manager\b"),
('teaching','2322',r"\b(education manager|curriculum manager)\b"),('teaching','2317',r"\b(efl|esol|english as a foreign language) (teacher|lecturer)\b")]]
HEALTH=re.compile(r"\b(nurs\w*|midwi\w*|doctor|consultant (in|psychiatr\w*|physician)|psychiatr\w*|psycholog\w*|therap\w*|pharmac(ist|y)|radiograph\w*|clinical (scientist|lead|fellow)|biomedical scientist|paramedic|dentist|dental|gp|physician|surgeon|medical (doctor|officer|physicist)|optometrist|care (assistant|worker|home)|support worker)\b",I)
SITE=re.compile(r"\b(site reliab|sre\b|application|salesforce|servicenow|developer relations|event security|physical security|legal|counsel|solicitor|business change|research participants?|participants?)",I)
FIX=[(re.compile(r'site reliab|\\bsre\\b',I),('tech','2134')),(re.compile(r'(application|servicenow|platform|technology|domain|integration|product|business|crm|erp|identity|azure|digital|soc-?ip|ai|ml|devops) architect',I),('tech','2133')),(re.compile(r'\bparalegal',I),('law','2419')),(re.compile(r'\b(legal counsel|general counsel|counsel|solicitor|lawyer)\b',I),('law','2412'))]
CARE_CODES={'29-1123':'2221','29-1122':'2222','29-1127':'2223','29-1126':'2229'}     # US occupation code -> the UK's; every dentist is 2253
def cls(t):
    k,codes=care.look(t)
    if k: return k,CARE_CODES.get(codes[0],'2253')
    if NO.search(re.sub(r'assistant (professor|head)','',t,flags=I)) or HEALTH.search(t) or re.search(r'secretary|participant|developer relations|event security|physical security|test analyst intern',t,I): return None
    for rx,v in FIX:
        if rx.search(t): return v
    for f,s,rx in R:
        if rx.search(t): return f,s

KW=[('law',r"\b(counsel|attorney|lawyer|paralegal|legal|solicitor)\b"),('sales and marketing',r"\b(sales|account (executive|manager|director)|marketing|growth|gtm|business development|partnerships?|customer success|brand|demand gen|sdr|bdr|revenue)\b"),('finance',r"\b(financ\w*|account(ant|ing)|tax|audit\w*|treasury|payroll|billing|actuar\w*|quant\w*|credit|fp&a|controller|investment|wealth)\b"),('business',r"\b(recruit\w*|people|hr|hrbp|talent|human resources|operations|chief of staff|program manager|project manager|strategy|strategic|policy|compliance|risk|procurement|supply|executive assistant|consultant|deployment strategist|founder's associate|office manager|communications)\b"),('design and media',r"\b(designer|creative|editor|writer|video|content|art|animator|producer|artist)\b"),('science',r"\b(scientist|postdoc\w*|biolog\w*|chemist\w*|research associate|geochemist|laborator\w*|lab)\b"),('teaching',r"\b(professor|teacher|lecturer|faculty|instructor|tutor)\b"),('construction',r"\b(scheduler|estimator|superintendent|construction|surveyor|bricklayer|joiner|site manager|architect(ural)? (designer|drafter))\b"),('hospitality',r"\b(chef|cook|bartender|server|housekeep\w*|kitchen|barista)\b"),('engineering',r"\b(mechanical|electrical|civil|structural|hardware|rf|manufacturing|process|robotics|controls|test|field|quality|validation|bridge|transportation|optical|photonics|firmware|asic|silicon|aerospace|chemical|environmental|materials|power|bim|laser|semiconductor)\b.{0,30}\b(engineer\w*|technician|coordinator|lead)\b"),('tech',r"\b(software|engineer\w*|developer|data|machine learning|ml|ai|security|devops|sre|infrastructure|product manager|technical staff|it|cloud|platform|backend|frontend|full[- ]?stack|kernel|research(er)?|architect|product)\b"),('factory and trades',r"\b(technician|fabricat\w*|welder|mechanic|warehouse|driver|maintenance|electrician|plumber|splicer|machinist|operator|production)\b")]
KW=[(f,re.compile(p,I)) for f,p in KW]

SUF=r"\b(LIMITED|PLC|LLP|LP|ULC|DAC|DESIGNATED ACTIVITY COMPANY|UNLIMITED|UC|PTY|PTE|GMBH|AG|SE|SA|SAS|BV|B V|NV|N V|AB|APS|A S|CLG|INCORPOR\w*|LTEE|LIMITEE)\b"
GEO=r"\b(IRELAND|UK|U K|UNITED KINGDOM|GB|CANADA|CANADIAN|NETHERLANDS|NEDERLAND|BENELUX|EUROPE|EUROPEAN|EMEA|INTERNATIONAL|GLOBAL|HOLDINGS?|GROUP|SERVICES|OPERATIONS|TECHNOLOGIES|TECHNOLOGY|SOLUTIONS|DUBLIN|LONDON|AMSTERDAM)\b"
def key(n):
    s=norm_name(n); s=re.sub(SUF,' ',s); s=re.sub(r'^THE\b','',s.strip())
    return re.sub(r'\s+',' ',s).strip()
def core(n):
    s=re.sub(GEO,' ',key(n)); return re.sub(r'\s+',' ',s).strip()
def aliases(n):
    out=[n]
    p=re.split(r"\s(?:o/a|t/a|d/b/a|dba|operating as|trading as)\s|\s(?:O/A|T/A|DBA)\s",n,flags=I)
    if len(p)>1: out+=p
    m=re.match(r"(.*?)\((.{4,})\)\s*$",n)
    if m: out.append(m[1])
    return out
STAFF=re.compile(r"staffing|physiomatch|mediix|personalb[üu]ro|recruit|talent (partners|solutions|group)|\btalent\b|randstad|adecco|manpower|kforce|insight global|robert half|\bhays\b|michael page|pagegroup|page group|reed\b|experis|actalent|aerotek|brunel|yacht|teksystems|collabera|consultancy services|apex systems|outsourc|resourcing|personnel|placement|executive search|\bsearch\b|headhunt|agency|employment (service|solution)|workforce|hire\b|careers? (group|agency)|nearshore|deel\b|\bEOR\b|referrals? only|jack & jill|crossover|mercor|turing\b|toptal|proxify|lemon\.io|micro1|braintrust|canonical_none",I)
AGENCY_ATS={'manatal','recruiterflow','zoho_recruit','teaching_vacancies','crelate','loxo','jobadder','bullhorn','recruitcrm','vincere','firefish'}
HEALTHX=re.compile(HEALTH.pattern+r"|\b(health ?care (assistant|worker)|caregiver|carer|clinic\w*|medical (assistant|laboratory|secretary|technologist|technician)|veterinary nurse|physio\w*|sonographer|hygienist|phlebotom\w*|audiolog\w*|dietitian|dietician|occupational health|kinesi\w*|chiropract\w*|optician|pharmacy|verpleeg\w*|verzorgende|krankenpfleg\w*|pflege\w*|sjuksköterska|sygeplejerske|medical director|social work(er)?|social care|early years|nursery (practitioner|nurse|manager|assistant)|arzt|ärztin)\b",I)
JUNK=re.compile(r"\b(intern|interns|internship|co-?op|stagiair\w*|werkstudent\w*|praktik\w*|apprentic\w*|apprenti\w*|adjunct|part[- ]?time|temporary|temp|seasonal|casual|(contract|contractor)(?!s? (manager|management|admin|specialist|lawyer|counsel|analyst))|freelance|hourly|talent (pool|community)|speculative|spontaneous|open application|general application|expression of interest|fixed[- ]term|ftc|volunteer|student|summer|bijbaan|teilzeit|minijob|aushilfe|deltid)\b",I)
FLOOR=re.compile(r"\b(cashiers?|sales associate|retail (associate|assistant)|shop assistant|store (associate|assistant|colleague|clerk)|barista|bartender|server|waiter|waitress|host(ess)?|crew (member|trainer)|team member|shift (leader|supervisor|lead)|key ?holder|stock(er| associate| clerk)|shelf|merchandiser|picker|packer|warehouse (operative|associate|worker|assistant)|delivery driver|courier|cleaner|janitor|housekeep\w*|room attendant|dishwasher|kitchen (assistant|porter|helper)|porter|labourer|laborer|security (guard|officer)|receptionist|call cent(er|re)|customer (service|assistant)|sandwich artist|attendant|lifeguard|seasonal)\b",I)
def fieldof(t):
    v=cls(t)
    if v: return v[0],v[1]
    return next((f for f,rx in KW if rx.search(t)),'other'),''
def excluded(title,company,ats,emp=''):
    t=title or ''
    if ats=='teaching_vacancies': return 'teaching vacancies'
    if care.kind(t):       # dentists and therapists: the two health jobs this list takes
        if care.cover(t): return 'intern, part-time or temporary'
    elif HEALTHX.search(t) or care.nursing(t): return 'health or care'
    if ats in AGENCY_ATS or STAFF.search(company or ''): return 'staffing agency'
    if JUNK.search(t) or re.search(r'part[- _]?time|intern|temporary|seasonal|contract|casual',emp or '',I): return 'intern, part-time or temporary'
    if FLOOR.search(t): return 'hourly shop-floor'
    return ''

# found by reading what the first full runs would show (23 December 2026)
SHORT=re.compile(r"\b\d{1,2}[ -]?(months?|mois|maanden|monate)\b|\b(industrial|student|summer|year in industry) placement\b|\bplacement (year|student)\b",I)
HEALTH_MORE=re.compile(r"\b(veterinarians?|veterinary (surgeon|nurse|specialist|technician|\w+olog(ist|y))s?|dentists?|doctors|pharmacists?|physicians|surgeons|optometrists|radiographers|\w*apotheker\w*|verpleeg\w*|verzorgende\w*|huisarts\w*|tandarts\w*|bedrijfsarts\w*|basisarts\w*|\w*fysiotherapeut\w*|psycholo(og|gen)|logopedist\w*|doktersassistent\w*|mondhygi\w*|infirmi\w+|médecins?|pharmacien\w*|dentistes?|physiothérap\w*|ergothérap\w*|préposée?s? aux bénéficiaires)\b",I)


def also_out(title):
    """More reasons to leave a job out by its title, in every country."""
    return ('health or care' if HEALTH_MORE.search(title) and not care.kind(title) else 'intern, part-time or temporary' if SHORT.search(title)
            else 'no job in particular' if words.NO_OPENING.search(title) else '')


# an employer's name as a person would write it: the hiring system's own labels taken off
SHOWN={'Nn Group (Wdexternal)':'NN Group','Northeastern (GBR NULondonCareers)':'Northeastern University London','Jobs at UoM':'University of Melbourne',
       'AccorHotel':'Accor','Discord - International':'Discord','ATOSS Aloud GmbH - Crewmeister':'Crewmeister','Conduct (conduct.ai)':'Conduct'}
LABEL=re.compile(r"\s*\((?=[^)]*(careers?|postings?|external|site|job board|internal|recruit))[^)]*\)\s*$",I)


def shown_name(company):
    c=re.sub(r'\s+',' ',company or '').strip()
    return SHOWN.get(c) or LABEL.sub('',c).strip() or c


# the field of a title the keyword rules get wrong or don't know
FIELD_MORE=[(f,re.compile(p,I)) for f,p in [
 ('trades and manual',r"\b(rigger|welders?|\w*svetsare|fitters?|electricians?|mechanics?|machinists?|plumbers?|roofers?|sandblast\w*|spray\w*paint\w*|drivers?|\w*kraftfahrer\w*|kraftfahrzeugmechatroniker\w*|chauffeur\w*|mécanicien\w*|soudeu\w*|électricien\w*|shipping operator|fraktoperat\w*)\b"),
 ('engineering',r"\bingénieure?\b|\bingénieur\W?e?\b|\b(civil|highway|structural|mechanical|electrical|analog|mixed signal|piping) (\w+ )?designer\b|\b(silicon|dft|fmea|avionics|epitaxy|multibody)\b"),
 ('science',r"\bquantum\b|\bstudy lead\b|\bmedical (affairs|writer)\b")]]
FIELD_LAST=[(f,re.compile(p,I)) for f,p in [
 ('tech',r"\b(sap|guidewire|successfactors|cyber\w*|identity and access|erp|automations?|technology|deployment)\b"),
 ('law',r"\bimmigration\b"),('teaching',r"\b(head of school|reader in|trainer|enrolment)\b"),
 ('finance',r"\b(pensions?|pricing|deals|commodit\w+|investor|transactions?|insurance|valuations?|banking|borrowing|rewards|kapital|assurance)\b"),
 ('sales and marketing',r"\b(media buy\w*|renewals|partner (delivery )?manager|expansion|commercial|e-?commerce|crm|customer|kunden\w*|campaign|webinar|merchandising)\b"),
 ('business',r"\b(manager|management|director|lead|officer|associate|head|gm|coordinator|leiter|chief|principal|founders?)\b")]]
FIELD_NAMES={'factory and trades':'trades and manual','transport':'trades and manual'}   # the names the US list uses


def shown_field(title, field, model_field='', sure=0.0):
    """The field printed with a job: the title model's when it is sure (it reads English titles), else the keyword rules'."""
    if care.kind(title): return care.kind(title)
    for f,rx in FIELD_MORE:
        if rx.search(title): return f
    if sure>=.5 and model_field not in ('','health','personal care'): return model_field
    if field in ('','other'): field=next((f for f,rx in FIELD_LAST if rx.search(title)),'other')
    return FIELD_NAMES.get(field,field)
