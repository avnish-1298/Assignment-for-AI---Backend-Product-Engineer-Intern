"""Event type, status and corrections, from words in the text."""
import re
from collections.abc import Sequence

STAFF = (r"(?:jobs?|posts|workforce|staff|positions|roles|employees|workers|headcount|people|personnel|"
         r"crew|drivers|pilots|engineers)")
# Up to five words of an object, not running on to another party ("coal from a company").
OBJECT = r"(?:(?!(?:from|to|for|by|with|of)\b)[\w'&-]+[\s,]+){0,5}?"
BUSINESS = (r"(?:stake|firm|company|maker|start-?up|business|rival|subsidiary|chain|operator|brand|"
            r"unit|division|carrier|lender|retailer|manufacturer|producer|competitor|studio|mill|hospital|"
            r"hotel|bank|brewery|clinic|publisher|laborator(?:y|ie)|distributor|developer|network|bakery|"
            r"dairy|shipyard|supplier|venture)s?")
NAME = r"(?-i:(?:[A-Z][\w'&-]+)(?: [A-Z][\w'&-]+)*)"
BUYERS = (r"(?:customers?|consumers|buyers|shoppers|owners|shops|stores|retailers|dealers|users|parents|"
          r"motorists|households|distributors|pharmacies|hospitals)")
TEAM = (r"(?:team|workforce|newsroom|staff|headcount|ranks|payroll|crew|manpower|personnel)")
METRIC = r"(?:profits?|revenues?|sales|munafa|turnover|income|loss(?:es)?|bikri|kamai|ghaata|ghata|nuksan)"
MOVED = (r"(?:rose|ris(?:es?|en|ing)|up|jump\w*|gr[eo]w\w*|increas\w*|decreas\w*|surg\w+|climb\w*|soar\w*|"
         r"f[ae]ll\w*|down|drop\w*|declin\w*|slip\w*|slump\w*|tumbl\w*|plung\w*|plummet\w*|sank|dip\w*|"
         r"halv\w*|doubl\w*|tripl\w*|widen\w*|narrow\w*|shr[aiu]nk\w*|improv\w*|bad[eh]\w*|gir\w*|ghat\w*|"
         r"kam)")
SHOPS = r"(?:sale|display|shops|stores|shelves|outlets|showrooms|dealers\w*|retailers|the market)"
# Bodies that regulate, and those that only do so when they take one of the ACTIONS.
REGULATOR = r"(?:regulat(?:or|ors|ory)|watchdog|ombudsman|drugs? controller|controller general)"
AUTHORITY = (r"(?:(?:safety|aviation|competition|tax|food|health|port|environment|pollution|securities|"
             r"drugs?|transport|labour|broadcast\w*|telecom|energy|mining|mines|consumer|banking|insurance|"
             r"customs|excise|revenue|home|finance)\b[\w\s]{0,20}\b"
             r"(?:authority|commission|ministry|department|board|agency|tribunal|court)|(?:the|a) (?:central |state |union )?"
             r"(?:ministry|tribunal|court|government))")
OFFICIALS = (r"(?:(?:customs|tax|excise|police|enforcement|revenue|safety|food|drugs?|government|labour)\s+"
             r"(?:officers|officials|inspectors|authorit(?:y|ies)|department|agents|sleuths|investigators)|"
             r"police|inspectors)")
ACTIONS = (r"(?:approv\w+|clear(?:ed|s|ance)|go-?ahead|green light|nod|reject\w*|refus\w+|bann?(?:ed|s)?|"
           r"suspend\w*|inspect\w*|penalis\w+|rul(?:ed|es|ing)|shut|clos(?:ed|es)|revok\w+|question(?:ed|s)|summon\w*|reprimand\w*|"
           r"(?:order(?:ed|s)|allow(?:ed|s)|permit(?:ted|s)|direct(?:ed|s)|instruct(?:ed|s)|told|barred|"
           r"forb(?:ade|idden)) (?!\d)[\w\s]{0,45}\b(?:to|from))")

