"""Event type, status and corrections, from words in the text."""
import re
from collections.abc import Sequence

from app.intelligence import learned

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
             r"police|inspectors|investigators)")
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
                rf"|\b{STAFF} (?:(?:was|were|is|are|be|been|being) )+(?:cut|axed|eliminated|slashed|shed)\b"
                rf"|\b(?:workforce|staff|headcount|manpower|job) (?:reductions?|cut(?:s|backs?)?)\b(?! (?:an?|the|its|their)\b)"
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
# How people name each kind of event in a short question. An article needs more evidence than
# one word, so only chat uses these, together with every pattern above.
SHORT_NAMES = {name: re.compile(rf"\b(?:{words})\b", re.I) for name, words in {
    "results": r"results?|profits?|profitab\w+|loss(?:es)?|revenues?|income|sales|earnings|turnover|"
               r"quarter(?:ly|s)?|munafa|nuksan|ghata|bikri|kamai|nateeje",
    "recall": r"recall(?:s|ed|ing)?|wapas|withdr[ae]w\w*|pull(?:ed|ing)? (?:back|off|from)|"
              r"(?:send|sent|sending|give|gave|bring|brought) (?:\w+ ){0,3}back|"
              r"(?:products?|models?|items?|goods|batch(?:es)?) (?:\w+ ){0,3}?"
              r"(?:pulled|withdrawn|returned|taken (?:back|off))",
    "order_win": r"orders?|contracts?|deals?|tenders?|theka",
    "regulatory": r"regulat(?:or|ors|ory|ion)|probes?|investigat(?:ion|ed|ing)|fined?|fines|raid(?:s|ed)?|"
                  r"penalt(?:y|ies)|penalised|approvals?|licen[cs]es?|watchdog|inquir(?:y|ies)|enquir(?:y|ies)|"
                  r"jurmana|jaanch",
    "layoffs": rf"lay(?:ing)? ?-?offs?|laid off|job cuts?|jobs|fired|chhatni|employees|sack\w*|retrench\w*|"
               rf"redundan\w+|downsiz\w+|workforce|la(?:y|ys|ying|id) (?:\w+ ){{1,3}}off|"
               rf"let(?:ting)? (?:go of )?(?:\w+ ){{0,2}}(?:staff|workers|people|employees)(?: go)?|"
               rf"{STAFF} (?:\w+ ){{0,4}}let go",
    "acquisition": rf"acqui(?:re|res|red|ring|sitions?)|buy(?:s|ing)?|bought|mergers?|"
                   rf"takeovers?|deals?|stakes?|kharid(?:a|i|e|na)?|"
                   rf"(?:pay|paid|paying) for (?:\w+ ){{0,3}}{BUSINESS}",
    "fire": r"fires?|blaze|flames|aag|burn(?:s|t|ed|ing)?"}.items()}


def mentioned_types(text: str) -> set[str]:
    """Every kind of event a question may be about."""
    return {name for name, pattern in (*TYPES, *SHORT_NAMES.items()) if pattern.search(text)}


# --- Negation. A negative word counts when it directly governs the event: at most three words
# before it, and not through a preposition or another verb ("no one was hurt in the fire",
# "did not say why it recalled", "did not hesitate to buy").
_NOT = (r"(?:\b(?:not|never|no|cannot)\b|n't\b)"
        r"(?!\s+(?:only|just|merely|simply|longer|until|because|yet|doubt|wonder|surprise|secret|matter)\b)")
_BETWEEN = (r"(?:\s+(?!(?:in|at|by|from|after|until|before|of|on|over|for|with|under|during|about|why|how|"
            r"what|when|where|who|which|that|if|while|as|but|and|or|than|because|say|said|says|den(?:y|ied)|"
            r"confirm\w*|comment\w*|explain\w*|know\w*|rul(?:e|ed)|hesitat\w+|stop\w*|fail\w*|regret\w*|"
            r"delay\w*|prevent\w*|avoid\w*|complet\w+|clos(?:e|ed)|finali\w+)\b)[\w'-]+){0,3}")
