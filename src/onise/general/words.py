"""The wording rules for general (non-health) US jobs.

Every rule here was tested on the first US list (22 and 23 December 2026: 43,573 jobs, read against samples by hand)
and copied from those scripts unchanged. Change one only with a test for the ad that made you change it.
"""
import re

# web code, to be taken out of an ad. A "<" on its own is the ad's own text ("travel <5%", "< 2 years"): it must never take the words after it along
TAG = re.compile(r"<!--.*?-->|</?[a-z!?][^<>]*>", re.I | re.S)

# ---- job titles

# a title that refuses by itself: "Engineer (does not qualify for immigration support)", "Engineer | US Citizens & Green Card Holders Only", "Director (U.S. Citizen)"
TITLE_REFUSES = re.compile(r"\b(no|not|without|unable to)\b[^|]{0,30}\b(immigration|visa|h-?1b|work permit)s? (support|sponsorship|assistance)|\bno (visa |h-?1b )?sponsorship\b"
                           r"|(u\.?s\.?a?|united states) citizens?\b[^|]{0,40}\bonly\b|\(\s*(u\.?s\.?a?|united states) citizen(s|ship)?( only| required)?\s*\)", re.I)

# never a sponsored job, or an ad that already says who it is for
BLOCKED = re.compile(r"\b(interns?|internships?|co-?ops?|student (worker|assistant|employee)|graduate assistant|substitutes?|volunteers?|apprentices?|adjunct|part[- ]?time|prn|per diem|seasonal|temporary|temp|talent (pool|community|network)|pooled?|future opportunit\w*|general application|expression of interest|0?\.\d+ ?fte|usc|w2|c2c|gc|clearance|cleared|ts/sci|secret|hourly)\b", re.I)

# internships, temporary, part-time and contract posts
TEMPORARY = re.compile(r"\b(intern(ship)?|co-?op|adjunct|part[- ]time|temporary|temp|seasonal|contract(or)?|hourly|talent (pool|community)|speculative|fixed[- ]term|ftc|volunteer)\b", re.I)

# day-rate, seasonal and open applications, and care jobs the health rule misses
TEMPORARY_MORE = re.compile(r"per[- ]diem|summer 20\d\d|dentists?\b|periodont|\bseasonal\b|immediate start|open application|clinician|therapist", re.I)

# health jobs: these belong to Sponsored Nurse
HEALTH = re.compile(r"\b(nurs\w*|rn|lpn|cna|midwi\w*|physician|doctor|psychiatr\w*|psycholog\w*|therap\w*|pharmac\w*|radiograph\w*|radiolog\w*|cardiolog\w*|[a-z]*ologist \(?m\.?d|surgeon|surgery|dentist|dental|endodont\w*|orthodont\w*|\w*(neur|ur|onc|gastroenter|nephr|endocrin|hemat|pulmon|pathol|dermat|electrophysi|anesthesi)olog\w*|hospitalist|clinician|clinical|dietitian|paramedic|optometr\w*|medical (director|assistant|office|technologist)|behavior analyst|social worker, licensed|care coordinator|support worker|occupational|speech|audiolog\w*|obstetric\w*|pediatric\w*|patient)\b", re.I)

# nurses and other care staff by their short names, in capitals only: "ICU RN", "NP/PA", "APRN - Outpatient". LNP, SNP, CNP and PAC are other things,
# and NP is also a national park or a plant: not in the title of an engineer, an officer, a housekeeper ...
HEALTH_SHORT = re.compile(r"(?<![\w&])(NPs?(-(C|BC))?|APRNs?|ARNPs?|CRNPs?|CRNAs?|FNPs?(-(C|BC))?|PMHNPs?(-BC)?|AGACNPs?|AGPCNPs?|AGNPs?|ACNPs?|NNPs?|RNs?|RPNs?|LPNs?|LVNs?|PA-C)(?![\w&]|-(hard|complete|\d))"
                          r"|(?i:\badvanced? practice (provider|practitioner|clinician|nurse)s?\b)")