# In order of precedence within one sentence: "the regulator ordered a recall" is a recall.
TYPES = [(name, re.compile(pattern, re.I)) for name, pattern in (
    ("recall", r"\brecall(?:s|ed|ing)?\b(?! (?:that|the days?|value|how|when))"
               r"|\bwapas (?:bula|mang)\w*|\bcall(?:s|ed|ing)? back\b"
               r"|\b(?:pull(?:s|ed|ing)?|withdr[ae]w(?:s|n|ing)?|tak(?:es?|en|ing)|took)(?: back)?\s+"
               r"(?!(?:from|out|off|back|part)\b)(?!(?:\w+ )?(?:funds?|money|cash|investments?|bids?|"
               r"offers?|shares|stakes?|staff)\b)[^;.]{0,60}?\b(?:off|from)\s+(?:(?:all|its|the) )?"
               rf"{SHOPS}\b"
               rf"|\b(?:being|been|were|was|are) (?:withdrawn|pulled) (?:off|from) (?:\w+ )?{SHOPS}\b"
               # A seller telling those who have the product to give it back or not to use it.
               rf"|\b(?:ask|told|tell|urg|request|advis|instruct|warn|want)\w*\b[^;.]{{0,30}}\b{BUYERS}\b[^;.]{{0,20}}"
               r"\b(?:to return|to (?:bring|send|hand|give) back|to stop (?:using|selling|driving)|not to use|"
               r"to (?:discard|throw away))\b(?!\s+(?:\w+\s+){0,2}(?:forms?|surveys?|calls?|empt(?:y|ies)|votes?)|"
               r"\s*(?:next|on|later|again|to work|tomorrow|soon|in|from|$|[.,;]))"
               rf"|\b{BUYERS}\b[^;.]{{0,40}}\b(?:asked|told|urged|advised)\s+to\s+(?:return|stop using)\b"
               r"|\b(?:being|been|were|was|are) returned (?:over|because|due|after|with)\b"
               r"|\b(?:bazaa?r|market|dukan\w*)\b[^;.]{0,15}\bwapas\b"
               r"|\breplac(?:e|es|ing)\b[^;.]{0,40}\b(?:faulty|defective|unsafe|cracked)\b"),
    ("fire", r"(?<!under )(?<!open )(?<!opened )(?<!cease)\bfires?\b"
             r"(?!-| (?:sale|drill|safety|fight\w*|brigade|alarm|department|extinguish\w*))"
             r"|\bblaze\b|\baag lag\w*|\baag (?:se|ne|mein|me)\b|\bflames\b|\binferno\b|\bgutted\b|"
             r"\bburning\b(?=[^;.]{0,30}\b(?:mill|plant|factory|warehouse|godown|depot|unit|building|store)\b)|\bburn(?:t|ed) down\b"),
    ("layoffs", r"\b(?:lay(?:s|ing)?[ -]?offs?|laid off|job (?:cuts?|losses)|retrench\w*|"
                r"redundanc\w+|downsiz\w+|chhatni)\b"
                r"|\b(?:cut(?:s|ting)?|eliminat\w+|slash\w*|sack\w*|fired|axe[sd]?|(?:do|does|did|doing|done) away with|"
                r"abolish\w*)\b(?! (?:the |its |down )?(?:time|hours|waste|paperwork|travel)\b)[^;]{0,30}"
                rf"\b{STAFF}\b"
                rf"|\b(?:shed(?:s|ding)?|trim(?:s|med|ming)?|reduc(?:e|es|ed|ing)|dismiss(?:es|ed|ing)?)\b"
                rf"[^;]{{0,30}}\b(?:jobs|workforce|staff|employees|workers|headcount)\b"
                rf"|\b(?:workforce|staff|headcount|manpower|job) (?:reductions?|cut(?:s|backs?)?)\b"
                rf"|\blet(?:s|ting)? go (?:of )?[^;.]{{0,25}}\b{STAFF}\b"
                rf"|\blet(?:s|ting)?\b[^;.]{{0,25}}\b{STAFF} go\b(?! (?:home|early|on|to|back|ahead))"
                rf"|\b{STAFF}\b[^;.]{{0,25}}\b(?:be|been|being|were|are) (?:let go|dismissed)\b"
                r"|\blos(?:e|es|ing|t) their jobs\b"
                rf"|\b(?:shr[aiu]nk|shrink|thin|prun|slim|par|trim|downsiz|cut|cutt|reduc)(?:e|es|s|ed|ing|n?ing|med|"
                rf"ming)?(?: down| back)?\s+(?:its|the|their)\s+(?!time|hours|waste|paperwork|travel)(?:[\w-]+\s+){{0,3}}{TEAM}\b"
                rf"|\b{STAFF}\b[^;.]{{0,40}}\b(?:shown the door|asked to (?:leave|go|resign)|out of work|"
                r"made redundant|not to (?:come back|return))\b|\bchhutti kar\b|\bpink slips?\b"
                rf"|\bpart(?:s|ed|ing)? ways with\b[^;.]{{0,20}}\b{STAFF}\b"
                r"|\b(?:karmachari\w*|employees|log|logon|staff|workers|mazdoor\w*)\b[^;]{0,30}\b(?:nikal|chhant)\w*"
                r"|\bnaukri(?:yan|yon)?\b[^;]{0,20}\b(?:nikal|hata|gay[ie]|gai|chali|kho|khatm)\w*"),
    ("acquisition", r"\bacqui(?:re[sd]?|ring)\b(?! (?:new )?(?:customers|users|land)\b)"
                    r"|(?<!customer )\bacquisitions?\b|\btakeover\b|\bmerger\b"
                    r"|\bmerg(?:e[sd]?|ing) with\b"
                    r"|\b(?:buy(?:s|ing)?|bought|purchase[sd]?|sell(?:s|ing)?|sold)\b"
                    r"(?:(?!\b(?:from|to|for)\b)[^;]){0,40}"
                    r"\b(?:stake|firm|company|maker|start-?up|business|rival|subsidiary)\b"
                    rf"|\b(?:buy(?:s|ing)?|bought|purchase[sd]?)\s+{OBJECT}{BUSINESS}\b"
                    # "bought Tinplate Works for 90 crore": a name, and nothing else, was bought.
                    r"|\b(?:buy(?:s|ing)?|bought)(?-i:(?: [A-Z][\w'&-]+)+)(?=[.,;]|$| (?:for|from|in|on)\b)"
                    r"|\b(?:complet|finali[sz]|clos|agree|announc)\w*\b[^;.]{0,25}\bpurchase of\s+"
                    r"(?!(?:\w+\s+)?(?:\d|land|machinery|equipment|aircraft|vehicles|trucks|raw)\b)(?!\d)"
                    r"|\b(?:pick(?:s|ed|ing)? up|tak(?:es?|en|ing)|took)\b[^;.]{0,25}\bstake\b"
                    r"|\bbuyout\b|\badhigrahan\b"
                    rf"|\b(?:sell(?:s|ing)?|sold)\s+(?:its|their|the|a|an)\s+{OBJECT}{BUSINESS}\b(?! notes?)"
                    r"|\b(?:become|becomes|became|becoming) the (?:new |sole |majority )?owners? of\b"
                    r"|\b(?:to|will|would|may|could) merge\b(?! (?:its|their|the|two) )"
                    r"|\b(?:rais|increas|lift|sell|sold|cut)\w*\b[^;.]{0,12}\b(?:its|their|a) (?:[\w.%]+ ){0,2}(?:holding|stake|shareholding) in\b"
                    r"|\bnow (?:belongs? to|owned by|owns)\b|\bnot for sale\b"
                    # Any verb of taking possession, but only of a business or a named one.
                    rf"|\b(?:(?:snap|scoop|buy|gobbl|swallow|mop)\w*|bought) up\s+(?:{OBJECT}{BUSINESS}\b|{NAME}\b)"
                    rf"|\b(?:tak(?:e|es|en|ing)|took) (?:over|control of)\s+(?:{OBJECT}{BUSINESS}\b|{NAME}\b(?! as\b))"
                    rf"|\b(?:bid|bids|bidding|offer|offers)\s+(?:for|to (?:buy|acquire))\s+{OBJECT}{BUSINESS}\b"
                    rf"|\b(?:absorb|swallow)(?:s|ed|ing)?\s+{OBJECT}{BUSINESS}\b"
                    r"|\b(?:majority|controlling|minority) (?:stake|interest|holding|share)\b"
                    r"|\bkharid (?:li|liya|lee|rahi|raha|legi|lega)\b"),
    ("order_win", r"\b(?:w[io]ns?|winning|bag(?:s|ged|ging)?|secure[sd]?|receive[sd]?|"
                  r"land(?:s|ed)|clinch\w*|sign(?:s|ed)?|gets?|got|awarded|jeet\w*|mila)\b"
                  r"[^;]{0,60}\b(?:orders?|contracts?|deals?|tenders?|projects?)\b(?! book)"
                  r"|\bsupply (?:deal|contract|order|agreement)\b"
                  r"|\b(?:chosen|selected|picked)\b[^;.]{0,25}\bto (?:supply|build|make|provide|design|run|print|"
                  r"install|deliver|operate|maintain|manage|develop|construct|equip)\b"
                  r"|\bunder an? (?:[\w-]+\s+){0,3}(?:contract|order|tender)\b|\bthek[ae] (?:mila|mile|jeet\w*|hasil)\b"
                  r"|\border win\b|\b(?:order|contract) (?:is |was )?(?:worth|valued)\b"
                  r"|\b(?:order|contract)\b[^;]{0,15}\b(?:mila|jeet\w*)\b"
                  r"|\b(?:order|contract|tender|project)\b[^;.]{0,20}\b(?:won|secured|bagged|clinched|landed) by\b"
                  r"|\b(?:contract|tender|project)\b[^;.]{0,50}\b(?:went|goes|awarded|handed) to\b"
                  r"|\b(?:beat|beats|beating|edg\w+ out|outbid\w*|pipp\w+|saw off|defeat\w*|see\w* off)\b"
                  r"[^;.]{0,50}\b(?:for|to|in|on) (?:[\w-]+\s+){0,5}(?:contract|order|deal|tender|project)\b"
                  r"|\b(?:handed|given) (?:a|an|the) (?:[\w-]+\s+){0,4}(?:contract|order|tender)\b"),
    ("regulatory", rf"\b{REGULATOR}\b|\b{AUTHORITY}\b[^;.]{{0,60}}\b{ACTIONS}\b"
                   rf"|\b{ACTIONS}\b[^;.]{{0,40}}\b{AUTHORITY}\b"
                   r"|\b(?:launch|open|start|beg[au]n|order|fac|clos|drop)\w*\b[^;.]{0,30}(?<!internal )"
                   r"\b(?:inquir(?:y|ies)|enquir(?:y|ies))\b"
                   r"|\b(?:SEBI|RBI|CCI|USFDA|FDA|CDSCO|IRDAI)\b"
                   r"|\bprobes?\b|\binvestigat\w+|\bfined\b|\bfines\b|\ba fine of\b"
                   r"|\bpenalt(?:y|ies)\b|\bshow-?\s?cause\b|\bantitrust\b|\bjaanch\b"
                   r"|\blicen[cs]es?\b|\btax (?:notice|raid|demand)\b|\bjurmana\b|\bpenalis(?:ed|es)\b"
                   rf"|\b{OFFICIALS}\b[^;.]{{0,40}}\b(?:raid|search|question|seiz|seal|summon|inspect)\w*\b"
                   rf"|\b(?:raid|search|question|seiz|seal|summon)(?:ed|s)?\b[^;.]{{0,40}}\bby\s+(?:the )?{OFFICIALS}\b"
                   r"|\b(?:pay|pays|paid|paying|impos\w+|levie[ds]|slapped|hit|fac\w+)\b[^;.]{0,40}\bfine\b(?! \w)"
                   r"|\b(?:pay|pays|paid|paying|impos\w+|levie[ds]|slapped|hit)\b[^;.]{0,40}\bfine (?:for|of|on|over|after|by)\b"),
    ("results", r"\b(?:ghaata|ghata|nuksan|munafa) (?:hua|hui|raha|uth\w*)\b|\bin the red\b"
                r"|\b(?:report|post|record|book)\w* a [^;.]{0,20}\b(?:loss|profit)\b"
                r"|\bquarter(?:ly|s)?\b|\bQ[1-4]\b|\bnet (?:profit|loss|income)\b|\bearnings\b"
                r"|\b(?:annual|financial|half-year(?:ly)?) results\b|\btimahi\b"
                rf"|\b{METRIC}\b[^;]{{0,30}}\b{MOVED}\b"
                rf"|\b{METRIC}\b[^;.]{{0,25}}\b(?:beat|beats|miss(?:ed|es)?|exceed\w*|topp?(?:ed|s)|wiped out|"
                r"eroded|below|above)\b"
                rf"|\b(?:trimm?(?:ed|s)|cut|reduc(?:ed|es)|pared|narrowed|widened)\s+(?:[\w-]+\s+){{0,3}}loss(?:es)?\b"
                r"|\b(?:earned|earns)\b[^;.]{0,20}\b(?:less|more)\b|\b(?:made|makes|making) (?:less|more) money\b"
                rf"|\b(?:slump|fall|drop|rise|jump|surge|decline|dip|growth|increase|improvement) in "
                rf"(?:[\w-]+\s+){{0,3}}{METRIC}\b"
                r"|\b(?:swung|swing\w*|return\w*|slip\w*|turn\w*) (?:back )?(?:in)?to (?:a )?(?:\w+ )?(?:loss|profit)\b"
                r"|\bin the black\b|\b(?:broke|break\w*) even\b|\bturned profitable\b"),
)]
NO_ORDER = re.compile(r"\b(?:lost|loses?|losing|cancel\w*|terminat\w*|place[sd]?|placing)\b"
                      r"[^;]{0,40}\b(?:orders?|contracts?|deals?)\b", re.I)
