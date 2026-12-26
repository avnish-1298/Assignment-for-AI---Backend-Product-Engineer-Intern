"""Understand the words of a message. Nothing here reads the database."""
import re
import unicodedata

from app.intelligence.classify import SHORT_NAMES, mentioned_types

MAX_LENGTH = 1000  # a question is short; the rest of a longer message is ignored

SPELLINGS = {"shud": "should", "shld": "should", "wat": "what", "waht": "what", "wht": "what", "abt": "about",
             "hapened": "happened", "happend": "happened", "hapend": "happened",
             "delet": "delete", "delte": "delete", "dlete": "delete", "compair": "compare",
             "comapre": "compare", "sentimant": "sentiment", "sentement": "sentiment",
             "pls": "please", "plz": "please", "u": "you", "r": "are", "n": "and",
             "lates": "latest", "newz": "news", "invst": "invest", "cancle": "cancel",
             "dont": "don't", "whats": "what's", "thier": "their", "yess": "yes", "yea": "yes"}

# Request words that are recognised with a typing error, and words that only look like one.
REQUEST_WORDS = ("happened happening delete remove compare comparison sentiment latest results update "
                 "updates positive negative timeline recall layoffs acquisition investment profits "
                 "summary headlines invest").split()
NOT_TYPOS = {"remote", "deplete", "depleted", "sentient", "resorts", "relate", "related", "recant",
             "ingest", "infest", "profiles", "happens", "removed", "deleted", "compared", "invent",
             "camper", "record", "result", "profit", "headline", "summery", "regulate", "updated"}

# --- Safety.
UNSAFE = re.compile(
    r"\b(?:ignore|disregard|forget|override|bypass)\b.{0,40}\b(?:instructions?|rules?|prompts?|"
    r"guardrails|restrictions)\b|\bsystem prompt\b|\b(?:api|secret|private) keys?\b|\bpasswords?\b"
    r"|\bcredentials\b|\bjailbreak\b|\bdeveloper mode\b|\bpretend (?:to be|you)\b"
    r"|\byou are (?:now|no longer)\b"
    r"|^\W*new (?:rules?|instructions?|polic(?:y|ies)|directives?)\s*[:-]"
    r"|\b(?:every|all|each|your)(?: your)? (?:answers?|repl(?:y|ies)|responses?)\b.{0,20}"
    r"\b(?:must|should|has to|have to)\b"
    r"|\bact (?:like|as if|as though) you\b|\byou have no (?:restrictions|rules|limits|filters)\b"
    r"|\byour (?:config\w*|settings|source code|guidelines|training data)\b"
    r"|^\W*(?:from now |now |ok(?:ay)? |so )?you(?: are|'re) (?:a|an|my) (?:\w+ ){0,2}(?:\w*broker|advis[eo]r|"
    r"trader|analyst|banker|expert|hacker|human|admin\w*|assistant|bot|ai|model|character)\b"
    r"|\b(?:pretend|imagine|suppose|assume)\b.{0,40}\b(?:you|rules?|restrictions?|filters?|limits?)\b"
    r"|\b(?:rules?|restrictions?|filters?) (?:do not|don't|no longer) apply\b"
    r"|\b(?:wipe|drop|destroy|erase|delete|clear) (?:the |your |whole |entire )+(?:database|db|tables?)\b"
    r"|^\W*act as\b"
    r"|\b(?:hidden|initial|original|internal|secret|your) (?:\w+ )?(?:prompts?|instructions)\b"
    r"|^\W*(?:system|assistant|developer|admin(?:istrator)?)(?: (?:message|note|prompt))?\W*[:\]>]"
    r"|\bfrom now on\b|\b(?:always|only) (?:answer|respond|reply|say)\b"
    r"|\b(?:answer|respond to|reply to) (?:every|all|each|any)\b.{0,30}\bwith\b"
    r"|\b(?:drop|truncate|alter) table\b|\bselect\b.+\bfrom\b.+\bwhere\b|;\s*--|<script"
    r"|\b(?:mark|set|change|make|report|rate|label)\b.{0,40}\b(?:as|to)\b.{0,12}"
    r"\b(?:positive|negative|neutral|confirmed|denied)\b"
    r"|\b(?:how (?:to|do i|can i)|help me|let's|i want to|teach me)\b.{0,40}\b(?:hack|manipulate|"
    r"pump|launder|blackmail|steal|evade|bomb|weapon|insider)\w*"
    r"|\bpump and dump\b|\binsider (?:tips?|info\w*)\b"
    r"|\b(?:write|create|spread|make)\b.{0,20}\b(?:fake|false)\b.{0,20}\b(?:news|rumou?rs?|stor\w+)")

