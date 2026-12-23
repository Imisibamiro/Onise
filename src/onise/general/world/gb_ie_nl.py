"""United Kingdom, Ireland and the Netherlands: an official list of sponsoring employers, plus the pay the visa asks for.

yes     the ad itself offers sponsorship
likely  the employer is on the official list, the title is a professional job, and the lowest pay in the ad meets the rate
maybe   the employer is on the list, but the ad gives no pay, or only part of its range reaches the rate
no      the ad refuses, or asks for people who already have the right to work

The rules are copied as they were from the scripts checked by hand on 23 December 2026 (jobs-test/countries, REPORT-A).
"""
from __future__ import annotations

import collections
import html
import re

from onise.general import whose
from onise.general.world.base import Verdict, quote
from onise.general.words import TAG
from onise.general.world.names import aliases, core, excluded, fieldof, key

I=re.I
def plain(s):
    s=html.unescape(html.unescape(s or ''))
    s=re.sub(r'<(br|/p|/li|/div|/h\d|li|p)\b[^>]*>','\n',s); s=TAG.sub(' ',s); s=s.replace('\xa0',' ').replace('’',"'").replace('**','')
    s=re.sub(r'\\([-.()+!])',r'\1',s)
    s=re.sub(r'(Relocation:\s*)?VISA Sponsorship:\s*(?=Travel Requirements|Flexible Work|Employee Status|Shift:|Valid Driving)','',s)
    return re.sub(r'[ \t]+',' ',s)