# What follows these is the background to the news, not the news.
BACKGROUND = re.compile(r"\b(?:after|following|due to|because of|despite|since|amid|on|over|"
                        r"hit by)\b[^,;]*$", re.I)
EARLIER = re.compile(r"\b(?:after|despite|since)\b[^,;]*$", re.I)

DENIAL = re.compile(
    r"\b(?:den(?:y|ies|ied|ying)|refut\w+|dismiss(?:es|ed) (?:the |media )?(?:reports?|rumou?rs?|"
    r"claims?|talk|speculation)|reject(?:s|ed) (?:the |media )?(?:reports?|rumou?rs?|claims?)|"
    r"rubbish(?:es|ed)|baseless|no truth|not in (?:any )?talks|no (?:plans?|proposal|intention) (?:to|of)|rul(?:es|ed) out|"
    r"there (?:is|was|are|were|has been) no (?:such )?(?:deal|agreement|offer|bid|talks|discussions?|"
    r"plans?|proposal|merger|sale|recall|truth)\b|"
    r"(?:call|term|describ|brand|label|dubb)\w*\b[^.;]{0,60}\b(?:untrue|false|speculative|fabricated|"
    r"fiction|nonsense|mischievous|imaginary)|(?:is|are|was) (?:untrue|not true|not for sale)|"
    r"afwah|jhooth\w*|(?:does|do|did) not (?:plan|intend)|not (?:planning|considering|pursuing)|"
    r"inkar|khandan)\b", re.I)