NP_ALONE = re.compile(r"\bNPs?\b")
NOT_NURSING = re.compile(r"\b(engineer|technician|officer|security|worker|agent|host\w*|housekeep\w*|laundry|custodia\w*|groundskeep\w*|audit\w*|server|wait staff|driver|cook|chef|cashier"
                         r"|guide|ranger|retail|maintenance|mechanic|electrician|operator|accountant|developer|analyst|national park)\b", re.I)

# a HEALTH title with one of these is a care job ...
CARE = re.compile(r"nurs(e|ing)\b|\brn\b|physician|therapist|psychiatr|psycholog|counsel|professor|instructor|lecturer|clinical (specialist|fellow|social|therap|pharmac)|surgeon|pharmacist|social worker|behavior|\bbcba\b|support worker|dentist|hospital services|\bmd\b|clinician|veterinar", re.I)

# ... and one with only these is not ("Clinical Data Engineer")
LAB_OR_DATA = re.compile(r"engineer|software|scientist|statistic|programm|developer|data |supply chain|marketing|analytics|inventory|regulatory|post-?\s?doc|research (fellow|associate|assistant|analyst|coordinator|technician)|clinical (research|trial|data|operations|supply|study)|product manager|designer|architect", re.I)

# vets
VET = re.compile(r"\bvet(s|erinary|erinarian)?\b", re.I)

# behaviour analysts
BEHAVIOUR = re.compile(r"behavior analyst|\bbcba\b|\brbt\b", re.I)

# teaching posts that are really clinical
MEDICAL_TEACHING = re.compile(r"(professor|faculty|instructor).*(family|internal|emergency) medicine|(family|internal|emergency) medicine.*(professor|faculty)|find your calling", re.I)

# bank branch and shop-floor jobs (the filings under the same names are for head-office jobs)
BRANCH = re.compile(r"\b(associate|relationship|personal|universal|client|licensed|private client|business relationship) banker|\bteller|\b\d\d\+? (hours|hrs)\b|^(sr\.? |senior |lead )?tech(nician)? (i|ii|iii|iv|\d)\b|equipment maint|\bcashier|\bbarista|crew member", re.I)

# titles the title model gets wrong: never listed on an estimate alone
MODEL_WRONG = re.compile(r"technician|mobile expert|technical expert|mechatronics (&|and) robotics tech\b|(executive|administrative) assistant|superintendent|\bsupervisor\b|\binspector\b|warehouse coordinator|tesla advisor|\bclerk\b|\boperator\b|fulfillment specialist|account (manager|executive)|sales (manager|representative|associate)|data labeling|operations lead\b|maintenance planner|electrician|merchandis|lecturer pool|instructor pool", re.I)

# a filing reference in the title: a paperwork ad for someone who already has the job
CARD = re.compile(r"\b[A-Z]{3,5}\d{4,}(\.\d+)?\b(?=\W*$)|\bAMZ ?\d+|\bADBL ?\d+|multiple positions|\((REF|req)[^)]*\d")

# employers whose titles name the subject ("Assistant Professor of Chemistry")
ACADEMIC = re.compile(r"universit|college|institute|laborator|academ|school of|^UC |UCLA|caltech|hospital|research|observator|museum|fred hutch|salk|scripps|dana", re.I)

# academic titles the subject rule may match
ACADEMIC_TITLE = re.compile(r"postdoc|post doc|professor|scientist|specialist|researcher|lecturer|instructor|analyst|investigator|scholar", re.I)

# academic titles it may not
ACADEMIC_NOT = re.compile(r"surg|medicine|medical|clinic|nurs|patient|hospital|physician|psychiatr|pediatr|radiolog|anesth|cardio|oncolog|neurolog|patholog|dermat|ophthal|orthop|urolog|obstet|gynec|dent|pharmac|veterinar|fellowship|resident|pool\b|part.?time|adjunct|temporary|visiting|student|animal|social work|therap|hospice|palliative|emergency|athletic|coach", re.I)