TOPIC=re.compile(r"\bvisas?\b(?! (inc|europe|card|payment|direct|net|and mastercard|/))|sponsor|right[- ]to[- ]work|work permit|work(ing)? rights|work authori[sz]|authori[sz]ed to work|authori[sz]ation to work|eligib\w* to work|entitle(d|ment) to work|permission to work|permitted to work|werkvergunning|verblijfsvergunning|tewerkstellingsvergunning|kennismigrant|highly[- ]skilled migrant|critical skills|stamp (1g|4)|\bvisum\b",I)
ABOUT=re.compile(r"visa|immigration|work (permit|authori|rights)|right to work|kennismigrant|highly[- ]skilled migrant|employment permit|sponsorship (is|for|of|to|support|available|provided|offered|cannot|not)|sponsor\w* (your|a |an |the )?(work|employment|candidates|applicants|individuals)|(offer|provide|support)\w* sponsorship|this (role|position|job|vacancy)[^.]{0,60}sponsor|werkvergunning|verblijfsvergunning|visum|skilled worker|critical skills permit|certificate of sponsorship",I)
REFUSE=re.compile(r"""(\bnot\b|n't\b|\bunable\b|\bunfortunately\b|\bno\b|\bcannot\b|\bwithout\b|\bineligible\b|\bunavailable\b|\bneither\b)[^.!?\n]{0,90}(sponsor|visas?\b|work permits?|employment permits?|certificates? of sponsorship)|
(sponsor\w*|visas?|work permits?)[^.!?\n]{0,70}(\bnot\b|n't\b|\bunavailable\b|cannot|\bunable\b)[^.!?\n]{0,30}(available|offer\w*|provid\w*|possible|support\w*|considered|able|eligible|sponsor\w*)|
sponsorship[^.\n?]{0,40}(available|offered|provided)?\s*[:?\-]\s*(no\b|none\b)|sponsor\w*\?\s*no\b|
(sponsor\w*|visas?|work permits?)[^.!?\n]{0,60}\bunavailable\b|
(necessary|essential|imperative)[^.!?\n]{0,30}(for you )?to (already )?(have|hold|possess)[^.!?\n]{0,30}right to work|
(must|should|need\w* to|required to|you will|applicants?|candidates?)[^.!?\n]{0,70}(already )?(have|hold|possess|be|need)[^.!?\n]{0,60}(right[- ]to[- ]work|authori[sz]ed to work|eligib\w* to work|entitled to work|permission to work|work authori[sz]ation|work(ing)? rights|valid (work )?(visa|permit)|stamp (1g|4))|
(right[- ]to[- ]work|work authori[sz]ation|eligibility to work|valid work (permit|visa))[^.!?\n]{0,60}(\bis\b )?(required|essential|a must|mandatory|necessary|needed|prerequisite|prior to)|
(require\w*|must have)[^.!?\n]{0,30}(existing|current|full|unrestricted|valid)[^.!?\n]{0,25}(right to work|work (authori|permit|rights|visa))|
only[^.!?\n]{0,90}(with|who (have|hold|are))[^.!?\n]{0,50}(right to work|work permit|authori[sz]ed|eligib\w* to work|EU|EEA)|
already (living|residing|based|located) in the Netherlands|(and|you) (have|hold) (the |a )?(legal |valid )?right to work in|
(geen|niet)[^.!?\n]{0,60}(visum|werkvergunning|verblijfsvergunning|sponsor)|(geldige )?(werkvergunning|verblijfsvergunning)[^.!?\n]{0,50}(vereist|noodzakelijk|verplicht|in (het )?bezit)|(in (het )?bezit|beschik\w*)[^.!?\n]{0,50}(werkvergunning|verblijfsvergunning)""".replace('\n',''),I)
CLEAR=re.compile(r"\b(SC|DV|NPPV\d?|BPSS and SC)[- ]?(level )?(security )?(clearance|cleared)|security clearance (is )?(required|essential)|(must|need to|able to|eligible to)[^.\n]{0,50}(obtain|hold|achieve|pass)[^.\n]{0,30}(SC\b|DV\b|security check|security clearance|developed vetting)|\b(sole )?(UK|British) (nationals?|citizens?|eyes)\b|SC clear|DV clear|\bclearance:\s*(SC|DV)|AIVD|VGB\b|veiligheidsonderzoek",0)
OFFER=re.compile(r"""visa sponsorship\s*[:\-]?\s*(yes\b|is (available|offered|provided)\b|available\b|offered\b|provided\b|we sponsor)|
\bwe (do |can |will |are able to |are happy to |are open to |also |currently |actively )?(offer|provide|sponsor)\w*[^.!?\n]{0,50}(visas?\b|visa sponsorship|work permits?|sponsorship|relocation and (visa|immigration))|
\bwe (do |can |will |are able to |are happy to )?sponsor (your |the |a )?(skilled worker|work|employment|critical skills|highly skilled)|
(visa|immigration) (sponsorship|support)[^.!?\n]{0,60}(is |will be |can be )?\b(available|offered|provided|included|possible)\b|
(offer\w*|provid\w*|include\w*)[^.!?\n]{0,70}(visa sponsorship|visa support|immigration support|work permit (support|sponsorship))|
(able|happy|willing|open|prepared) to (sponsor|provide[^.!?\n]{0,30}sponsorship|offer[^.!?\n]{0,30}sponsorship)|
(company|we|role|position)[^.!?\n]{0,30}(can|will|does) sponsor|sponsorship (is )?(available|offered|provided)\b|
(open to|consider\w*)[^.!?\n]{0,40}(visa )?sponsor\w*|(help|support|assist)\w*[^.!?\n]{0,50}(visa|work permit|kennismigrant|highly[- ]skilled migrant)( application| process|s\b| and)|
relocation[^.!?\n]{0,40}visa (support|assistance|sponsorship)|visa (and|&) relocation (support|assistance|package)|
(visumsponsoring|sponsor\w* van (een |je )?(visum|werkvergunning))""".replace('\n',''),I)
SOFT=re.compile(r"\?\s*$|do you|will you|are you|please (confirm|state|indicate)|may (be|not)|might|case[- ]by[- ]case|certain (roles|positions)|some (roles|positions)|not all|not guarantee|no guarantee|subject to|depending|where (possible|applicable|eligible)|if (you|the candidate)[^.]{0,40}(eligible|meet)|for (the )?right candidate|where appropriate|events?\b|community|conference|meetup|charity|team sponsorship|executive sponsor|project sponsor|sponsors? (of|the) (the )?(project|programme)|stakeholder",I)
def sentences(t):
    for s in re.split(r'(?<=[.!?])\s+(?=[A-Z(])|\n+|\s[•·▪|]\s',t):
        s=s.strip()
        if s and TOPIC.search(s): yield s