# "Denied approval" is an outcome and "denied wrongdoing" leaves the event standing.
NOT_DENIAL = re.compile(
    r"\b(?:den(?:y|ies|ied|ying)|refut\w+)\s+(?:\w+\s+){0,2}?(?:approval|permission|licen[cs]e|"
    r"clearance|bail|wrongdoing|allegations|charges|liability)\b|\b(?:was|were|been) denied\b", re.I)
RUMOUR = re.compile(
    r"\b(?:in (?:\w+ )?talks|reportedly|sources?|(?:people|persons?|bankers|insiders) (?:familiar|aware|briefed|with knowledge)|rumou?r\w*|"
    r"(?:believed|understood|thought|tipped) to (?:be|have)|market (?:chatter|buzz|talk|gossip)|whispers?|"
    r"speculat\w+|(?<!not )reports sa(?:y|id)|unconfirmed|(?:not|yet to|declined to) confirm\w*|said to be|"
    r"(?:consider|explor|weigh|mull)(?:s|ing)|eye(?:s|ing)|kathit\w*|charcha|sutron?|"
    r"ho sakt[aie]|khabar hai)\b", re.I)
POSSIBLE = re.compile(r"\b(?:may|might|could|likely to)\s+(?:\w+\s+){0,2}$")
CONFIRMED = re.compile(r"(?<!not )(?<!un)(?<!yet to )(?<!declined to )\bconfirm(?:s|ed)\b", re.I)