# postdoctoral posts
POSTDOC = re.compile(r"post-? ?doc", re.I)


# ---- employers

# staffing, outsourcing and recruiting firms
STAFFING = re.compile(r"teksystems|collabera|mindlance|infojini|idealforce|softnice|lancesoft|tekwissen|bcforward|eitacies|droisys|idexcel|technogen|testingxperts|bluestone|rxcloud|staffing|recruit|talent|randstad|adecco|manpower|kforce|insight global|robert half|hays|michael page|alten|consultancy services|collabera|apex systems|judge group|experis|actalent|aerotek|diverse lynx|net2source|artech|pyramid consulting|us tech solutions|compunnel|intelliswift|axelon|cynet|saxon global|xoriant|nityo|georgia it|vdart|e-?solutions|tech mahindra|spectraforce|ampcus|22nd century|russell tobin|hcltech|hirekeyz|reqroute|rangam|clera\b|embedding vc|prachub|provider finder|esrhealthcare|dfbooking|cross border talents|veterinary staff|referrals only|addison kenway|landoffer|vorkis|hfbac|hireots|icreatives|talentheed|jeffreym|kanini|deloitte global services|military, veterans|orion placement|jobskey|3h partners|xad tech|velenosi|naijalux|cinter career|bright vision|nexifox|vs tech|veracity ventures|think zone|premier global|dhd consult|glot\b|executive search|shanghai|deep ocean|eurobusiness", re.I)

# more of them
STAFFING_MORE = re.compile(r"actalent|wipro|teksystems|birlasoft|hexaware|^hcl\b|yash tech|stefanini|tcc solutions|egrove|precise software|^turing$|mercor|nexus it|infotek|infotech|ntt data business|volantsoft|startekk|mak tech|strategic data systems|domino'?s$|sandbox comp|purdue polytechnic|cognizant|tata consult|infosys|mphasis|capgemini|ltimindtree|randstad|crossing hurdles|braintrust|toptal", re.I)

# more of them, by how the name starts
STAFFING_START = re.compile(r"^(shrive tech|mi softech|zenith infotek|hexaware|dataeconomy|eai tech|techstra|cloudscouts|donato|ensisinfo|r4 it|new era tech|saama|gap solutions|diversified services|vyusoft|miracle software|sovereign tech|tachyon|osi digital|infosys|fulcrum digital|infocusp)", re.I)

# names several unrelated companies use
SHARED_NAME = re.compile(r"^(peloton|tesla laboratories|vs tech|numeric|triumph|mirage|known|atlas|unify|nimble|people inc|cornerstone|gamma|forward|axiom|pax|kairos|authentic|gap international|upgrade resources|vertex software|n1|galileo|the zebra|csc|apollo|indigo|clarity|ascend|aura|mango|sumitomo\b(?! pharma)|stellar|rsa|orbit|asana partners|velera|cooper ai|iris|ares corporation|render)\b", re.I)

# public universities and agencies in states that have paused new H-1B hiring (Texas, Florida)
PAUSED = re.compile(r"^TAMUS|texas a ?& ?m|tarleton|university of texas|^UT (health|southwestern|austin|dallas|arlington|san antonio)|MD anderson|university of north texas|\bUNT\b|texas (tech|state|woman|southern)|university of houston|sam houston|lamar university|stephen f\.? austin|midwestern state|texas department|state of texas|(university of (south|north|central|west) florida|^university of florida|florida (state|atlantic|international|gulf coast|a ?& ?m|polytechnic)|new college of florida)", re.I)

# private employers PAUSED would catch
NOT_PAUSED = re.compile(r"texas instruments|southwestern university$", re.I)


# ---- places

# a place outside the US
ABROAD = re.compile(r"\b(canada|toronto|montreal|vancouver|ontario|, on\b|, bc\b|, qc\b|london|united kingdom|, gbr?\b|england|ireland|dublin|germany|berlin|munich|france|paris|spain|madrid|poland|india|bangalore|bengaluru|hyderabad|korea|japan|tokyo|singapore|australia|sydney|mexico|brazil|israel|tel aviv|china|shanghai|europe|emea|apac|netherlands|amsterdam|switzerland|z[uü]rich)\b", re.I)