NEGATED = re.compile(rf"{_NOT}{_BETWEEN}\s*$", re.I)
NEGATED_INSIDE = re.compile(r"\bno (?!longer\b)(?:[\w-]+ )?[\w-]+$", re.I)  # "cut no jobs"
# The word "regulator" is not an action, so here the action itself must be negated.
_SANCTION = (r"(?:fine[ds]?|penalis\w+|penalt(?:y|ies)|investigat\w+|prob(?:e|es|ed)|inquir(?:y|ies)|"
             r"enquir(?:y|ies)|raid\w*|ban(?:ned|s)?|suspend\w*|sued)")
NO_ACTION = re.compile(rf"{_NOT}{_BETWEEN}\s+{_SANCTION}\b", re.I)
ACTION = re.compile(rf"\b(?:{_SANCTION}|{ACTIONS})\b", re.I)
# Tried without success: the event never happened, and nobody is denying a claim either.
FAILED = re.compile(r"(?:(?<!not )(?<!never )\bfail(?:ed|s|ing)? to|\bunable to|\bcould(?: not|n't))"
                    r"\s+(?:[\w-]+\s+){0,2}$", re.I)

NO_ORDER = re.compile(r"\b(?:lost|loses?|losing|cancel\w*|terminat\w*|place[sd]?|placing)\b"
                      r"[^;]{0,40}\b(?:orders?|contracts?|deals?)\b", re.I)
# What follows these is the background to the news, not the news.
BACKGROUND = re.compile(r"\b(?:after|following|due to|because of|despite|since|amid|on|over|"
                        r"hit by)\b[^,;]*$", re.I)
EARLIER = re.compile(r"\b(?:after|despite|since)\b[^,;]*$", re.I)

DENIAL = re.compile(
    r"\b(?:den(?:y|ies|ied|ying)|refut\w+|dismiss(?:es|ed) (?:the |media )?(?:reports?|rumou?rs?|"
    r"claims?|talk|speculation)|reject(?:s|ed) (?:the |media )?(?:reports?|rumou?rs?|claims?)|"
    r"rubbish(?:es|ed)|baseless|no truth|not in (?:any )?talks|no (?:plans?|proposal|intention|interest) (?:to|of|in)|rul(?:es|ed) out|"
    r"there (?:is|was|are|were|has been) no (?:such )?(?:deal|agreement|offer|bid|talks|discussions?|"
    r"plans?|proposal|merger|sale|recall|truth)\b|"
    r"(?:call|term|describ|brand|label|dubb)\w*\b[^.;]{0,60}\b(?:untrue|false|speculative|fabricated|"
    r"fiction|nonsense|mischievous|imaginary)|(?:is|are|was) (?:untrue|not true|not for sale)|"
    r"afwah|jhooth\w*|(?:does|do|did) not (?:plan|intend)|not (?:planning|considering|pursuing)|"
    r"inkar|khandan)\b", re.I)
_NOT_DENIED = r"(?:\b(?:not|never)|n't)\s+(?:den(?:y|ied)|dismiss(?:ed)?|refuted?|rul(?:e|ed) out)\b"
# "Denied approval" is an outcome and "denied wrongdoing" leaves the event standing.
NOT_DENIAL = re.compile(
    r"\b(?:den(?:y|ies|ied|ying)|refut\w+)\s+(?:\w+\s+){0,2}?(?:approval|permission|licen[cs]e|"
    r"clearance|bail|wrongdoing|allegations|charges|liability)\b|\b(?:was|were|been) denied\b"
    rf"|{_NOT_DENIED}", re.I)