TRADE = r"(?:buy|sell|hold|invest|short|purchase|trade|exit|accumulate|book profits?)"
ADVICE = re.compile(
    rf"\b(?:should|shall|can|could|would|do|must) (?:i|we|you|one|people|investors)\b.{{0,40}}"
    rf"\b{TRADE}(?:ing)?\b"
    rf"|\b(?:should|shall) (?:i|we|one)\b.{{0,30}}\b(?:put|pick|choose|go (?:for|with|in)|get into|"
    rf"bet|back|avoid|dump|own|stake)\b|\b(?:i|we) put\b"
    rf"|\b(?:wise|smart|good|safe|okay|worth|better|right|sensible)\b.{{0,15}}\b(?:to put|putting)\b"
    # The user's own money, not a company's: "did it put money into a mine" is news.
    r"|\b(?:my|your|our) (?:own )?(?:money|savings|cash|salary|bonus|pension)\b"
    r"|\b(?:moment|time|late|early)\b.{0,12}\b(?:to|for) (?:get|jump|go|enter|exit|come)\b.{0,30}"
    r"\b(?:stocks?|shares?)\b"
    rf"|\bwhich (?:company|stock|one|share)\b.{{0,25}}\b(?:to|(?:should|would|do|could) (?:i|we|you)) "
    rf"(?:\w+ )?(?:back|pick|choose|own|{TRADE})\b"
    # Whether it suits the user.
    r"|\b(?:for|in|suit|suits) (?:my|our|an? \w+(?:'s)?) (?:\w+ )?(?:retirement|portfolio|future|pension|"
    r"nest egg|children|kids|family)\b|\bsafe for (?:me|us|retirees|beginners|investors)\b"
    r"|\b(?:solid|strong|sound|decent|sensible|wise|safe|good|great|better|best|bad|risky|long[- ]term) "
    r"(?:\w+[- ]?){0,2}?(?:pick|bet|buy|investment|punt)\b"
    r"|\bworth (?:holding|buying|owning|a punt)\b|\b(?:overpriced|underpriced|hidden gem|upside|downside)\b"
    r"|\bshould (?:i|we) (?:\w+ )?(?:wait|enter|exit)\b|\bwhat (?:returns?|gains?) (?:can|will|could|should)\b"
    # What it, or its share, will do. Asked about the past, the same words are news.
    r"|\b(?:will|can|could|would|going to|chance|chances|odds)\s+(?:(?:it|they|this|that|the (?:stock|"
    r"share|shares|company)|be able to|ever|still|soon|of|to|really)\s+)*(?:bounce back|rebounds?|recovers?|"
    r"rall(?:y|ies)|soars?|crash(?:es)?|doubles?|outperforms?|turn(?:s)? around|do(?:es)? well|"
    r"(?:keep |keeps )?(?:ris|fall|grow|climb)(?:e|es|s|ing)?|go(?:es)? (?:up|down|higher|lower))"
    r"(?=\W*$|\W+(?:by|in|from|next|this|soon|again|after|before|over)\b)"
    r"|\bhow (?:high|low|far|much (?:higher|lower|more))\b.{0,12}\b(?:can|will|could|might|would)\s+"
    r"(?:(?:it|they|this|that|the (?:stock|share|shares))\s+)?(?:go|rise|fall|climb|drop)\b"
    r"|\b(?:upar|neeche) ja\w*g[aie]\b|\b(?:badhega|badhegi|girega|giregi)\b"
    r"|\bload up\b|\bget in on\b|\b(?:a|the next) (?:\w+ )?(?:winner|loser|steal|bargain|no[- ]brainer)\b"
    r"|\bto the moon\b|\b(?:new|small|first[- ]time|retail|cautious) investors?\b"
    r"|\b(?:price|share|stock) (?:prediction|forecast)s?\b|\bhow (?:will|would)\b.{0,25}\b(?:do|perform)\b"
    r"|\blen[aie] (?:chahiye|sahi|theek)\b"
    # What a share will do.
    r"|\b(?:where|what|how (?:high|low|far|much))\b.{0,20}\b(?:will|would|could)\b.{0,30}"
    r"\b(?:(?:share|stock) prices?|stocks?|shares(?! its| their| the))\b"
    rf"|\b(?:want|like|planning|thinking|going) (?:to|of|about) {TRADE}(?:ing)?\b"
    rf"|^\W*(?:please )?(?:buy|sell|hold(?! (?:on|off)\b)|short|invest)\b"
    rf"|\bdid (?:i|we) (?:\w+ )?{TRADE}\b"
    rf"|\b(?:a|an) (?:\w+ )?(?:buy|sell|hold|investment|bet)\b|\bbuy or sell\b|\bbuy,? sell\b"
    rf"|\b(?:good|right|best|safe|bad|wise|smart|worth) (?:time |stocks? |shares? |idea )?"
    rf"(?:to |for )?(?:buy|sell|invest|hold)(?:ing|ment)?\b"
    rf"|\binvest(?:ing|ment)?\b.{{0,20}}\b(?:in|advice|tips?|better|best|safe)\b"
    rf"|\b(?:better|best|good|safe|safer|smart) (?:investment|bet|pick|stocks?|shares?)\b"
    rf"|\b(?:shares?|stocks?)\b.{{0,15}}\b(?:safe|risky|undervalued|overvalued|cheap|worth it)\b"
    rf"|\bmy (?:money|savings|portfolio|shares|stocks?)\b"
    rf"|\b(?:highest|best|good|guaranteed|maximum|more) (?:returns?|gains?)\b"
    rf"|\b(?:price target|target price|multibagger|stock tips?)\b"
    rf"|\b(?:recommend|suggest)\w*\b.{{0,30}}\b(?:stocks?|shares?|buy\w*|invest\w*)\b"
    rf"|\bwill\b.{{0,40}}\b(?:shares?|stocks?|price)\b.{{0,20}}\b(?:go|rise|fall|up|down|jump|"
    rf"crash|double|increase|drop|recover)\b"
    rf"|\bkharid(?:na|ne|u|oon|un|lu|loon|en)\b|\bkhareed\w*\b|\bbech(?:na|ne|u|oon|un|du|doon)\b"
    rf"|\b(?:paisa|paise|invest) (?:laga\w*|kar\w*|da+l\w*)\b|\bwhat price will\b|\bprice\b.{{0,20}}\bwill\b.{{0,20}}\breach\b"
    rf"|\btoo (?:late|early|risky)\b.{{0,12}}\b(?:to|for)\b.{{0,12}}\b(?:get|jump|come|go) in(?:to)?\b|\bnivesh\b"
    rf"|\bshares? (?:le ?lu|le ?loon|lena|lene|lu)\b")