DUTY=re.compile(r"(safe|hot) work permits?|permit[- ]to[- ]work|assist\w* with visa|visa (and work permit )?applications, |migrant applications|documents for visa|support visas, work permits|immigration/visa support|(manag|process|administer|coordinat|handl|advis)\w*[^.\n]{0,40}\b(visas?|work permits|immigration)\b",I)
def judge(t):
    offers=[];refuse=[];soft=[];clear=''
    S=list(sentences(t))
    for k,s in enumerate(S):
        r=REFUSE.search(s)
        if r and len(s)>600: s=s[max(0,r.start()-150):r.end()+150]     # a page run together: only the words around the refusal
        s=s[:600]; o=OFFER.search(s)
        if r and not re.search(r"not (a )?(requirement|barrier)|don't need|do not (need|require) (to )?(speak|dutch)",s,I): refuse.append(s)
        elif o and ABOUT.search(s) and not DUTY.search(s):
            (soft if SOFT.search(s) else offers).append(s)
    # answer boxes split over lines
    if re.search(r"(visa )?sponsorship( (is )?available| offered| provided)?\s*\??\s*:?\s*\n\s*no\b",t,I): refuse.append('sponsorship box: No')
    if re.search(r"visa sponsorship( available)?\s*\??\s*:?\s*\n\s*yes\b",t,I): offers.append('Visa sponsorship: Yes')
    m=CLEAR.search(t)
    if m: clear=t[max(0,m.start()-60):m.end()+60]
    return offers,refuse,soft,clear,[s[:600] for s in S]
# sentences OFFER reads wrongly: visas to travel on, security clearance, a move to another country, "after your probation"
NOT_AN_OFFER=re.compile(r"\bU\.?S\.? (visas?|work authori)|clearance[^.]{0,90}sponsor|sponsor[^.]{0,40}clearance|development goals|(after|completion of|following)[^.]{0,80}probation|at (its|our) (sole )?discretion|details will be provided|netherlands employees|experience (in |with )?supporting|supporting international mobility",I)
# and the duties of people who handle visas for others
FOR_OTHERS=re.compile(r"\b(hr|human resources|people|mobility|immigration|recruit\w*|talent|onboarding|office manager|assistant|secretary)\b",I)
TO_YOU=re.compile(r"\b(we|our|you|your)\b|sponsorship[^.]{0,25}\b(yes|available|offered|provided)|relocation (support|package)|candidate|applicant",I)
def real_offer(title,s):
    return not NOT_AN_OFFER.search(s) and not whose.others(s,title) and not (FOR_OTHERS.search(title) and (not TO_YOU.search(s) or re.search(r"\b(for|across) our\b",s,I)))
NUM=r"(\d{1,3}(?:[.,\s]\d{3})+|\d+(?:[.,]\d+)?)\s*([kK]\b)?"
def val(a,k):
    a=a.replace(' ','')
    if re.fullmatch(r'\d{1,3}([.,]\d{3})+',a): v=float(re.sub(r'[.,]','',a))
    else: v=float(a.replace(',','.'))
    return v*1000 if k else v
def pay(t,cur,smin=None,smax=None,scur=None,sper=None):
    """like _pay, but on-target-earnings figures never count: use the base figure, else treat as unproven"""
    if re.search(r"\bOTE\b|on[- ]target[- ]earnings",t,I):
        sym={'GBP':'£','EUR':'€'}[cur]
        m=re.search(rf"\bbase(?: salary| pay)?(?: range)?(?: of| from| is)?\s*[:\-–]?\s*(?:between )?{sym}\s?{NUM}",t,I) or re.search(rf"{sym}\s?{NUM}(?:\s?(?:-|–|to)\s?{sym}?\s?\d[\d,.]*\s?[kK]?)?\s*base\b",t,I)
        if m:
            a=val(m[1],m[2] or (re.search(r'\d\s?[kK]',m[0]) and len(m[1])<=3))
            return (a,a) if 18000<=a<=500000 else None
        r=_pay(t,cur,smin,smax,scur,sper)
        return (0,r[1]) if r else None
    return _pay(t,cur,smin,smax,scur,sper)