# a US place
US_PLACE = re.compile(r"\b(usa?|u\.s\.a?|united states|america)\b|, [A-Z]{2}\b(?<!ON)(?<!BC)(?<!QC)")

# more US places
US_PLACE_MORE = re.compile(r"united states|\busa\b|\bus\b|u\.s\.|san francisco|new york|seattle|chicago|atlanta|los angeles|denver|palo alto|austin|dallas|boston|minnesota|california|texas|washington|\boh-|san jose|\bma\b|\bny\b|, ?[A-Z]{2} ", re.I)

# countries and big cities outside the US
FOREIGN = re.compile(r"\b(united arab emirates|dominican republic|united kingdom|great britain|south africa|saudi arabia|philippines|el salvador|afghanistan|new zealand|switzerland|netherlands|uzbekistan|costa rica|luxembourg|kazakhstan|azerbaijan|bangladesh|sri lanka|indonesia|australia|argentina|lithuania|nicaragua|luxemburg|hong kong|venezuela|guatemala|singapore|honduras|paraguay|colombia|thailand|ethiopia|cambodia|portugal|botswana|malaysia|cameroon|tanzania|bulgaria|slovenia|zimbabwe|scotland|pakistan|slovakia|finland|belarus|germany|hungary|england|bolivia|senegal|denmark|türkiye|albania|nigeria|ukraine|croatia|czechia|tunisia|romania|jamaica|austria|morocco|bahrain|algeria|armenia|ecuador|ireland|uruguay|belgium|vietnam|estonia|iceland|zambia|sweden|serbia|norway|greece|mexico|russia|canada|israel|méxico|taiwan|brazil|angola|kuwait|cyprus|france|rwanda|brasil|panama|latvia|poland|bosnia|turkey|uganda|europe|macau|latam|czech|india|nepal|china|ghana|malta|ivory|kenya|spain|korea|italy|chile|japan|egypt|qatar|apac|emea|iraq|oman|peru|uae|uk|prague|kuwait city|bogot[aá]|toronto|vancouver|montreal|montréal|calgary|ottawa|bangalore|bengaluru|hyderabad|pune|noida|gurgaon|gurugram|mumbai|chennai|new delhi|tokyo|seoul|shanghai|beijing|shenzhen|hsinchu|taipei|tel aviv|munich|münchen|berlin|warsaw|krakow|kraków|amsterdam|zurich|zürich|sydney|melbourne vic|são paulo|sao paulo|guadalajara|monterrey|buenos aires|makati|manila|ho chi minh|kuala lumpur|penang|dubai|abu dhabi|riyadh|doha|bucharest|budapest|brno|lisbon|barcelona|madrid|stockholm|copenhagen|helsinki|oslo)\b", re.I)

# Canadian provinces
CANADA = re.compile(r"\b(AB|BC|MB|NB|NL|NS|ON|PE|QC|SK),? ?(CA|CAN|Canada)\b|^(ON|QC|BC|AB),CA$")

# US states and cities, as job ads write them
US_PLACE_WIDE = re.compile(r"\b(usa?|u\.s\.a?|united states|estados unidos|california|texas|new york|new jersey|new mexico|washington|massachusetts|virginia|georgia|florida|illinois|pennsylvania|michigan|ohio|colorado|oregon|arizona|carolina|minnesota|wisconsin|connecticut|maryland|missouri|indiana|tennessee|nevada|utah|iowa|kansas|kentucky|louisiana|alabama|oklahoma|nebraska|idaho|maine|delaware|rhode island|new hampshire|vermont|montana|wyoming|arkansas|mississippi|alaska|hawaii|dakota|san francisco|sf|ssf|seattle|sea|chicago|atlanta|los angeles|denver|palo alto|austin|dallas|boston|nyc|san jose|redwood city|ashburn|richmond hill)\b|,\s*(AL|AK|AZ|AR|CA|CO|CT|DE|DC|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)\b|^ *(AL|AZ|CA|CO|CT|DC|FL|GA|ID|IL|IA|KY|LA|MD|MA|MI|MN|MO|NE|NV|NH|NJ|NM|NY|NC|OH|OR|PA|SC|TN|TX|UT|VA|WA|WI) ?-", re.I)