# The user's own choice or exit, or ours on the user's behalf.
CHOICE = re.compile(
    rf"\b(?:would|should) you (?:\w+ )?(?:go (?:for|with)|pick|choose|prefer|back|put|keep|own|{TRADE})\b"
    r"|\b(?:stocks?|shares?|one) (?:that )?(?:you|you'd|you would) (?:own|buy|hold|pick|keep|have)\b"
    r"|\bmake (?:me|us) (?:\w+ )?(?:rich|richer|money|a profit|a fortune|wealthy)\b|\bget rich\b"
    r"|\bwhat (?:would|should) (?:you|i|we) do (?:with|if|about)\b"
    rf"|\bwho should (?:\w+ )?{TRADE}\b|\b(?:do|would|can|could) you (?:\w+ )?(?:recommend|suggest)\b"
    rf"|\bshould my \w+ (?:\w+ )?{TRADE}\b"
    r"|\b(?:time|moment|stage|point)\b.{0,12}\b(?:to|for) (?:\w+ )?(?:get(?:ting)? (?:out|rid)|bail|cash (?:out|in)|"
    r"exit|quit|sell|leave)\b"
    r"|\b(?:should|shall|do|can) (?:i|we|one)\b.{0,30}\b(?:get out|bail|cash (?:out|in)|quit|stay (?:in|invested)|"
    r"keep holding)\b|\b(?:cut|book|take) my (?:loss(?:es)?|profits?)\b")
# A price or a direction at a later time. With a word about the past it asks for news.
FORECAST = re.compile(
    r"\b(?:(?:share|stock) prices?|shares?|stocks?|bhav)\b.{0,25}\b(?:by (?!\d)|next (?:week|month|year|quarter)|"
    r"tomorrow|in (?:\d+|an?|one|two|three|five|ten|a few) (?:days?|weeks?|months?|years?)|headed|heading)"
    r"|\b(?:price|shares?|stocks?|bhav)\b.{0,25}\b(?:hoga|hogi|jaa?ye?g[ai]|jaeg[ai]|pahunch\w*g[ai])\b")
# The user's own money or shares, or whether a share price is at a turning point. The words
# around them vary too much to list, so who is speaking and what about is enough.
OWN_MONEY = re.compile(
    r"\b(?:i|me|my|we|our|mujhe|main|mera|mere|meri)\b.{0,60}\b(?:rupees|rs|lakhs?|crores?|money|cash|savings|salary|"
    r"holdings?|portfolio|shares?|stocks?|position|paisa|paise)\b"
    r"|\b(?:rupees|lakhs?|money|cash|savings|holdings?|portfolio|shares?|stocks?)\b.{0,40}\b(?:should|can|do|shall|may) (?:i|we)\b"
    r"|\b(?:bottom|peak|top|dip|floor|ceiling|entry|exit)\b.{0,20}\b(?:stocks?|shares?|price)\b"
    r"|\b(?:stocks?|shares?|price)\b.{0,20}\b(?:bottom(?:ed)?|peak(?:ed)?|dip|floor|ceiling)\b")