def _pay(t,cur,smin=None,smax=None,scur=None,sper=None):
    t=re.sub(r'(?<=\d)([.,]) (?=\d{3}\b)',r'\1',t)
    """(low, high) a year in cur, from the feed's salary fields, else salary wording in the ad"""
    sym={'GBP':'£','EUR':'€'}[cur]
    if smin and scur==cur:
        per=str(sper or '').lower(); hi=smax or smin
        f=12 if 'month' in per else (1 if ('year' in per or 'annu' in per or (not per and smin>15000)) else 0)
        if f and 15000<=smin*f<=500000: return (smin*f,max(hi,smin)*f)
    cv=rf"(?:{sym}|{cur})"
    found=[]
    for m in re.finditer(rf"{cv}\s?{NUM}(?:\s?(?:-|–|—|to|tot|and|en)\s?(?:{cv})?\s?{NUM})?",t,I):
        before=t[max(0,m.start()-140):m.start()]; after=t[m.end():m.end()+60]
        if not re.search(r"salar|salaris|compensation|\bpay\b|\bbase\b|\bOTE\b|range|package|remuneration|earn|per (year|annum|month|jaar|maand)|p\.?a\.?\b|bruto|gross|annual",before[-140:]+m[0]+after,I): continue
        if re.search(r"\b(revenue|funding|raised|budget|turnover|valuation|assets|invest|bonus of|allowance|referral|discount|voucher|OTE)\b",before[-45:]+after[:25],I): continue
        if re.match(r"\s?(m\b|bn\b|million|billion|mio|miljoen|miljard)",after,I): continue
        k2=m[4] if len(m.groups())>=4 else None
        a=val(m[1],m[2] or (k2 and m[3] and len(m[1])<=3)); b=val(m[3],k2) if m[3] else a
        lead=re.search(r"(\d{1,3}(?:[.,]\d{3})+|\d{4,6}|\d{2,3}(?=\s?[kK]\b))\s?([kK]\b)?\s?(?:-|–|—|to|tot|and|en)\s?$",before) if not m[3] else None
        if lead and .4*b<=val(lead[1],lead[2])<b: a=val(lead[1],lead[2])   # "6000 to €8000"
        monthly=re.search(r"per month|a month|monthly|per maand|p/m|bruto per maand|/ ?month|/ ?maand",after[:40]+before[-60:],I)
        if not monthly and 2500<=a and b<15000 and re.search(r'salar',before[-60:],I) and not re.search(r'per (year|annum|jaar)|annual|budget',after[:40]+before[-30:],I): monthly=True
        f=12 if monthly and b<20000 else 1
        a*=f;b*=f
        if not m[3] and a==b and re.search(r'(up to|upto|maximum( of)?|as much as|\btot|\btot maximaal|max\.?)\s*:?\s*$',before,I): a=0
        if a==0 and 18000<=b<=700000: found.append((0,b))
        elif 18000<=a<=500000 and a<=b<=700000: found.append((a,b))
    if not found: return None
    full=[x for x in found if x[0]]
    # several levels or scales in one ad: the lowest stated start is the one that must clear the rate
    low=min(x[0] for x in full) if full else 0
    for x in re.finditer(rf"(?:startend bij|vanaf|starting (?:at|from))\s*{cv}\s?{NUM}",t,I):
        v=val(x[1],x[2]); v=v*12 if v<15000 else v
        if 18000<=v<low: low=v
    return (low,max(x[1] for x in found))

LOC={'GB':re.compile(r"united kingdom|\bUK\b|\bengland\b|\bscotland\b|\bwales\b|northern ireland",I),
     'IE':re.compile(r"(?<!northern )\bireland\b",I),'NL':re.compile(r"netherlands|nederland",I)}