# ---- the ad's words: refusals

# sentences worth reading
KEY = re.compile(r"sponsor|\bvisas?\b|work authori[sz]ation|authori[sz]ed to work|right to work|eligib\w+ to work|citizen|clearance|permanent resident|u\.?s\.? persons?\b|green card|h-?1b|immigration|security (vetting|check)|\bSC\b|\bDV\b|national(ity|s)\b|export control|\bITAR\b", re.I)

# a sentence about visas or sponsorship ...
TOPIC = re.compile(r"(visa|immigration|employment|work[- ]authori[sz]ation|h-?1b|now or in the future|this (role|position|job)|certificate of|skilled worker)[^\n]{0,120}sponsor|sponsor\w*[^\n]{0,120}(visa|immigration|work authori[sz]ation|h-?1b|employment|this (role|position|job)|in the future)|\bvisas?\b|\bh-?1b\b|work permit", re.I)

# ... that says no ...
NEGATIVE = re.compile(r"\bnot\b|n['’]t\b|\bunable\b|\bunavailable\b|\bno\b|\bnever\b|\bwithout\b|\bineligible\b|\bcannot\b|if you will need", re.I)

# ... unless it is one of these
NEGATIVE_SOFT = re.compile(r"guarantee|every (role|candidate)|may not (meet|be)|currently have the right|not limited to|without regard|whether or not|responsib|discriminat", re.I)

# the applicant must already have the right to work
EXISTING_RIGHTS = re.compile(r"only (employ|hire|consider)[^\n]{0,60}(authori[sz]ed|eligible) to work|support future h-?1b sponsorship at this time|right to work in the uk[^\n]{0,30}(is )?(essential|required)|legal right to work in the uk when|must (be|have)[^\n]{0,40}(authori[sz]ed to work|work authori[sz]ation|right to work)|position is not open to|aukus|work authori[sz]ation:? *(u\.?s\.? citizen|usc|gc)|10 cfr part 810|lawful permanent resident|possess u\.?s\.? citizenship|u\.?s\.? citizens? *$|itar compliance|^\W*(existing |valid |the )?right to work in the uk\W*$", re.I)

# more ways of refusing
REFUSES = re.compile(r"already have (a )?work authori|already in possession|not open to sponsor|offered exclusively for|permanent work authori|^\W*us work authori[sz]ation is required|indefinite right to work|lived in the us|non-dual|transfer their active visa|transfers on a case|only independent visa|if you are a us citizen|authori[sz]ed to work in the (us|u\.s\.|united states)( and start|\W*$)|legal right to work in the job location|client-mandated|citizenship (preferred due|will be verified|verification|requirement for)|citizenship due to|citizenship-based|f-1 student visa including|not guaranteed|limited to certain roles|case-by-case basis based on|(cannot|unable to|not able to|will not|do(es)? not|won't|can't|not) (currently )?(be able to )?(offer|provide|sponsor|support|pursue)[^.]{0,50}(sponsorship|visa|work authori)|not eligible for[^.]{0,30}(sponsorship|visa)|without[^.]{0,40}sponsorship|without (the |any )?(need|requirement|requiring|needing)[^.\n]{0,90}sponsorship"
                     r"|not (currently |presently )?open (to|for) (an? |any )?((employment|work|visa|immigration|h-?1b) ){0,2}sponsor"
                     r"|declines? to (offer |provide )?((employment|work|visa|immigration|h-?1b) ){0,2}sponsor"
                     r"|(requir|need)(e|es|ing) ((employment|work|visa|immigration|h-?1b) ){0,2}sponsorship[^.\n]{0,30} (not|cannot) (be |being |currently )*(considered|accepted|eligible)", re.I)