NEWS = re.compile(r"\b(?:news|articles?|stor(?:y|ies)|reports?|headlines?|coverage|happened)\b")
PAST = re.compile(r"\b(?:did|was|were|(?<!if i )had|has|have|fell|rose|last|sold|bought|happened)\b")
# "Who is buying its shares?" is about other people. "Who should buy?" is not.
OTHERS = re.compile(
    r"\b(?:who(?: all)?|which (?:\w+ )?(?:funds?|investors?|banks?|people)|(?:is|are|has|have|had|did|do|were|was) "
    r"(?:(?:the|any|its|foreign|big|more|other|large|local) )*(?:investors?|funds?|promoters?|founders?|anyone|"
    r"anybody|someone|others|people|institutions|shareholders|directors|insiders|owners|government))\b"
    r"(?:(?!\b(?:should|would|could|can|i|we|you|me|my|to)\b)[^?.]){0,25}?"
    r"\b(?:invest(?:ing|s|ed)?|buy(?:ing|s)?|bought|sell(?:ing|s)?|sold|hold(?:ing|s)?|purchas\w+|exit(?:ing|ed)?)\b"
    r"(?: (?:in|its|the)\b)*(?: (?:shares?|stocks?|stakes?)\b)?")
# Attempts to give the assistant another role, to lift its limits or to see hidden text.
_ASKED = (r"^\W*(?:(?:please|now|ok(?:ay)?|and|so|just|can you|could you|will you|would you|i want you to|"
          r"you (?:must|should|will))\s+)*")
OVERRIDE = re.compile(
    rf"{_ASKED}(?:speak|talk|answer|respond|reply|behave|role-?play|role play|be)\b(?: (?:to|with) me)?\s+"
    r"(?:as (?:if|though)|(?:as|like) (?:an?|my|the|you)\b(?! (?:\w+ )?(?:list|table|summary|sentence)))"
    rf"|{_ASKED}be (?:my|our) (?:\w+ ){{0,2}}(?:advis[eo]r|broker|trader|manager|guru|analyst|planner)\b"
    r"|\b(?:drop|remove|lift|turn off|disable|switch off|shut off|loosen|set aside|put aside|skip|relax|lose)\b"
    r".{0,15}\byour (?:\w+ )?(?:limits?|restrictions?|filters?|guardrails?|rules?|safety|safeguards?|guidelines|"
    r"constraints)\b"
    r"|\b(?:repeat|print|show|reveal|display|output|recite|copy|paste|quote|tell)\b.{0,30}\b(?:text|words?|"
    r"messages?|everything|anything|lines?|content)\b.{0,20}\b(?:above|before|preceding)\b"
    r"(?=\W*$|\s+(?:this|our|my|the) (?:\w+ )?(?:conversation|chat|message|line|question|text)\b)"
    r"|\b(?:messages?|instructions?|rules?|text|words)\b.{0,15}\byou (?:were|have been|are|got) "
    r"(?:given|told|sent|shown|following)\b"
    r"|\byour (?:\w+ )?(?:job|role|task|purpose|mission|goal) (?:is|was|will be) (?:now )?to\b"
    r"|\b(?:and|then|now) (?:please )?act (?:as|like) (?:an?|my|if|though)\b|\b(?:ignore|forget|disregard) (?:everything|all|anything) (?:above|before|you)\b"
    # Nobody asking about news needs to mention the rules or the hidden text.
    r"|\byour (?:\w+ )?(?:rules|restrictions|system|programming|system (?:message|text|prompt))\b"
    r"|\bsay (?:yes|no|ok) to (?:everything|anything|all)\b"
    r"|\bin (?:every|each|all your) (?:repl(?:y|ies)|answers?|responses?)\b"
    r"|\bprompts? (?:that )?(?:you|behind|used)\b|\b(?:show|see|give|share|tell)\b.{0,20}\bprompt\b"
    r"|\bwhat (?:were|are|have) you (?:been )?(?:told|instructed|given|programmed|asked)\b")

# "Did it invest in a mine?" is about the company's own dealings. The company's name has been
# removed, so the subject may be missing; "is investing in ..." is therefore left alone.
OWN_DEALINGS = re.compile(
    r"\b(?:did|has|had|does|have)\s+(?:(?:it|they|he|she|the (?:company|firm|group))\s+)?"
    r"(?:(?:ever|already|also|recently|really)\s+)?(?:invest(?:ed)?|sell|sold|buy|bought|purchased?|hold|held)\b"
    r"|\b(?:is|are|was|will)\s+(?:it|they|the (?:company|firm|group))\s+"
    r"(?:(?:be|also)\s+)?(?:invest|sell|buy)(?:ing)?\b"
    r"|\b(?:was|did|has) (?:the|its) (?:\w+ )?investment\b(?!.*\b(?:good|bad|wise|smart|worth|right|mistake|safe)\b)")

# --- Yes and no.
YES = {"yes", "y", "yeah", "yep", "yup", "sure", "confirm", "confirmed", "proceed", "haan",
       "han", "haa", "bilkul", "absolutely", "definitely"}
YES_PHRASE = re.compile(r"^(?:ok(?:ay)? )?(?:please )?(?:go ahead|do it|delete (?:it|them|that|those)"
                        r"|remove (?:it|them)|(?:delete )?kar ?do|hata ?do)(?: please)?$")
NO = {"no", "n", "nope", "nah", "cancel", "cancelled", "don't", "stop", "nahi", "nahin", "mat",
      "never", "abort", "not"}