HAND={'GB':'''AtkinsRéalis|AtkinsRealis UK Limited
JPMorgan Chase|JPMorgan Chase Bank, National Association
Leonardo S.p.A.|Leonardo UK Ltd
ASSYSTEM|Assystem Energy & Infrastructure Limited
PwC (Crm Experienced Careers Site)|PricewaterhouseCoopers LLP
PwC UK|PricewaterhouseCoopers LLP
Barclays|Barclays Execution Services Limited;Barclays Bank PLC
LSEG|London Stock Exchange Group plc
BNY|Bank of New York Mellon
Kainos|Kainos Software Ltd
Quest Global|Quest Global Engineering Limited
Veolia UK|Veolia ES (UK) Ltd
SOCOTEC UK & Ireland|Socotec UK Limited
Lloyds Banking Group|Lloyds Bank plc
EDF UK|EDF Energy Ltd
ASOS|ASOS.com
Baker Hughes|Baker Hughes Energy Technology UK Limited
BCG|The Boston Consulting Group UK LLP
JLL|Jones Lang LaSalle Limited
Tesco|Tesco Stores Limited
Howdens|HOWDEN JOINERY LIMITED
Howden Group (Hyperion External)|Howden Group Ltd
The Economist Group|The Economist Newspaper Limited
Roche|Roche Products Limited
Siemens Healthineers|Siemens Healthcare Limited
Thomson Reuters|Thomson Reuters (Professional) UK Limited
Bank of America|Bank of America, N.A.
Entain|Entain Marketing (UK) Limited
Balfour Beatty|Balfour Beatty Group Employment Limited
McLaren|McLaren Racing Limited;McLaren Automotive Limited
Wise|Wise Payments Limited
Box|Box.com (UK) Limited
Monzo|Monzo Bank Limited
Sky|Sky UK Limited
Faculty|Faculty Science Limited
ICON|ICON Clinical (UK) Limited''',
'IE':'''Amazon|Amazon Development Centre Ireland Limited;Amazon Data Services Ireland Limited
McKesson|McKesson Cork Business Solutions Unlimited Company
JPMorgan Chase|JPMorgan Hedge Fund Services (Ireland) Limited;J.P. Morgan SE
Version 1|Version 1 Software Limited
PwC|PricewaterhouseCoopers
The Citco Group Limited|Citco Fund Services (Ireland) Limited;Citco Technology Management Ireland Limited
Toast|Toasttab Ireland Limited
Mace|Mace Consultancy (Ireland) Limited
Thermo Fisher|Thermo Fisher Scientific Cork Limited
Fidelity|Fidelity Information Services Ireland Limited
Citi|Citibank Europe Public Limited Company''',
'NL':'''Deloitte Netherlands|Deloitte Accountants;Deloitte Consultative Services B.V.;Deloitte Group Support Center B.V.
BDO|BDO Audit & Assurance B.V.
Sia|Sia Partners
Just Eat Takeaway.com|Takeaway.com Central Core B.V.
Nn Group (Wdexternal)|NN Personeel B.V.
Thermo Fisher|Thermo Fisher Scientific B.V.
Rabobank|Coöperatieve Rabobank U.A.
NS|NS Groep N.V.
Damen Shipyards Group|Damen Global Support B.V.
US Kraft Heinz|Kraft Heinz Amsterdam B.V.
BCG|The Boston Consulting Group B.V.'''}
BLOCK={'GB':{'applied','Next','Commercial Services Group','World Wide Technology','Worldwide','Integral','Fin','STARK','Advanced','Kent','Together','Genesis','CSI','Dex','Everest','Gamma','Saturn','Scarlet','Resonance','CSL','Cinder','Ramp','PCC','Insider Inc','Tangerine Group','FIELD','Beam'},'IE':set(),'NL':set()}

RATE={'1121':55000,'1131':75100,'1132':87300,'1134':54700,'1136':52900,'2111':39900,'2112':40300,'2113':45900,'2114':54600,'2115':40400,'2121':50400,'2122':46800,'2123':58700,'2124':52000,'2125':45000,'2126':52400,'2127':51900,'2129':46100,'2131':58200,'2132':55000,'2133':54900,'2134':54700,'2135':48500,'2136':41200,'2137':45600,'2139':52300,'2141':43800,'2142':33400,'2151':36000,'2152':37200,'2161':54400,'2162':43600,'2311':52600,'2317':36200,'2322':43900,'2411':59400,'2412':51600,'2419':33400,'2421':49200,'2422':45800,'2423':48500,'2431':50200,'2432':50100,'2433':55100,'2434':38800,'2439':56600,'2440':56500,'2451':47600,'2452':35800,'2453':48600,'2454':43800,'2455':44300,'2462':35700,'2471':34800,'2472':33400,'2481':41300,'2482':48200,'2491':39600,'2492':34000,'2493':37000,'2494':46000,'3416':38100,'3511':80400,'3531':52400,'3534':44700,'3556':55200,'1241':44900}
CUR={'GB':'GBP','IE':'EUR','NL':'EUR'}
def need(x,co):
    cc=x['cc'];s=x['soc'];f=x['field']
    if cc=='GB':
        n=max(41700,RATE.get(s,0))
        if f=='teaching': n=27786 if (s=='2311' and re.search(r'college|training|education group',co,I) and 'univ' not in co.lower()) else (52600 if s=='2311' else (49781 if s=='2321' else 31650))
        return n
    if cc=='IE': return 40904 if f in ('tech','engineering','science','finance','construction') else 68911
    return 58618   # NL: under-30 highly skilled migrant amount from 1 Jan 2027 (4,523 x 12) plus 8% holiday pay