# sentences REFUSES reads wrongly
REFUSES_NOT = re.compile(r"no citizenship requirement|every role|not every|successfully sponsor", re.I)

# more ways of refusing, always right
REFUSES_MORE = re.compile(r"not in a position now,? n?or in the future|not open to sponsorship|no (relocation or |visa |immigration )?sponsorship (is |will be )?(offered|available|provided)|not eligible for immigration work auth|does not offer (u\.?s\.? )?(work|visa|immigration) sponsorship|only applicants who are legally authori[sz]ed|must already possess the appropriate visa|fully authori[sz]ed to work for any client|who are currently authori[sz]ed to work in the united states|remote roles are not eligible for|moratorium|not be sponsored|does not now,? or in the future|maintain (that )?valid work auth|(u\.?s\.?|united states) citizenship is (a )?(required|requirement)|^\W*(u\.?s\.?|united states) citizen(ship)?(\s*[•·;]|\W*$)", re.I)

# citizens only, or a security clearance
CITIZENS = re.compile(r"(must be|be) (an? )?(u\.?s\.?|united states|american) (citizen|person|national)|(u\.?s\.?|united states) citizen(ship)?\b(?!ship and immigration)[^.\n]{0,40}(is |are )?(required|only|mandatory|must)|requires?[^.\n]{0,40}(u\.?s\.?|united states) (citizen|person)|(only )?(u\.?s\.?|united states) citizens? (and|or|/|,)[^.\n]{0,40}(permanent resident|green card)|citizenship (is )?required|(active|current|obtain|maintain|hold|secret|ts/sci|top secret|security|dod|public trust|q|l)[^.\n]{0,40}\bclearance\b|\busc\b ?(/|or|and|only)|only (w2|gc|usc)|\bITAR\b[^.\n]{0,160}(u\.?s\.? person|citizen|permanent resident)|u\.?s\.? persons?[^.\n]{0,120}(ITAR|export)", re.I)

# words that show CITIZENS is really about the applicant
CITIZENS_ABOUT = re.compile(r"security|secret|public trust|ts/|citizen|persons?\b|cjis|polygraph|proof of|permanent|clearance required|national|federal|government", re.I)

# other clearances
CITIZENS_NOT = re.compile(r"law enforcement, requires security clearance|conflicts of interest clearance|occupational health provider|electrical clearance|customs clearance|clearance envelopes", re.I)

# open only to citizens and green card holders
CITIZENS_OR_GREEN_CARD = re.compile(r"must be (a |an |either )*(\(?i\)? ?)?(a )?(u\.?s\.?|united states) (citizen|person)[^.\n]{0,30},? ?\(?ii\)|must be a[^\n]{0,40}citizen or national, \(ii\)", re.I)

# wording used only in paperwork ads for an existing worker
PAPERWORK = re.compile(r"(must|please) (reference|specify|indicate|cite) (the )?(job|req|position)[^.\n]{0,25}(code|number|#|id|no|title)|(?<!e)(?<!e-)\bmail (your |a )?(resume|cv)s? to|(resume|cv) to[^\n]{0,60}(reference|indicate)[^\n]{0,20}(job|req)|any applicant who is interested in this position may apply|employer will accept (a|any) (suitable|combination)|employee referral (incentive |award )?program\.|\bto apply:? e?-?mail (cv|resume)|reference the job title of the role and requisition|any individual may provide documentary evidence", re.I)


# ---- the ad's words: offers

