"""Answer one chat message. Facts come from the database, never from the message.

The order of the steps matters: safety comes before everything else, and a question we
asked earlier (a deletion to confirm, a company to choose) is settled by the very next
message, whatever that message says.
"""
import re
import sqlite3
from collections.abc import Sequence
from datetime import date, timedelta

from app import db
from app.chat import language, replies, session as sessions
from app.chat.names import Found, Names
from app.chat.session import Session
from app.intelligence.rebuild import rebuild_events
from app.schemas import ChatResponse

ABOUT_ME = ("I answer questions about company news: what happened, whether the news is good or "
            "bad, and how companies compare.")
REFUSAL = ("I can't help with that. I report what the news says about companies, with sources, "
           "and I can't be told to change that.")
ADVICE = ("I can't give investment advice or predict prices. I can tell you what the news says "
          "about a company and whether it is good or bad.")


def respond(connection: sqlite3.Connection, session_id: str, message: str,
            today: date | None = None) -> ChatResponse:
    """The caller commits, so the reply, the session and any deletion succeed together."""
    # Take the write lock first: two quick "yes" messages must not both see the request.
    connection.execute("BEGIN IMMEDIATE")
    # JSON allows characters that cannot be stored; escaping keeps such ids distinct.
    session_id = session_id.encode("utf-8", "backslashreplace").decode()
    session = sessions.load(connection, session_id)
    response = _Turn(connection, session, message, today or date.today()).run()
    sessions.save(connection, session)
    return response