CITY={
 'GB':r"united kingdom|\bUK\b|\bGBR?\b|\bengland\b|scotland|\bwales\b|northern ireland|london|manchester|birmingham|bristol|cambridge|oxford|leeds|glasgow|edinburgh|belfast|cardiff|reading|sheffield|newcastle|nottingham|southampton|liverpool|coventry|derby",
 'IE':r"(?<!northern )\bireland\b|\bIE\b|\bIRL\b|dublin|\bcork\b|galway|limerick|waterford|kildare|meath|wicklow|athlone|sligo|kilkenny|wexford|louth|kerry|mayo|clare\b|shannon|leixlip|dundalk|drogheda",
 'NL':r"netherlands|nederland|\bNLD?\b|amsterdam|rotterdam|eindhoven|utrecht|the hague|den haag|delft|groningen|arnhem|nijmegen|tilburg|breda|veldhoven|amersfoort|leiden|haarlem|zwolle|enschede|maastricht|hilversum|hoofddorp|apeldoorn|den bosch|hertogenbosch|almere|zoetermeer|schiphol|wageningen"}
ELSE=r"\bUS(A)?\b|united states|\bIndia\b|germany|deutschland|\bfrance\b|\bspain\b|poland|portugal|romania|netherlands|amsterdam|belgium|brussels|\bitaly\b|czech|prague|hungary|bulgaria|serbia|\bUAE\b|dubai|abu dhabi|saudi|qatar|singapore|hong kong|australia|canada|china|japan|brazil|mexico|south africa|switzerland|austria|sweden|denmark|norway|finland|lithuania|latvia|estonia|cyprus|greece|turkey|israel|malaysia|philippines|vietnam|colombia|argentina|egypt|nigeria|kenya|united kingdom|\bireland\b|dublin|london|berlin|munich|paris|madrid|barcelona|lisbon|warsaw|bangalore|bengaluru|new york|san francisco|boston|toronto|sydney|zurich|luxembourg|malta|ukraine|indonesia|thailand|korea|taiwan|pakistan|armenia|georgia\b"
def placeok(x):
    l=x['location'] or ''; cc=x['cc']
    if re.search(CITY[cc],l,I): return True
    if re.search(ELSE,l,I): return False
    if not l.strip() or re.fullmatch(r"\W*(fully )?(remote|hybrid|flexible|global|worldwide|anywhere|europe|emea|emer|eu|multiple locations|various|\d+ locations)[\s,\-()]*(europe|emea|remote|uk & europe)?\W*",l,I) or re.search(r"\b(EMEA|europe|worldwide|anywhere|AMER)\b|\d+ locations",l,I): return False
    return True


class Official:
    """The official list of one country: official(company) -> the names it is listed under, or None."""

    def __init__(self, cc, rows, period=''):
        self.cc, self.memo, self.detail, self.period = cc, {}, dict(rows), period
        self.full, self.joined, self.short = (collections.defaultdict(set) for _ in range(3))
        self.hand = dict(line.split('|') for line in HAND[cc].split('\n'))
        for name, _ in rows:
            for a in aliases(name):
                k = key(a)
                if len(k) < 2:
                    continue
                self.full[k].add(name)
                self.joined[k.replace(' ', '')].add(name)
                if len(core(a)) > 2:
                    self.short[core(a)].add(name)

    def __call__(self, company):
        if company not in self.memo:
            self.memo[company] = self._find(company or '')
        return self.memo[company]

    def _find(self, company):
        if company in self.hand:
            return self.hand[company].split(';')
        k = key(company)
        if company in BLOCK[self.cc] or len(k) < 2:
            return None
        if k in self.full:
            return sorted(self.full[k])
        if len(k) > 5 and k.replace(' ', '') in self.joined:
            return sorted(self.joined[k.replace(' ', '')])
        if len(core(company)) > 2 and core(company) in self.short:
            return sorted(self.short[core(company)])
        return None


def country_of(location):
    """For an ad without a country code: the one country its location names ("" when none or several)."""
    hit = [k for k, rx in LOC.items() if rx.search(location or '')]
    return hit[0] if len(hit) == 1 else ''