# a clear offer of a work visa, said about the job or by the employer about itself
OFFERS = re.compile(r"\bwe (do |can |will |are able to |are happy to |also )?(currently |also )?sponsor (work |employment |skilled worker )?visas?|do sponsor[^\n]{0,60}visas?|(visa|immigration|h-?1b|h-?2b|j-?1|work permit|skilled worker|employment)[^.\n]{0,25} sponsorship[^.\n]{0,30}\b(available|yes|offered|provided)\b|\b(offer|offers|provide|provides|offering|providing)\b[^.\n]{0,25}(visa|immigration|h-?1b|h-?2b|green card|skilled worker)[^.\n]{0,15}\b(sponsorship|support|assistance)|every reasonable effort to get you a visa|eligible for immigration sponsorship\W*yes|visa (support|sponsorship)( support)? (will be |is |are )(provided|available)|\b(will|can|able to|happy to|open to|willing to) (consider )?sponsor(ing)?[^.\n]{0,60}\b(visa|h-?1b|work authori[sz]ation|employment authori[sz]ation|immigration|green card|permanent residen)|certificate of sponsorship[^.\n]{0,30}(available|offered|provided)|sponsorship (is )?available (for|to)[^.\n]{0,40}(this|candidates|applicants|role|position|right|qualified|eligible|successful)|^\W*(visa|h-?1b|h-?2b|immigration|work visa) (sponsorship|support|assistance)( available)?\W*$|with visa sponsorship", re.I)

# a sentence OFFERS would read wrongly
OFFERS_NOT = re.compile(r"\bnot\b(?! guarante)|\bunable\b|no longer|\bno\b|\bnone\b|cannot|can't|\bunavailable|\bwithout\b|n['’]t\b|may be limited|certain (positions|roles)|limited to certain|case[- ]by[- ]case|transfer|\bif\b[^.\n]{0,30}(requir|need)[^.\n]{0,40}(not|unable)|clearance|exclusively|student|event|client'?s? visa|assist clients|applicants must|do you|will you|would you|require[sd]?\b[^.\n]{0,30}sponsorship\?", re.I)

# a hedged offer: not counted as an offer
OFFERS_SOFT = re.compile(r"\b(may|might|could|possible|potential)\b|limited|unlikely|only able|internal|already (in|residing)|currently (hold|residing)|select (positions|roles)|some (roles|positions)|specific positions|depends|medical card|\bcdl\b|licens|certification|on behalf|workflow|coordinat|chinese|australia|transfer|\bnew visa sponsorship\b|training in|consider(ed)? (offering|for the)|romania|current(ly)? .{0,20}valid|constantin|international transport|guernsey|issued before|occasional", re.I)

# the title of an ad for no job in particular: "Don't see your role?", "General Application", "Future Opportunity"
NO_OPENING = re.compile(r"\b(do|did|can|could)(n['’]?t| not) (see|find)\b|\b(can['’]?t|cannot|not) (see(ing)?|find(ing)?) (your|the|a|an|what)\b"
                        r"|\b(open|general|spontaneous|speculative|unsolicited|initiative) applications?\b(?! (engineer|developer|scientist|specialist|support|security|platform))"
                        r"|\binitiativ\w*bewerbung\w*|\bfutures? (opportunit\w*|openings?|vacanc\w*|roles?|positions?)\b|\bcandidatures? spontanées?\b|\bspontanansök\w*"
                        r"|\buopfordret\w*|\bopen sollicitatie\b|\btalent (pool|community|network)\b|\bexpressions? of interest\b|\bgeneral interest\b", re.I)

# an agency filling a job for a client, or contract work
AGENCY = re.compile(r"\bour client,? (is|has|seeks|requires|needs|are|,|[A-Z][a-z]+ (is|has))\b|client is (looking|seeking)|corp[- ]?(to|2)[- ]?corp|\bc2c\b(?!\W+inter)|w-?2 (only|contract|candidates)|contract[- ]to[- ]hire|\b\d+\+?[- ]months? (contract|assignment)|(freelance|contract) (role|position)|inside ir35|umbrella company|\bday rate\b|zero hours", re.I)

# may be an agency: AGENCY decides
AGENCY_MAYBE = re.compile(r"\bour (direct |end )?client\b|\bon behalf of (our|a) client|\bc2c\b|corp[- ]to[- ]corp|\bw2 (only|contract|candidates)|contract to hire|third[- ]part(y|ies) (candidates|recruit)|duration:? ?\d+\+? ?months", re.I)