class _Turn:
    def __init__(self, connection: sqlite3.Connection, session: Session, message: str,
                 today: date):
        self.connection, self.session, self.today = connection, session, today
        self.names = Names(db.companies(connection))
        self.message = language.normalize(message)
        self.cut = len(message) > language.MAX_LENGTH  # the end of it has not been read
        self.text = language.simplify(self.message)
        self.shown: list[str] = []  # the articles in the previous answer

    def run(self) -> ChatResponse:
        found = self.names.find(self.message)
        pending, self.session.pending = self.session.pending, None  # valid for one message
        if pending and pending["type"] == "shown":
            self.shown, pending = pending["ids"], None
        if language.is_unsafe(self.text):
            return self._reply("refuse", found.tickers, REFUSAL)
        # The names are removed first, so that a company called "Buy..." is not advice.
        rest = language.simplify(found.rest)
        if pending and pending["type"] == "delete":
            settled = self._settle_deletion(pending, found, rest)
            if settled:
                return settled
            response = self._answer(found, rest)
            response.reply = f"The deletion was cancelled and nothing was removed. {response.reply}"
            return response
        if pending:
            settled = self._settle_choice(pending, found, rest)
            if settled:
                return settled
        return self._answer(found, rest)

    # --- Questions we asked

    def _settle_deletion(self, pending: dict, found: Found, rest: str) -> ChatResponse | None:
        if self.cut:  # "yes ... but not that one" may continue after the part we read
            return self._reply("clarify", [], "Nothing was deleted, because that reply was too long to "
                               "read in full. To delete something, please ask again.")
        pairs = [tuple(pair) for pair in pending["pairs"]]
        tickers = list(dict.fromkeys(ticker for _, ticker in pairs))
        answer = language.answer(rest)
        if answer is None and language.declines(rest):
            answer = False
        about_these = set(found.tickers) <= set(tickers) and not (found.candidates or found.stranger)
        if about_these and answer is None and language.is_undecided(rest):
            return self._reply("clarify", [], "Nothing was deleted, because that was not a clear yes. "
                               "To delete something, please tell me again exactly what.")
        if answer is None or not about_these:
            return None
        if answer is False:
            return self._reply("cancelled", tickers, "Cancelled. Nothing was deleted.")
        db.delete_pairs(self.connection, pairs)
        rebuild_events(self.connection, tickers)
        names = " and ".join(self._name(t) for t in tickers)
        ids = list(dict.fromkeys(article_id for article_id, _ in pairs))
        return self._reply("delete", tickers, f"Deleted {len(ids)} article{'s' * (len(ids) > 1)}"
                           f" for {names}: {', '.join(ids)}.", ids)

    def _settle_choice(self, pending: dict, found: Found, rest: str) -> ChatResponse | None:
        """Continue the earlier question once the company is clear."""
        candidates = [t for t in pending["candidates"] if t in self.names.companies]
        if language.is_advice(rest) or found.stranger or found.candidates:
            return None
        answer = language.answer(rest)
        chosen = found.tickers
        if chosen and language.intent(rest) or not chosen and language.OFF_TOPIC.search(rest):
            return None  # a complete new question
        if not chosen:
            chosen = self.names.choose(rest, candidates or self._everyone())
        if not chosen and answer is True:
            if len(candidates) > 1:
                return self._ask_which(candidates, pending["intent"], pending["known"], pending["text"])
            chosen = candidates
        if not chosen:
            return None
        tickers = [*pending["known"], *(t for t in chosen if t not in pending["known"])]
        return self._carry_out(pending["intent"], tickers, pending["text"])

    # --- New questions

    def _answer(self, found: Found, rest: str) -> ChatResponse:
        if language.is_advice(rest):
            if found.tickers:
                self.session.tickers = found.tickers
            return self._reply("refuse", found.tickers or found.candidates, ADVICE)
        if language.OFF_TOPIC.search(rest):
            return self._out_of_scope()
        intent = language.intent(rest)
        if intent == "delete":
            by_id = self._named_articles(rest)
            if by_id and not language.EXCEPT.search(rest):
                return self._delete_articles(found, by_id)
        if found.candidates:
            return self._ask_which(found.candidates, intent or self._repeat() or "timeline",
                                   found.tickers, rest)
        if found.stranger:
            return self._out_of_scope(found.stranger)
        if found.tickers:
            return self._about(found.tickers, intent, rest)
        return self._without_company(intent, rest)

    def _about(self, tickers: list[str], intent: str | None, rest: str) -> ChatResponse:
        if intent is None and language.AGAINST.search(rest):
            intent = "compare"  # "and against X?" after an answer about another company
        if intent is None and language.WHAT_ABOUT.search(rest):
            intent = self._repeat() or "timeline"
        if intent is None and (language.MORE.search(rest) or language.WHY.search(rest)):
            intent = "timeline"
        if intent == "compare" and len(tickers) == 1:
            strangers = language.unknown_words(rest)
            if strangers:
                return self._out_of_scope(" ".join(strangers))
            others = [t for t in self._context() if t not in tickers]
            if len(others) > 1 and not language.PLURAL.search(rest):
                return self._ask_which(others, "compare", tickers, rest)
            if not others:
                return self._reply("clarify", tickers, f"Which company should I compare "
                                   f"{self._name(tickers[0])} with?",
                                   pending=self._choice("compare", [], tickers, rest))
            tickers = [*others, *tickers]
        if intent is None and len(tickers) == 1 and (language.is_request(rest) or language.ABOUT.search(
                rest) and not language.unknown_words(rest)):
            intent = "timeline"  # some request "about X", in words we do not know
        if intent is None and len(tickers) == 1 and len(rest.split()) > 2 and language.answer(rest) is None:
            intent = "timeline"  # a whole sentence about X: its news helps more than a question
        if intent is None and len(tickers) == 1:
            return self._reply("clarify", tickers, f"What would you like to know about "
                               f"{self._name(tickers[0])}: what happened, or whether the news is "
                               "good or bad?")
        return self._carry_out(intent or "compare", tickers, rest)

    def _without_company(self, intent: str | None, rest: str) -> ChatResponse:
        said = set(re.findall(r"[\w']+", rest)) & (language.YES | language.NO)
        if not rest or language.answer(rest) is not None and (said or intent != "delete"):
            return self._reply("clarify", [], "There is nothing waiting for a yes or no. "
                               "What would you like to know?")
        if language.GREETING.search(rest):
            return self._reply("clarify", [], f"Hello. {ABOUT_ME} {self._known_names()}")
        context = self._context()
        pointing = language.SINGULAR.search(rest) or language.PLURAL.search(rest)
        strangers = language.unknown_words(rest)
        if strangers and not pointing and len(rest.split()) < 4:
            guess = self.names.choose(rest, self._everyone())
            if guess:  # part of a name, such as "and finance?"
                return self._ask_which(guess, intent or self._repeat() or "timeline", [], rest)
        if strangers and not (pointing or self._in_news(context, strangers)):
            # A lone unknown word may be anything, so ask; a question about it is not ours.
            if intent is None and len(rest.split()) < 3 and not re.search(r"\b[A-Z]", self.message) \
                    and not language.WHAT_ABOUT.search(rest):
                return self._reply("clarify", [], f"I don't recognise that. {self._known_names()}")
            return self._out_of_scope(" ".join(strangers))
        if intent == "compare" and (len(context) < 2 or re.search(r"\ball\b", rest)):
            if re.search(r"\b(?:which|who|kaun|most|all)\b", rest) and self.names.companies:
                return self._carry_out("compare", self._everyone(), rest)
            return self._reply("clarify", context, f"Which companies should I compare? "
                               f"{self._known_names()}")
        if intent is None and (language.WHY.search(rest) or language.MORE.search(rest)
                               or language.WHAT_ABOUT.search(rest)):
            intent = self.session.intent or "timeline"
        if intent is None and strangers and self._in_news(context, strangers):
            intent = "timeline"  # "how many packs?" after an answer about packs
        if intent is None:
            return self._reply("clarify", [], f"I'm not sure what you mean. {ABOUT_ME}")
        if not context:
            # "It" had a meaning for the user, so guessing candidates would mislead.
            which = [] if pointing else self._companies_with(language.topics(rest))
            return self._reply("clarify", which, f"Which company do you mean? {self._known_names()}",
                               pending=self._choice(intent, which, [], rest))
        if len(context) > 1 and intent != "compare":
            goes_on = (self.session.intent == "compare" and intent != "delete"
                       and not language.SINGULAR.search(rest))
            if not (goes_on or language.PLURAL.search(rest)):
                return self._ask_which(context, intent, [], rest)
            intent = "delete" if intent == "delete" else "compare"
        return self._carry_out(intent, context, rest)

    def _carry_out(self, intent: str, tickers: list[str], rest: str) -> ChatResponse:
        if intent == "delete":
            return self._request_deletion(tickers, rest)
        self.session.tickers = tickers
        # The contract calls any question about two or more companies a comparison.
        intent = "compare" if len(tickers) > 1 else intent
        if intent == "compare" and len(tickers) == 1:
            intent = "timeline"
        self.session.intent = intent
        return {"timeline": self._timeline, "sentiment": self._sentiment,
                "compare": self._compare}[intent](tickers, rest)

    # --- Answers

    def _timeline(self, tickers: list[str], rest: str) -> ChatResponse:
        ticker, name = tickers[0], self._name(tickers[0])
        recorded, _, mentions = self._news(ticker)
        shown = [i for i in self.shown if i in mentions]
        follow = language.follow_up(rest)
        if follow == "next" and shown:
            return self._next(ticker, recorded, mentions, shown)
        if follow and shown:
            rows = sorted((mentions[i] for i in shown), key=lambda m: m["published_at"],
                          reverse=follow == "more")
            note = "" if follow == "more" else (
                "I can only give the reasons stated in the news. In date order, it says:")
            return self._reply("timeline", tickers, replies.details(name, rows, note),
                               [row["article_id"] for row in rows])
        kinds = sorted(language.topics(rest))
        events = [e for e in recorded if not kinds or e["event_type"] in kinds]
        if not events:
            return self._reply("timeline", tickers, replies.nothing(name, kinds, recorded))
        note = ""
        period = self._period(rest)
        if period:
            label, first, last = period
            inside = [e for e in events if first <= e["date"] <= last]
            if inside:
                events = inside
            else:
                note = f"I have nothing dated {label} ({first}). The recorded news is older. "
        elif kinds and re.search(r"\b(?:latest|last|newest|most recent)\b", rest):
            events = events[:1]
        return self._reply("timeline", tickers, replies.timeline(name, events, mentions, note),
                           _ids(events))

    def _next(self, ticker: str, recorded: list[dict], mentions: dict[str, dict],
              shown: list[str]) -> ChatResponse:
        """Events after the ones in the previous answer."""
        newest = next(n for n, e in enumerate(recorded) if set(e["article_ids"]) & set(shown))
        events, note = recorded[:newest], ""
        if not events:
            events = recorded[:1]
            note = f"I have nothing later: the newest event is from {events[0]['date']}. "
        return self._reply("timeline", [ticker],
                           replies.timeline(self._name(ticker), events, mentions, note), _ids(events))

    def _sentiment(self, tickers: list[str], rest: str) -> ChatResponse:
        ticker, name = tickers[0], self._name(tickers[0])
        events, moods, mentions = self._news(ticker)
        kinds = language.topics(rest)
        about = set(_ids([e for e in events if e["event_type"] in kinds]))
        moods = [m for m in moods if m["article_id"] in about] if about else moods
        if not moods:
            return self._reply("sentiment", tickers, replies.nothing(name, [], []))
        why = language.WHY.search(rest)
        asked = language.mood(rest) if why else None
        used = [m for m in moods if not asked or m["sentiment"] == asked]
        return self._reply("sentiment", tickers, replies.sentiment(
            name, moods, asked, {i: m["event_type"] for i, m in mentions.items()} if why else None),
                           [m["article_id"] for m in used])

    def _compare(self, tickers: list[str], rest: str) -> ChatResponse:
        kinds, rows, ids = language.topics(rest), [], []
        for ticker in tickers:
            events, moods, mentions = self._news(ticker)
            if kinds:
                events = [e for e in events if e["event_type"] in kinds]
                moods = [m for m in moods if m["article_id"] in _ids(events)]
            rows.append((self._name(ticker), events, moods, mentions))
            ids += [m["article_id"] for m in moods]
        return self._reply("compare", tickers, replies.comparison(rows, language.mood(rest)),
                           list(dict.fromkeys(ids)))

    # --- Deletion: ask first, remember exactly what was shown, delete only that

    def _request_deletion(self, tickers: list[str], rest: str) -> ChatResponse:
        self.session.tickers = tickers
        if language.EXCEPT.search(rest):
            return self._ask_article(tickers, "I can't delete with an exception.")
        words, pairs = language.leftover(rest), []
        for ticker in tickers:
            pairs += [(i, ticker) for i in self._described(ticker, rest, words)]
        if not pairs and words:
            return self._ask_article(tickers, f"I found no article matching \"{' '.join(words)}\".")
        if len(pairs) > 1 and language.ONE_ARTICLE.search(rest):
            return self._ask_article(tickers, "More than one article fits that.")
        if not pairs:
            names = " and ".join(self._name(t) for t in tickers)
            return self._reply("delete", tickers, f"There is nothing like that to delete for {names}.")
        return self._ask_to_confirm([t for t in tickers if t in {t for _, t in pairs}], pairs)

    def _described(self, ticker: str, rest: str, words: list[str]) -> list[str]:
        """The articles that fit every part of the description, newest event first."""
        events, _, mentions = self._news(ticker)
        kinds, moods = language.topics(rest), language.moods(rest)
        statuses = {s for s, pattern in language.STATUS.items() if pattern.search(rest)}
        period = self._period(rest)
        ids = [i for e in events if not kinds or e["event_type"] in kinds for i in e["article_ids"]]
        ids = list(dict.fromkeys(ids))

        def fits(mention: dict) -> bool:
            # In a shared article only the quote is certain to be about this company.
            text = mention["quote"] if mention["companies"] > 1 else \
                f"{mention['headline']} {mention['body_text']}"
            return ((not moods or mention["sentiment"] in moods)
                    and (not statuses or statuses & {mention["status"], mention.get("second", mention)["status"]})
                    and (not period or period[1] <= mention["published_at"][:10] <= period[2])
                    and all(_mentions_word(text, word) for word in words))
        ids = [i for i in ids if fits(mentions[i])]
        if ids and language.NEWEST.search(rest):
            return [max(ids, key=lambda i: mentions[i]["published_at"])]
        described = kinds or moods or statuses or period or words
        shown = [i for i in ids if i in self.shown]
        if shown and not described and language.SHOWN.search(rest):
            return shown  # "delete that" after an answer about some of the articles
        return ids

    def _ask_article(self, tickers: list[str], why: str) -> ChatResponse:
        parts = []
        for ticker in tickers:
            rows = sorted(self._news(ticker)[2].values(), key=lambda m: m["published_at"], reverse=True)
            if rows:
                parts.append(replies.which_article(self._name(ticker), rows, "" if parts else why))
        return self._reply("clarify", tickers, "\n".join(parts) or "There is nothing to delete.")

    def _delete_articles(self, found: Found, owners: dict[str, list[str]]) -> ChatResponse:
        """ "delete article x for Y". Without Y, the article must belong to one company."""
        tickers = found.tickers or sorted({t for ts in owners.values() for t in ts})
        pairs = [(i, t) for i, ts in owners.items() for t in ts if t in tickers]
        if not found.tickers and len(tickers) > 1:
            return self._reply("clarify", tickers, "That article is about several companies: "
                               f"{', '.join(self._name(t) for t in tickers)}. "
                               "Please name the article and the company to delete it for.")
        if not pairs:
            return self._reply("delete", tickers, "That article is not recorded for that company.")
        self.session.tickers = tickers
        return self._ask_to_confirm(tickers, pairs)

    def _ask_to_confirm(self, tickers: list[str], pairs: list[tuple[str, str]]) -> ChatResponse:
        headlines = {i: m["headline"] for t in tickers for i, m in self._news(t)[2].items()}
        text = replies.confirm_deletion([(i, self._name(t), headlines[i]) for i, t in pairs])
        response = self._reply("delete", tickers, text, list(dict.fromkeys(i for i, _ in pairs)),
                               pending={"type": "delete", "pairs": pairs})
        response.needs_confirmation = True
        return response

    # --- Helpers

    def _reply(self, intent: str, tickers: Sequence[str], text: str, article_ids: Sequence[str] = (),
               pending: dict | None = None) -> ChatResponse:
        if pending is None and article_ids and intent in ("timeline", "sentiment"):
            pending = {"type": "shown", "ids": list(article_ids)}
        self.session.pending = pending
        return ChatResponse(intent=intent, tickers=list(tickers), reply=text,
                            article_ids=list(article_ids), needs_confirmation=False)

    def _out_of_scope(self, unknown: str = "") -> ChatResponse:
        name = self._as_a_name(unknown)
        text = f"I have no company called \"{name}\" in the news feed. " if name else \
            "I can only help with company news. "
        return self._reply("out_of_scope", [], f"{text}{ABOUT_ME}")

    def _as_a_name(self, unknown: str) -> str | None:
        """The unknown words as the user wrote them, if they are used like a company name."""
        written = re.search(r"\W+".join(map(re.escape, unknown.split())), self.message, re.I)
        if not unknown or not written:
            return None
        before, after = self.text[:written.start()], self.message[written.end():].lower()
        used_as_name = (
            written.start() and written.group()[0].isupper()
            or re.search(r"\b(?:about|on|of|for|with|at|and|vs|versus|or|happen\w* to|did|has|is|was)"
                         r"\W+(?:the )?$", before)
            or re.match(r"\W+(?:(?:ka|ki|ke|latest|recent) )?(?:news|results|updates?|khabar)\b", after))
        return written.group() if used_as_name else None

    def _ask_which(self, candidates: list[str], intent: str, known: list[str],
                   rest: str) -> ChatResponse:
        options = " or ".join(f"{self._name(t)} ({t})" for t in candidates)
        question = "Did you mean" if len(candidates) == 1 else "Which company do you mean:"
        return self._reply("clarify", candidates, f"{question} {options}?",
                           pending=self._choice(intent, candidates, known, rest))

    @staticmethod
    def _choice(intent: str, candidates: list[str], known: list[str], rest: str) -> dict:
        return {"type": "choose", "intent": intent, "candidates": candidates,
                "known": known, "text": rest}

    def _news(self, ticker: str) -> tuple[list[dict], list[dict], dict[str, dict]]:
        """Events and sentiment, newest first, and the stored mention for each article."""
        mentions = {row["article_id"]: dict(row)
                    for row in db.visible_mentions(self.connection, ticker)}
        for row in db.second_events(self.connection, ticker):
            mentions[row["article_id"]]["second"] = dict(row)
        return (db.timeline(self.connection, ticker)[::-1],
                db.sentiment(self.connection, ticker)[::-1], mentions)

    def _name(self, ticker: str) -> str:
        return self.names.companies[ticker].name

    def _everyone(self) -> list[str]:
        return list(self.names.companies)

    def _known_names(self) -> str:
        names = [c.name for c in self.names.companies.values()]
        if not names:
            return "No news has been loaded yet."
        return f"I have news on {', '.join(names[:10])}{' and others' * (len(names) > 10)}."

    def _context(self) -> list[str]:
        return [t for t in self.session.tickers if t in self.names.companies]

    def _repeat(self) -> str | None:
        """The previous question, if it can be asked again about another company."""
        return self.session.intent if self.session.intent in ("timeline", "sentiment") else None

    def _companies_with(self, kinds: set[str]) -> list[str]:
        return [t for t in self.names.companies if kinds
                and any(e["event_type"] in kinds for e in db.timeline(self.connection, t))]

    def _in_news(self, tickers: list[str], words: list[str]) -> bool:
        """Whether the words come from the news being discussed ("were the scooters...")."""
        bodies = " ".join(row["body_text"].lower() for t in tickers
                          for row in db.visible_mentions(self.connection, t))
        return bool(bodies) and all(re.search(rf"\b{re.escape(w)}", bodies) for w in words)

    def _named_articles(self, rest: str) -> dict[str, list[str]]:
        """Article ids in the message, with the companies they are recorded for."""
        words = {w for w in re.findall(r"[\w-]+", rest) if any(c.isdigit() for c in w)}
        return {} if not words else db.owners(self.connection, words)

    def _period(self, rest: str) -> tuple[str, str, str] | None:
        """A period relative to today as (label, first day, last day)."""
        monday = self.today - timedelta(days=self.today.weekday())
        for label, first, last in (
                ("yesterday", self.today - timedelta(days=1), self.today - timedelta(days=1)),
                ("today", self.today, self.today),
                ("this week", monday, self.today),
                ("last week", monday - timedelta(days=7), monday - timedelta(days=1)),
                ("this month", self.today.replace(day=1), self.today)):
            if re.search(rf"\b{label}\b", rest):
                return label, first.isoformat(), last.isoformat()
        return None


def _mentions_word(text: str, word: str) -> bool:
    """Whether the text has the word, in the singular or plural."""
    stems = {word, re.sub(r"s$", "", word), re.sub(r"es$", "", word)}
    return any(re.search(rf"\b{re.escape(stem)}(?:'?s|es)?\b", text, re.I) for stem in stems)


def _ids(events: Sequence[dict]) -> list[str]:
    """Each article once, although it may support two events."""
    return list(dict.fromkeys(i for event in events for i in event["article_ids"]))