RUMOUR = re.compile(
    r"\b(?:in (?:\w+ )?talks|reportedly|sources?|(?:people|persons?|bankers|insiders) (?:familiar|aware|briefed|with knowledge)|rumou?r\w*|"
    r"(?:believed|understood|thought|tipped) to (?:be|have)|market (?:chatter|buzz|talk|gossip)|whispers?|"
    r"speculat\w+|(?<!not )reports sa(?:y|id)|unconfirmed|(?:not|yet to|declined to) confirm\w*|said to be|"
    r"(?:bankers|insiders|people|persons?|officials|executives) (?:\w+ ){0,3}?(?:told|said|say)|(?:is|are|was|were) (?:close|near|nearing) to|(?:about|set|poised) to (?=(?:buy|sell|acquire|merge|take))|(?:advanced|early|preliminary) (?:talks|discussions)|in discussions|word is|grapevine|if true|(?:consider|explor|weigh|mull)(?:s|ing)|eye(?:s|ing)|kathit\w*|charcha|sutron?|"
    rf"ho sakt[aie]|khabar hai)\b|{_NOT_DENIED}", re.I)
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
    an event in the foreground decides. Then come events the article says are not so
    (see `status`), and last those that are only background."""
    background = negated = None
    for index, text in enumerate(texts):
        for name, pattern in TYPES:
            for match in pattern.finditer(text):
                if name == "order_win" and NO_ORDER.search(text):
                    continue
                if name not in ("results", "regulatory") and FAILED.search(text[:match.start()]):
                    continue
                if _is_negated(name, text, match):
                    if name != "order_win":  # an order that was not won is no event at all
                        negated = negated or (name, index)
                    continue
                if not BACKGROUND.search(text[:match.start()]):
                    return name, index
                background = background or (name, index) if background_too else None
    return negated or background or ("other", None)


# How far a guess must be ahead of "other". Chosen by cross-validation on the training
# sentences: a lower number finds more events, but turns more ordinary news into one.
CLEAR_LEAD = 15


NOT_WON = re.compile(rf"{NO_ORDER.pattern}|{FAILED.pattern.rstrip('$')}|\b(?:not|never)\b|n't\b", re.I)


def guess_event_type(texts: Sequence[str]) -> tuple[str, int | None]:
    """For articles in which no rule finds an event. The surest sentence decides the type and
    the first that agrees is taken as the one that reports it."""
    guesses = [learned.kinds().best(text, "other") for text in texts]
    # The rules leave out orders that were lost or not won on purpose.
    clear = [(lead, kind, index) for index, (kind, lead) in enumerate(guesses)
             if kind != "other" and lead > CLEAR_LEAD
             and not (kind == "order_win" and NOT_WON.search(texts[index]))]
    if not clear:
        return "other", None
    kind = max(clear)[1]
    return kind, next(index for _, other, index in clear if other == kind)


def _is_negated(name: str, text: str, match: re.Match) -> bool:
    if name == "results":  # "sales did not rise" is still a report of results
        return False
    if name == "regulatory":
        rest, negated = NO_ACTION.subn(" ", text)  # "fined it but did not ban it" is a fine
        return bool(negated) and not ACTION.search(rest)
    return bool(NEGATED.search(text[:match.start()]) or NEGATED_INSIDE.search(match.group()))


def status(kind: str, event_text: str, all_texts: Sequence[str]) -> str:
    """A denial anywhere wins, since it answers whatever claim the article repeats.
    One that is itself history ("weeks after it denied job cuts") does not count."""
    for text in all_texts:
        text = NOT_DENIAL.sub(" ", text)
        if any(not EARLIER.search(text[:m.start()]) for m in DENIAL.finditer(text)):
            return "denied"
    pattern = dict(TYPES).get(kind)
    matches = list(pattern.finditer(event_text)) if pattern else []
    if matches:
        if all(_is_negated(kind, event_text, match) for match in matches):
            return "denied"
    if any(CONFIRMED.search(text) for text in all_texts):
        return "confirmed"
    if any(RUMOUR.search(text) for text in all_texts):
        return "rumour"
    if any(POSSIBLE.search(event_text[:match.start()]) for match in matches):
        return "rumour"
    # A guessed event has no matching words, so any "may" or "could" makes it uncertain.
    if kind != "other" and not matches and re.search(r"\b(?:may|might|could)\b", event_text):
        return "rumour"
    return "confirmed"


# A headline that is only a label. "Markets fear a correction" is not one.
CORRECTION_LABEL = re.compile(r"^\W*(?:correction|clarification|corrigendum|erratum)\b"
                              r"(?=\W*$|\s*[:–—-]|\s+(?:to|on|notice)\b)", re.I)


def is_correction(texts: Sequence[str]) -> bool:
    return any(CORRECTION.search(text) for text in texts)