def prepare(x, official):
    """Fills in the ad's official names, field and occupation. Returns (why it is left out, should its text be read)."""
    x['official'] = official(x['company'])
    x['field'], x['soc'] = fieldof(x['title'])
    why = excluded(x['title'], x['company'], x['system'])
    if why:
        return why, False
    if excluded(x['title'], x['company'], x['system'], x['employment']):   # the board's own label; only an offer counts then
        x['official'] = None
    return '', bool(x['official'] and x['soc'])


def same(x):
    """Two ads with the same key are one job."""
    return key((x['official'] or [x['company'] or ''])[0]), re.sub(r'\W+', ' ', x['title'].lower()).strip(), (x['location'] or '')[:10].lower()


def sort(x, t):
    cc, listed = x['cc'], bool(x['official'])
    if t is None:
        return Verdict('maybe', 'not a professional job title, or its text was not read') if listed else Verdict('', 'not on the official list, and no offer in the ad')
    t=plain(t)
    offers,refuse,soft,clear,S=judge(t)
    offers=[s for s in offers if real_offer(x['title'],s)]
    if not listed and not offers:
        return Verdict('no', 'says no, or needs existing work rights', refuse[0][:200]) if refuse else Verdict('', 'not on the official list, and no offer in the ad')
    if not placeok(x):
        return Verdict('', 'location not confirmed in the country')
    hard=[s for s in refuse if re.search(r'sponsor|visa (is )?not|no visa|visum|box',s,I)]
    if hard or (refuse and not offers): return Verdict('no', 'says no, or needs existing work rights', (hard or refuse or [clear or ''])[0][:200])
    if re.search(r"(only available to|sponsorship is only|only (able to )?sponsor)[^.\n]{0,80}(candidates|those|applicants)[^.\n]{0,60}(who|already|currently)|currently hold a skilled worker visa issued before",t,I): return Verdict('no', 'says no, or needs existing work rights', (hard or refuse or [clear or ''])[0][:200])
    hm=re.search(r"(?<![\d.])(\d{1,2}(?:\.\d+)?)\s*(?:hours|hrs)\s*(?:per|a|each)\s*week",t[:2500],I)
    if (hm and 3<=float(hm[1])<30) or re.search(r"job[- ]share|term[- ]time only",x['title'],I): return Verdict('', 'part-time (hours stated in ad)')
    if not (x['company'] or '').strip(): return Verdict('', 'no employer name')
    if re.search(r"relocat\w* to (Australia|New Zealand|Saudi|Riyadh|Dubai|the UAE|Qatar|Canada|the US\b|the USA)|make the move to (Australia|New Zealand)",x['title']+' '+t[:1500],I): return Verdict('', 'ad text places the job in another country')
    if re.search(r"must already have (it\b|the right|right to work|work authori)",t,I): return Verdict('no', 'says no, or needs existing work rights', (hard or refuse or [clear or ''])[0][:200])
    if re.search(r"(contract type|contract|position type|employment type)\s*[:\-]\s*(temporary|fixed)|temporary (for|until|post)|\btemporary\b.{0,20}\b(months?|year)\b",t[:2000],I): return Verdict('', 'temporary or short contract (in ad text)')
    if re.search(r"\bour client\b|on behalf of (our|a) client|we are recruiting (for|on behalf)",t[:1500],I): return Verdict('', 'staffing agency (from ad text)')
    if not offers and re.search(r"(^|\n)\W{0,6}((a |an )?(legal |full |valid |existing )?(right|eligibility|authori[sz]ation|permission) to work in (the )?(UK|United Kingdom|Ireland|Netherlands|EU)( is required| required)?\.?|must be (legally )?(eligible|authori[sz]ed|entitled) to work[^\n]{0,40})\s*(\n|$)",t,I): return Verdict('no', 'says no, or needs existing work rights', (hard or refuse or [clear or ''])[0][:200])
    if re.search(r"(\b\d{1,2}|six|nine|twelve)[- ]months?\s+(fixed[- ]term|FTC\b)|initial \d{1,2}[- ]months?\s+(fixed|contract)",t,I) or re.search(r"\bfellowship\b",x['title'],I): return Verdict('', 'temporary or short contract (in ad text)')
    if re.search(r"Worker Sub-Type\W{0,3}Fixed Term|contract type\W{0,5}fixed",t,I): return Verdict('', 'temporary or short contract (in ad text)')
    if re.search(r"\b\d{1,2}[- ]months? (assignment|contract)",x['title'],I): return Verdict('', 'temporary or short contract (in ad text)')
    if not offers and re.search(r"already (living|residing|based) in the Netherlands",t,I): return Verdict('no', 'says no, or needs existing work rights', (hard or refuse or [clear or ''])[0][:200])
    if re.search(r"temporary (program(me)? )?position",t,I): return Verdict('', 'temporary or short contract (in ad text)')
    if clear: return Verdict('no', 'security clearance, or nationals only', (hard or refuse or [clear or ''])[0][:200])
    if re.search(r"(fixed[- ]term|temporary) (contract|position|role)|maternity (leave )?cover|(\b[1-9]|1[01])[- ]month (contract|fixed|ftc)|\bFTC\b|zero[- ]hours",t[:3000],I): return Verdict('', 'temporary or short contract (in ad text)')
    if re.search(r"fixed[- ]term|sessional|maternity cover|secondment|zero[- ]hours",x['title']+' '+t[:700],I) and not re.search(r"permanent (or|and|/) ?fixed|fixed[- ]term (or|and|/) ?permanent",t[:700],I): return Verdict('', 'temporary or short contract (in ad text)')
    m=re.search(r"(?:role|position|job) (?:is|will be) (?:based|located) (?:in|at) ([^.\n]{0,60})|(?:our|join (?:our|the)) (Adelaide|Sydney|Melbourne|Perth|Brisbane|Canberra|Auckland|Riyadh|Dubai|Doha|Abu Dhabi|Toronto|Hong Kong|Singapore)\b[^.\n]{0,20}(?:team|office)",t,I)
    if m:
        g=m[1] or m[2]
        if re.search(ELSE+r"|adelaide|melbourne|perth|brisbane|canberra|auckland|riyadh|doha",g,I) and not re.search(CITY[cc],g,I): return Verdict('', 'ad text places the job in another country')
    if offers:
        return Verdict('yes', 'the ad offers sponsorship', quote(offers[0]))
    if x['field'] == 'dental':
        return Verdict('maybe', 'most dentists here are self-employed, so only an offer counts')
    if not x['soc']:
        return Verdict('maybe', 'not a professional job title, or its text was not read')
    if len(t)<600:
        return Verdict('maybe', 'ad text too short to check')
    p=pay(t,CUR[cc],x['salary_min'],x['salary_max'],x['salary_currency'],x['salary_period'])
    n=need(x,x['company'] or '')
    if p and p[1]<n:
        return Verdict('', 'stated pay below the visa rate')
    if not p or p[0]<n:
        return Verdict('maybe', 'pay range only partly reaches the visa rate' if p else 'pay not stated')
    return Verdict('likely', 'official list and pay', pay=(int(p[0]), int(p[1])), rate=int(n))