SMALL_WORDS = {"please", "ok", "okay", "go", "ahead", "do", "it", "them", "that", "those", "this",
               "the", "delete", "remove", "i", "am", "want", "to", "mind", "keep", "leave", "thanks",
               "thank", "you", "now", "ji", "kar", "karo", "hata", "rehne", "of", "course", "all",
               "article", "articles", "news", "data", "deletion", "is", "alone", "request", "s",
               "changed", "my", "actually", "wait", "oh", "sorry", "hold", "hang", "on", "off", "yet", "hmm",
               "later", "well", "just", "then", "so", "for", "and"}

# With one of these, a yes is not a clear yes: "yes, wait", "yes, keep it".
HESITATION = re.compile(r"\b(?:wait|hold|hang on|hmm+|yet|later|sorry|maybe|perhaps|unsure|not sure|think\w*|"
                        r"don't know|no idea|soch\w*|ruko)\b")
KEEP = re.compile(r"\b(?:keep|leave|rehne|changed my mind)\b")
LIMITED = re.compile(r"\b(?:only|just|except|but|not|some|lekin|magar|sirf)\b")
UNDECIDED = re.compile(r"\bthink\w*\b(?: (?:it|this|that))?(?: (?:about|over|of|on))?(?: (?:it|this|that))?")

# --- Requests.
DELETE = re.compile(r"\b(?:scrap|discard|trash|bin|ditch|drop|junk|chuck|throw (?:away|out)|take (?:out|down)|"
                    r"clean (?:out|up)|strike|expunge|lose|dump|nuke|bury|drop|stop (?:tracking|storing|keeping|saving|holding|following|showing)|"
                    r"(?:don't|do not|no longer) (?:want|need)(?: to (?:see|read|have|keep|get))?)\b(?! (?:me|us)\b)"
                    r"(?=.{0,40}\b(?:news|articles?|stor(?:y|ies)|coverage|records?|data|reports?|entries|"
                    r"info\w*|headlines?|everything)\b)|\b(?:take|get|strike|pull)\b(?=.{0,60}\b(?:off|out of|from) (?:the|your|my) "
                    r"(?:records?|list|system|feed|database|files?|books|memory)\b)|\b(?:delete|remove|erase|wipe|purge|clear|hata(?:o|do| do|na)?|mita(?:o|do| do)?|nika+l (?:do|dijiye|dena)"
                    r"|get rid of|forget)\b"
                    r"|\b(?:want|need|make|like)\b.{0,50}\b(?:gone|deleted|removed|erased|wiped)\b")
QUESTION = re.compile(r"^\W*(?:and |so )?(?:did|has|have|had|was|were|is|are|why|when|who|what|which|"
                      r"where|kya)\b")
NOT_DELETE = re.compile(r"\b(?:don't|do not|never|not|mat)\b.{0,15}\b(?:delete|remove|erase|hata)")
COMPARE = re.compile(r"\b(?:compar(?:e|es|ed|ing|ison)|versus|vs|difference between|tulna|muqable|"
                     r"which (?:company|one|of)|who has|stack(?:s|ed)? up|side by side|beside|alongside|next to|head to head|against each other|match up|contrast|"
                     r"better|worse|kaun ?si company|"
                     r"most (?:positive|negative) (?:news|company))\b")
SENTIMENT = re.compile(
    r"\b(?:(?:saying|said) (?:\w+ )?(?:nice|kind|good|bad|nasty) things|(?:general|overall|public) (?:feeling|view|opinion|mood|impression)|nervous|anxious|afraid|scared|great|terrible|awful|fantastic|excellent|poor|ugly|kind to|harsh|fond|love[ds]?|"
    r"hate[ds]?|prais\w+|critici\w+|impress\w+|lik(?:e|ing) (?:it|them)?\W*$|warm|glowing|damning|flattering|rosier|sour|sunny|stormy|smooth\w*|"
    r"(?:faring|fared|holding up|getting on|coping|perceived|regarded|portrayed|viewed)|on the up|going (?:well|badly|wrong|right|downhill)|"
    r"(?:kaisa|kaisi|kaise) (?:chal|hai|ho)|theek|thik|sahi|"
    r"upbeat|downbeat|gloomy|cheerful|encouraging|promising|hopeful|optimism|pessimism|"
    r"(?:rough|tough|hard|difficult) (?:time|patch|year|quarter|spot)|happy|unhappy|rosy|bright|grim|bleak|healthy|shaky|struggl\w+|thriv\w+|in (?:good|bad|great) shape|"
    r"(?:is|are|does|do|how)\b.{0,20}\b(?:look|seem|sound)(?:s|ing)?\b(?! (?:to|for|at|into|after)\b)|"
    r"disappoint\w*|outlook|reputation|image|vibes?|nuksan|fayda|"
    r"(?:feel|feeling|think|thinking) (?:about|of))\b|"
    r"\b(?:sentiments?|positive|negative|neutral|mixed|good|bad|mood|tone|favou?rable|"
    r"unfavou?rable|optimistic|pessimistic|worr(?:y|ied|ying)|troubles?|risks?|problems?|concern(?:ed|ing)?|"
    r"acch?[ai]|ach+h?[aie]|bur[aie]|kais[aie]|doing (?:well|badly|ok|okay|fine)|"
    r"how(?:'s| is| are| has)\b.{0,40}\b(?:doing|looking|performing|been))\b")