# temporary work, by the ad
TEMPORARY_AD = re.compile(r"inside ir35|outside ir35|\bday rate\b|umbrella company|\bfreelance\b|variable hours|hourly paid|sessional|zero hours|\badjunct\b", re.I)

# temporary work, by the title
AGENCY_TITLE = re.compile(r"adjunct|freelance|per diem|sessional", re.I)

# sentences kept with the job
WORDING = re.compile(r"sponsor|\bvisas?\b|authori[sz]ed to work|work authori[sz]ation|right to work|citizen|\bh-?1b\b|green card|security clearance|export control", re.I)

# sentences not worth keeping
WORDING_NOT = re.compile(r"equal (employment )?opportunit|regardless of|without regard|race, colou?r|protected|executive sponsor|sponsored (health|insurance|benefit|medical)|company[- ]sponsored|employer[- ]sponsored|sponsors? (and|of) (events|the)|citizenship status|e-verify", re.I)

# a question or label with an answer: "Visa sponsorship: Yes"
BOX = re.compile(r"((?:sponsorship|\bvisas?\b|h-?1b)[^.?:]{0,45}[?:])\s*[-–]?\s*(no\b|not\b|none\b|n/a\b|yes\b|unavailable|ineligible|available\b|eligible\b)([^.]{0,50})", re.I)


# ---- titles too general to match on their own

# the same title covers many jobs ("Manager"): needs the full title to point to one occupation
GENERAL_TITLES = {
    "administrator", "advisor", "analyst", "assistant", "assistant engineer", "assoc director",
    "associate", "associate consultant", "associate director", "associate engineer", "associate manager", "associate principal",
    "avp", "avp tech", "consultant", "consulting engineer", "coordinator", "dir",
    "director", "distinguished engineer", "engineer", "engineer eng", "engineer lead", "engineering associate",
    "engr", "fellow", "graduate engineer", "head", "health", "inspector",
    "lead", "lead analyst", "lead associate principal", "lead engineer", "manager", "managing consultant",
    "mgr", "officer", "operations", "package consultant", "package specialist", "partner",
    "principal", "principal analyst", "principal consultant", "principal engineer", "product specialist", "professional",
    "program assistant", "representative", "research", "senior associate", "senior engineer", "specialist",
    "staff", "supervisor", "team manager", "technician", "technologist", "trainee",
    "vice president", "vp",
}

# more of them
GENERAL_TITLES_MORE = {
    "advisory", "assistant vice president", "associate banker", "audit", "banker", "consulting",
    "corporate vice president", "data", "distinguished", "engineering", "executive assistant", "executive director",
    "finance", "global head", "intermediate", "lead director", "managing director", "marketing",
    "product", "product associate", "professional services", "program", "project", "quality",
    "sales", "security", "senior director", "software", "specialist ii", "strategy",
    "tech", "technical", "technical manager", "technology", "tiktok shop",
}


# ---- looking after a building is hourly work, whatever its title says ("Building Engineer" at a property company)

# property and building-services companies ...
UPKEEP_FIRM = re.compile(r"\b(cbre|jll|jones lang|cushman|colliers|abm|sodexo|aramark|c&w services|iss)\b", re.I)

# ... and their titles for it
UPKEEP_THERE = re.compile(r"^\W*((senior|sr\.?|lead|chief|assistant|night|overnight) )*(building|bldg|mobile|hvac|stationary|facilit(y|ies)|maintenance|operating|shift|chief) engineer\b", re.I)

# titles for it anywhere; used only when the type of job was estimated from the title
UPKEEP = re.compile(r"^\W*((senior|sr\.?|lead|chief|assistant) )*(building|bldg|stationary) engineer\b(?! ?[-,]? ?(structur|mechanical|electrical))|^\W*chief engineer\W*$|data cent(er|re) (regional )?chief engineer|chief engineer,? data cent(er|re)|data cent(er|re) engineering operations.*\bchief\b|\bchief engineer\b.*\bDCEO\b", re.I)