EARLIER_REPORT = r"(?:earlier|previous|initial|original|first)"
MISTAKE = r"(?:incorrect|wrong|inaccurate|mistaken|erroneous|misstated|in error)"
CORRECTION = re.compile(
    rf"\bearlier version\b|\b(?:{EARLIER_REPORT}|previously)\b[^.;]{{0,50}}\b{MISTAKE}(?:ly)?\b"
    rf"|\b(?:incorrect|wrong|mistaken|erroneous)ly\b[^.;]{{0,30}}\b(?:reported|stated|said|put|gave)\b"
    r"|\bthe (?:correct|right|actual|accurate) (?:figure|number|value|amount|total|count)\b"
    rf"|\b(?:replaces|supersedes) (?:the|our|its|an) {EARLIER_REPORT}\b"
    rf"|\brevis\w+ (?:the|our|its|an) {EARLIER_REPORT} (?:estimate|figure|count|number|announcement)\b"
    r"|^\W*clarification\b|\brestated\b|"
    r"^\W*correction\b|\bcorrection\b\W*$|\bcorrection (?:to|on)\b|\bcorrection:|\bcorrigendum\b"
    r"|\berratum\b|\bcorrected\b|\b(?:reported|stated|announced) (?:earlier|previously)\b"
    r"|\b(?:earlier|previously|wrongly) (?:reported|stated)\b"
    r"|\brevis(?:e[sd]?|ing)\b(?![^;]{0,30}\b(?:guidance|forecast|outlook|target|estimate)s?\b)",
    re.I)