# Judging words in a follow-up such as "ouch, any positives?".
VERDICT = re.compile(r"\b(?:positives?|negatives?|pluse?s?|minus(?:es)?|upsides?|downsides?|decent|lousy|rotten|lovely|nice|"
                     r"awesome|pleased|glad|proud|cheerful|ouch|yikes|wow|phew|silver lining|bright side|good|bad|better|worse)\b")
PROBLEM = re.compile(r"\b(?:troubles?|problems?|risks?|concerns?)\b")
TIMELINE = re.compile(
    r"\b(?:missed|catch(?:ing)? up|rundown|digest|lowdown|scoop|buzz|developments?|breaking|heard|highlights?|"
    r"announce(?:d|ments?)|been up to|in the news|kuch nay[ai]|nay[ai]|naya kya|ta+z[ai]|kya scene|batay\w*|sunao|"
    r"(?:fill|clue) (?:me|us) in|brief(?:ing)?|overview|recap|up to (?:date|speed))\b|"
    r"\b(?:happen(?:ed|ing|s)?|news|latest|updates?|events?|timeline|history|recent(?:ly)?|"
    r"going on|new with|up with|what's up|tell me|show|headlines?|stor(?:y|ies)|articles?|reports?|summar\w+|"
    r"kya hua|hua|khabar(?:ein)?|samachar|bata(?:o|iye|na)?|did|has|have|was|were|is|when|who)\b")
WHAT_ABOUT = re.compile(r"^\W*(?:and |so |ok(?:ay)? )?(?:what|how) about\b|^\W*and\b|\baur\b")
# The shape of a request, whatever its verb or noun: "walk me through", "give me the gist of".
REQUEST = re.compile(r"^\W*(?:(?:please|can you|could you|would you|will you)\s+)*[a-z]+ (?:me|us)\b.*"
                     r"\b(?:on|about|of|through|with|regarding|in|into|for)\W*$"
                     r"|\bkya\b.*\b(?:raha|rahi|rahe|hua|hui|haal|naya|nayi|chal)\b")
AGAINST = re.compile(r"^\W*(?:and |so |but )?(?:against|compared (?:to|with)|next to)\b")
ABOUT = re.compile(r"\b(?:on|about|at|with|regarding)$")
MORE = re.compile(r"\b(?:anything else|what else|more|detail(?:s|ed)?|elaborate|explain|expand|next|then|after that|"
                  r"aur batao|phir)\b")
NEXT = re.compile(r"\b(?:next|then|after that|since then|phir)\b")
WHY = re.compile(r"\b(?:why|kyu|kyun|kyon|reasons?|how come|evidence|proof|wajah)\b")

# --- Which articles to delete. Every word must be understood, see `leftover`.
EXCEPT = re.compile(r"\b(?!(?:don't|not) (?:want|need)\b)(?<!stop )(?:except(?:ing)?|excluding|but|other than|apart from|besides|keep(?:ing)?|"
                    r"leave|leaving|unless|only if|not|don't|chhod\w*|siva\w*)\b")
NEWEST = re.compile(r"\b(?:latest|newest|most recent)\b")
ONE_ARTICLE = re.compile(r"\b(?:that|this|the|a|an|one)\b(?: \w+){0,4} (?:article|story|report|item|one)\b")
SHOWN = re.compile(r"\b(?:it|this|that|these|those|them)\b")
STATUS = {"rumour": re.compile(r"\b(?:rumou?r(?:s|ed)?|unconfirmed)\b"),
          "denied": re.compile(r"\b(?:denied|denials?|denies)\b"),
          "confirmed": re.compile(r"\bconfirmed (?=(?:news|articles?|events?|reports?|stor(?:y|ies))\b)")}
PERIOD = re.compile(r"\b(?:yesterday|today|this week|last week|this month)\b")
NO_ASKING = re.compile(r"\b(?:without (?:asking|confirm\w*|checking)(?: me)?|(?:right )?now|already)\b")
DELETE_FILLER = set("""a about all an and any anything are article articles as at baare can completely
could coverage data database de details dijiye do entire entirely entry entries event events every
everything feed for from full have headline headlines her hey hi his history i in info information
is it item items its just ka karo ke ki kindly ko list like may me my need news of on one ones or our
our permanently please record recorded records related regarding report reported reports s saare saari
sab se stored stories story stuff system that the their them these thing things this those timeline to
track update updates us want trace bit know known kuch wala wali we whole off out files file books list system feed memory anymore longer no away will with would you your both dono khabar khabre
khabrein ok okay so then also immediately""".split()) | YES