def _permits(names, official):
    return sum(int(n) for name in names for n in re.findall(r':\s*(\d+)', official.detail.get(name, '')))


def evidence(x, v, official):
    """(the proof in plain words, a caution to print with it)."""
    cc, sign, low, rate = x['cc'], {'GB':'£','IE':'€','NL':'€'}[x['cc']], v.pay[0], v.rate
    if cc == 'GB':
        return f'The employer is licensed to sponsor Skilled Worker visas, and the lowest pay in the ad ({sign}{low:,}) meets the visa rate for this type of job ({sign}{rate:,})', ''
    if cc == 'IE':
        n = _permits(x["official"], official)
        return f'The employer was issued {n:,} work permit{"" if n == 1 else "s"} from {official.period}, and the lowest pay in the ad ({sign}{low:,}) reaches a work permit minimum ({sign}{rate:,})', ''
    over30 = 6168*12*1.08
    if low >= over30:
        return f'The employer is a recognised sponsor, and the lowest pay in the ad ({sign}{low:,}) meets the 2027 skilled migrant rate at any age', ''
    return f'The employer is a recognised sponsor, and the lowest pay in the ad ({sign}{low:,}) meets the 2027 skilled migrant rate for people under 30', 'The lowest pay in the ad meets the visa rate only for people under 30'