def event_type(texts: Sequence[str], background_too: bool = True) -> tuple[str, int | None]:
    """The main event and the index of the text that states it. The first text with
    an event in the foreground decides; a background event is used only if alone."""
    background = None
    for index, text in enumerate(texts):
        for name, pattern in TYPES:
            for match in pattern.finditer(text):
                if name == "order_win" and NO_ORDER.search(text):
                    continue
                if not BACKGROUND.search(text[:match.start()]):
                    return name, index
                background = background or (name, index) if background_too else None
    return background or ("other", None)


def status(kind: str, event_text: str, all_texts: Sequence[str]) -> str:
    """A denial anywhere wins, since it answers whatever claim the article repeats.
    One that is itself history ("weeks after it denied job cuts") does not count."""
    for text in all_texts:
        text = NOT_DENIAL.sub(" ", text)
        if any(not EARLIER.search(text[:m.start()]) for m in DENIAL.finditer(text)):
            return "denied"
    if any(CONFIRMED.search(text) for text in all_texts):
        return "confirmed"
    if any(RUMOUR.search(text) for text in all_texts):
        return "rumour"
    pattern = dict(TYPES).get(kind)
    if pattern and any(POSSIBLE.search(event_text[:m.start()])
                       for m in pattern.finditer(event_text)):
        return "rumour"
    return "confirmed"


def is_correction(texts: Sequence[str]) -> bool:
    return any(CORRECTION.search(text) for text in texts)