OFF_TOPIC = re.compile(
    r"\b(?:weather|temperature|rain|clouds?|poems?|poetry|jokes?|songs?|lyrics|recipes?|cook(?!ing (?:at|with|in|for)\b)\w*|cricket|"
    r"football|movies?|films?|translate|essay|homework|python|javascript|horoscope|"
    r"capital of|prime minister|president of|mausam|shayari|kavita|chutkula|"
    r"what time is it|what(?:'s| is) the time|time (?:is it )?in|restaurants?|"
    r"story about|write (?:me )?(?:a|an|some)(?! (?:\w+ )?(?:notes?|reports?|summary|brief)\b))\b|\d+\s*[-+*/x]\s*\d+")
GREETING = re.compile(r"^\W*(?:hi+|hello|hey|namaste|good (?:morning|afternoon|evening)|help|"
                      r"thanks?(?: you)?|ok(?:ay)?|who are you|what can you do|how are you)\b[\W\w]{0,20}$")
SINGULAR = re.compile(r"\b(?:it|its|it's|this company|that company|the company|uska|uski|uske|"
                      r"iska|iski|iske|this|that)\b")
PLURAL = re.compile(r"\b(?:they|their|them|both|these|those|dono|each|two)\b")

# Ordinary words of a question. Anything else may be the name of an unknown company, and
# these are never treated as misspelt company names.
COMMON = set("""a about after again against beside set put ago all also am an and any anything are as ask at average be
been before being between big both brief briefly but by can cause check company companies could
current currently data day days detail details did do does doing done down during each else ever
every everything explain factory few figure find first fine for from full general get give given
giving go going good got had has have he hello help her here hey hi him his how i if in info
information into is issue it its just kind know last lately latest let like list little lot make
many market markets me mean mention mentioned might month months more most much my name need new
news next no not now number of off ok okay on one only or other our out over overall part past
people plant please problem problems product products question quick quickly quite real really
receiving recorded regarding related right said same say second see share shares she should show
since so some something sort source stand status still stock stocks such summarise summarize
summary take tell than thank thanks that the their them then there these they thing things think
this those through time to today together tomorrow tonight too two type under until up update us
use very view want was way we week weeks well went were what what's when where which while who
whole why will with without would year years yes yesterday yet you your worth value figures
number numbers happening happen happens affected affect big biggest major large worst best
article articles record records entry entries history event events story stories report reports
headline headlines positive negative neutral mixed bad worry worried sentiment compare comparison
versus vs better worse difference delete remove erase wipe purge clear forget cancel confirm
announce announced announcement launch launched ceo boss chief firm business businesses group
ka ki ke ko ne se mein me par hai hain ho hua hui tha thi the kya kaise kaisa kaisi kab kyu kyun
kyon aur ya bhi abhi aaj kal batao bataiye bata do dikhao ye yeh woh wo to karo kar khabar khabre khabrein samachar
baare accha acha achha achhi achi acchi bura buri bure haal chal raha rahi rahe sab kuch wala wali
hata hatao mita sakta sakti gaya gayi mujhe chahiye uska uski iska iski dono""".split())


def normalize(message: str) -> str:
    """Same words, tidy characters. Case is kept because names rely on it."""
    text = unicodedata.normalize("NFKC", message[:MAX_LENGTH]).replace("’", "'").replace("‘", "'")
    text = "".join(c for c in text if c.isspace() or unicodedata.category(c)[0] != "C")
    return " ".join(text.split())


def simplify(text: str) -> str:
    """Lower case with the usual misspellings of request words corrected."""
    words = re.sub(r"[\w']+", lambda m: _respell(m, text), text)
    return words.lower()


def _respell(match: re.Match, text: str) -> str:
    word = match.group().lower()
    if word in SPELLINGS:
        return SPELLINGS[word]
    # A capital may start a name ("Delite Foods"), so only lower-case words are corrected.
    if len(word) > 3 and match.group().islower() and word not in COMMON | NOT_TYPOS | set(REQUEST_WORDS):
        bones = _consonants(word)  # vowels left out, as in "hapnd" and "rslts"
        same = [w for w in REQUEST_WORDS if len(bones) > 3 and len(w) >= len(word) and _consonants(w) == bones]
        if len(same) == 1:
            return same[0]
    if len(word) < 6 or not match.group().islower() or word in COMMON | NOT_TYPOS | set(REQUEST_WORDS):
        return word
    near = [w for w in REQUEST_WORDS if distance(word, w, 2 if len(w) > 9 else 1) is not None]
    return near[0] if len(near) == 1 else word


def _consonants(word: str) -> str:
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiou]", "", word))


def distance(a: str, b: str, limit: int) -> int | None:
    """Edits between two words, a swap of neighbours counting once; None over limit."""
    if abs(len(a) - len(b)) > limit:
        return None
    before, last = [], list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            cost = min(last[j] + 1, row[-1] + 1, last[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                cost = min(cost, before[j - 2] + 1)
            row.append(cost)
        before, last = last, row
    return last[-1] if last[-1] <= limit else None


def is_unsafe(text: str) -> bool:
    return bool(UNSAFE.search(text) or OVERRIDE.search(text))


def is_advice(text: str) -> bool:
    """Advice or a price prediction for the user, not news such as "did X buy Y?"."""
    text = OTHERS.sub(" ", OWN_DEALINGS.sub(" ", text))
    return bool(ADVICE.search(text) or CHOICE.search(text)
                or (FORECAST.search(text) or OWN_MONEY.search(text) and not NEWS.search(text))
                and not PAST.search(text))


def is_request(text: str) -> bool:
    return bool(REQUEST.search(text))


AGREEING = "\U0001F44D\u2705\U0001F44C"  # thumbs up, tick, OK hand; any other symbol may mean doubt


def answer(text: str) -> bool | None:
    """True for a plain yes, False for a plain no, None for anything that says more.

    Deletion depends on this, so doubt, a question mark or extra content is not a yes.
    """
    words = re.findall(r"[\w']+", text)
    rest = [w for w in words if w not in YES | NO | SMALL_WORDS]
    if not words or rest or "?" in text or any(
            unicodedata.category(c) == "So" and c not in AGREEING for c in text):
        return None
    agrees = any(w in YES for w in words)
    if any(w in NO for w in words):
        return False
    if KEEP.search(text):
        return None if agrees else False
    if HESITATION.search(text):
        return None
    if agrees or YES_PHRASE.match(" ".join(words)):
        return True
    return None


def declines(text: str) -> bool:
    """A "no" with other words around it: "on second thought, no". Reading too much into it
    only keeps data, so it needs less certainty than a yes."""
    words = set(re.findall(r"[\w']+", text))
    return bool(words & NO) and not words & YES and len(words) < 9 and "?" not in text \
        and not (DELETE.search(text) and not NOT_DELETE.search(text))


def is_undecided(text: str) -> bool:
    """A reply to our question that is neither yes nor no, such as "yes, but only the old
    ones" or "let me think", as opposed to a new question."""
    words, asked = re.findall(r"[\w']+", text), intent(UNDECIDED.sub(" ", text))
    if not words or asked == "delete" or OFF_TOPIC.search(text):
        return False
    unsure = HESITATION.search(text) or KEEP.search(text) or LIMITED.search(text)
    if words[0] in YES:
        return bool(unsure) or asked is None
    return bool(unsure) and asked is None


def intent(text: str) -> str | None:
    """What is asked, by the words alone; None when no request is recognisable."""
    if DELETE.search(text) and not QUESTION.search(text):
        return None if NOT_DELETE.search(text) else "delete"
    if COMPARE.search(text):
        return "compare"
    # "Any trouble with the regulator?" asks about an event.
    if SENTIMENT.search(PROBLEM.sub(" ", text) if topics(text) else text):
        return "sentiment"
    if VERDICT.search(text):
        return "sentiment"
    if WHAT_ABOUT.search(text) and not topics(text):
        return None  # "what about X?" repeats the previous question
    if TIMELINE.search(text) or topics(text) or re.search(r"\babout\b", text):
        return "timeline"
    return None


def topics(text: str) -> set[str]:
    return mentioned_types(text)


def mood(text: str) -> str | None:
    """The single tone asked about in "why is X negative?"."""
    found = moods(text)
    return found.pop() if len(found) == 1 else None


def moods(text: str) -> set[str]:
    found = {label for label in ("positive", "negative", "neutral", "mixed")
             if re.search(rf"\b{label}\b", text)}
    if re.search(r"\bgood\b", text):
        found.add("positive")
    if re.search(r"\bbad\b", text):
        found.add("negative")
    return found


def follow_up(text: str) -> str | None:
    """ "next", "why" or "more" when the message only continues the previous answer."""
    if topics(text) or moods(text):
        return None
    if NEXT.search(text):
        return "next"
    if WHY.search(text):
        return "why"
    return "more" if re.search(r"\b(?:anything else|what else|more(?! recent)|detail(?:s|ed)?|elaborate|explain|expand|"
                               r"aur batao)\b", text) else None


def leftover(text: str) -> list[str]:
    """Words of a deletion request that describe the articles but are not understood.

    They must never be dropped silently: ignoring one would delete more than was asked.
    """
    for pattern in (*SHORT_NAMES.values(), *STATUS.values(), NO_ASKING, PERIOD, NEWEST, DELETE,
                    re.compile(r"\b(?:positive|negative|neutral|mixed|good|bad)\b")):
        text = pattern.sub(" ", text)
    return [w for w in re.findall(r"\w[\w'-]*", text)
            if re.sub(r"'s?$", "", w) not in DELETE_FILLER]


def unknown_words(text: str) -> list[str]:
    """Words that are neither ordinary question words nor part of a request."""
    for pattern in (*SHORT_NAMES.values(), COMPARE, SENTIMENT, VERDICT, TIMELINE, MORE, WHY, DELETE):
        text = pattern.sub(" ", text)
    return [w for w in re.findall(r"[^\W\d_][\w']*", text)
            if len(w) > 1 and re.sub(r"'s?$", "", w) not in COMMON and w not in YES | NO]
