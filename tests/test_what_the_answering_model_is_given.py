"""One module of the assistant knows what the answering model is given for one question: the question as searched, the
passages found and the sentences given, the chosen and their neighbours, with their quote numbers and scores (spec
"complex questions", "One place that knows what the answering model is given", candidate 4). Asked here with plain
values, of a search index that finds what the test says and of the fake reranking model, each keeping what it was
asked; then of the wiki's own search index, with what the question record of an answer given over the HTTP API keeps.
"""

import re
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace

from course_work.deps import get_search_index
from course_work.services.assistant_settings import ASSISTANT
from course_work.services.indexing_settings import INDEXING_SETTINGS
from course_work.services.rag.ai_retrieval import SYSTEM_PROMPT_TEMPLATE, datamarked, estimated_tokens, unmarked
from course_work.services.rag.given import Numbers, given_for
from course_work.services.search_index import Found, Passage
from measurement import not_found
from measurement.not_found import relevance_limit
from tests.answers import ranked
from tests.api import WikiClient, add_first_system_administrator, auth_header, login
from tests.assistant import in_force, set_assistant
from tests.chat import NAMING_EVERY_PASSAGE, add_indexed_page, sources_of, sse_events, start_session
from tests.fakes import FakeRerankingModel
from tests.question_records import records

HUB, ASKER, CHAT_SESSION = (uuid.UUID(int=n) for n in (1, 2, 3))
# A passage of one sentence, of about 800 tokens by the estimate.
FILLER = " ".join(["filler"] * 200)
# The (number, text) of each sentence in the system prompt, as the answering model was sent it.
SENTENCE_IN_THE_PROMPT = re.compile(r'<sentence id="(\d+)">\n(.*?)\n</sentence>', flags=re.DOTALL)


def passage(position: int, text: str, page: int = 4) -> Passage:
    """The passage at `position` of the text of the page numbered `page`."""
    return Passage(
        id=uuid.UUID(int=10 * (page - 3) + position), page_id=uuid.UUID(int=page), hub_id=HUB, attachment_id=None,
        page_version_id=uuid.UUID(int=5), attachment_version_id=None, source_type="page", position=position,
        text=text, distance=0.3, meaning_place=position + 1, word_place=None,
    )  # fmt: skip


class IndexFinding:
    """A search index that finds `passages` for every question, and keeps how each search was asked."""

    def __init__(self, *passages: Passage):
        self.passages = list(passages)
        self.searched: list[tuple] = []

    async def search(self, query, hub_ids, *, asker=None, chat_session=None):
        self.searched.append((query, list(hub_ids), asker, chat_session))
        return Found(self.passages, nearest=0.3, by_words=False)


LEAVE = passage(0, "Leave is 25 days a year. Ask your lead.")
LUNCH = passage(1, "Ask your lead. Lunch is at noon. The office opens at nine.")
SCORES = {
    "Lunch is at noon.": 0.9,
    "Leave is 25 days a year.": 0.7,
    "Ask your lead.": 0.4,
    "The office opens at nine.": 0.2,
}


async def test_the_sentences_given_are_the_best_of_the_passages_found_numbered_in_the_order_of_reading():
    index, reranking = IndexFinding(LEAVE, LUNCH), FakeRerankingModel(SCORES)

    given = await given_for(
        index, reranking, question="When is lunch?", earlier_questions=[], hub=HUB, asker=ASKER,
        chat_session=CHAT_SESSION, numbers=Numbers(sentences_given=3, neighbours_each_side=0),
    )  # fmt: skip

    assert given.question_as_searched == "When is lunch?"
    assert list(given.found) == [LEAVE, LUNCH]
    # The three best, as the page's passages follow one another and not best first. A sentence found in two passages
    # counts once, with the passage it was first found in.
    assert [(s.number, s.text, s.passage, s.score) for s in given.sentences] == [
        (1, "Leave is 25 days a year.", LEAVE, 0.7),
        (2, "Ask your lead.", LEAVE, 0.4),
        (3, "Lunch is at noon.", LUNCH, 0.9),
    ]
    assert given.given_as == ["chosen", "chosen", "chosen"]


async def test_a_chosen_sentence_is_given_with_the_sentences_next_to_it_in_its_passage_as_many_as_the_numbers_say():
    steps = passage(0, "Open the form. Fill it in. Sign it. Send it to HR. Wait for the mail.")
    asked = dict(question="How do I sign?", earlier_questions=[], hub=HUB)
    given = {}
    for beside in (0, 1, 2):
        numbers = Numbers(sentences_given=1, neighbours_each_side=beside)
        reranking = FakeRerankingModel({"Sign it.": 0.9}, otherwise=0.1)
        given[beside] = await given_for(IndexFinding(steps, LUNCH), reranking, **asked, numbers=numbers)

    assert [[(s.number, s.text, s.given_as) for s in given[beside].sentences] for beside in (0, 1, 2)] == [
        [(1, "Sign it.", "chosen")],
        [(1, "Fill it in.", "neighbour"), (2, "Sign it.", "chosen"), (3, "Send it to HR.", "neighbour")],
        [
            (1, "Open the form.", "neighbour"),
            (2, "Fill it in.", "neighbour"),
            (3, "Sign it.", "chosen"),
            (4, "Send it to HR.", "neighbour"),
            (5, "Wait for the mail.", "neighbour"),
        ],
    ]
    # A neighbour has the score the reranking model gave it, and the best score is the chosen sentence's.
    assert (given[1].scores, given[1].best_score) == ([0.1, 0.9, 0.1], 0.9)
    # No neighbour is taken from another passage, and the passages kept are those of the sentences given.
    assert given[2].passages_kept == [steps]


async def test_the_first_sentence_of_a_later_passage_is_a_neighbour_only_with_passage_overlap_0():
    later = passage(1, "the form by Friday. Sign it. Send it to HR.")
    asked = dict(question="How do I sign?", earlier_questions=[], hub=HUB)
    given = {}
    for overlap in (50, 0):
        numbers = Numbers(sentences_given=1, neighbours_each_side=1, passage_overlap=overlap)
        reranking = FakeRerankingModel({"Sign it.": 0.9}, otherwise=0.1)
        given[overlap] = await given_for(IndexFinding(later), reranking, **asked, numbers=numbers)

    # While passages overlap, a passage after the first may begin with the cut tail of the one before.
    assert [[s.text for s in given[overlap].sentences] for overlap in (50, 0)] == [
        ["Sign it.", "Send it to HR."],
        ["the form by Friday.", "Sign it.", "Send it to HR."],
    ]


async def test_a_neighbour_that_also_stands_in_a_passage_found_earlier_is_given_in_the_passage_of_its_chosen_sentence():
    parking = passage(0, "Parking is free. Contact HR for questions. Bikes go in the shed.", page=6)
    form = passage(0, "Open the form. Sign it. Contact HR for questions.")
    first, later = passage(0, "Open the form. Fill it in. Sign it."), passage(1, "Sign it. Send it to HR. Wait a day.")
    asked = dict(question="How do I sign?", earlier_questions=[], hub=HUB)
    numbers = Numbers(sentences_given=1, neighbours_each_side=1)

    # Two pages share a sentence, and the one that holds no chosen sentence is found first.
    shared = await given_for(
        IndexFinding(parking, form), FakeRerankingModel({"Sign it.": 0.9}, otherwise=0.1), **asked, numbers=numbers
    )
    # Passages overlap, and the later one, which begins with the last sentence of the first, is found first.
    overlapping = await given_for(
        IndexFinding(later, first), FakeRerankingModel({"Fill it in.": 0.9}, otherwise=0.1), **asked, numbers=numbers
    )

    # The shared sentence follows the procedure it is a step of, in that page's group, with that page as its source.
    assert [(s.number, s.text, s.given_as, s.passage) for s in shared.sentences] == [
        (1, "Open the form.", "neighbour", form),
        (2, "Sign it.", "chosen", form),
        (3, "Contact HR for questions.", "neighbour", form),
    ]
    assert shared.passages_kept == [form]
    # The neighbour stands whole at the end of the chosen sentence's passage, not as the first of the later one.
    assert [(s.number, s.text, s.given_as, s.passage) for s in overlapping.sentences] == [
        (1, "Open the form.", "neighbour", first),
        (2, "Fill it in.", "chosen", first),
        (3, "Sign it.", "neighbour", first),
    ]
    assert overlapping.passages_kept == [first]


async def test_the_question_as_searched_is_the_question_as_asked_for_a_first_and_for_a_later_question():
    asked = {}
    for earlier in ([], ["How many days of leave are there?", "Who approves it?"]):
        index, reranking = IndexFinding(LEAVE, LUNCH), FakeRerankingModel(SCORES)
        given = await given_for(
            index, reranking, question="And lunch?", earlier_questions=earlier, hub=HUB, asker=ASKER,
            chat_session=CHAT_SESSION, numbers=Numbers(sentences_given=3),
        )  # fmt: skip
        asked[len(earlier)] = (given, [query for query, *_ in index.searched], [query for query, _ in reranking.asked])

    first, later = asked[0], asked[2]
    # The search and the reranking model are given the question asked now, alone; the earlier questions change nothing.
    assert first[1:] == later[1:] == (["And lunch?"], ["And lunch?"])
    assert first[0].question_as_searched == later[0].question_as_searched == "And lunch?"
    assert first[0] == later[0]


async def test_every_search_is_told_who_asks_and_in_which_chat_session_and_looks_in_the_hub_alone():
    index = IndexFinding(LEAVE)

    await given_for(
        index, FakeRerankingModel(), question="Leave?", earlier_questions=[], hub=HUB, asker=ASKER,
        chat_session=CHAT_SESSION, numbers=Numbers(),
    )  # fmt: skip
    # As the script that measures the relevance limit asks: nobody asks, in no chat session.
    await given_for(index, FakeRerankingModel(), question="Leave?", earlier_questions=[], hub=HUB, numbers=Numbers())

    assert index.searched == [("Leave?", [HUB], ASKER, CHAT_SESSION), ("Leave?", [HUB], None, None)]


async def test_the_number_that_survive_the_prompts_limit_gives_the_quote_numbers_the_scores_and_the_passages_kept():
    badges = passage(2, "Badges are worn.")
    scores = SCORES | {"Badges are worn.": 0.1}
    asked = dict(
        question="When is lunch?", earlier_questions=[], hub=HUB,
        numbers=Numbers(sentences_given=3, neighbours_each_side=0),
    )  # fmt: skip

    whole = await given_for(IndexFinding(badges, LEAVE, LUNCH), FakeRerankingModel(scores), **asked)
    cut = await given_for(IndexFinding(badges, LEAVE, LUNCH), FakeRerankingModel(scores), **asked, surviving=1)

    # Before the cut: the three best in the order of reading, and the passages a sentence given came from, in the
    # order they were found.
    assert [(s.number, s.text) for s in whole.sentences] == [
        (1, "Leave is 25 days a year."),
        (2, "Ask your lead."),
        (3, "Lunch is at noon."),
    ]
    assert (whole.scores, whole.passages_kept) == ([0.7, 0.4, 0.9], [LEAVE, LUNCH])
    # After it the worst are left out; those left are numbered anew, and only their passages are kept in the record.
    assert [(s.number, s.text) for s in cut.sentences] == [(1, "Lunch is at noon.")]
    assert (cut.scores, cut.passages_kept, list(cut.found)) == ([0.9], [LUNCH], [badges, LEAVE, LUNCH])
    assert cut == whole.within(1)
    # The score the relevance limit reads is the best sentence's, whatever the cut.
    assert whole.best_score == cut.best_score == 0.9


async def test_the_cut_leaves_out_the_worst_chosen_sentence_with_the_neighbours_no_other_chosen_sentence_needs():
    steps = passage(0, "Open the form. Fill it in. Sign it. Send it to HR.")
    scores = {"Fill it in.": 0.9, "Sign it.": 0.8, "Lunch is at noon.": 0.7}
    asked = dict(
        question="How do I sign?", earlier_questions=[], hub=HUB,
        numbers=Numbers(sentences_given=3, neighbours_each_side=1, passage_overlap=0),
    )  # fmt: skip

    async def surviving(count: int | None) -> list[tuple[int, str, str]]:
        index, reranking = IndexFinding(steps, LUNCH), FakeRerankingModel(scores, otherwise=0.1)
        given = await given_for(index, reranking, **asked, surviving=count)
        return [(s.number, s.text, s.given_as) for s in given.sentences]

    first_passage = [(1, "Open the form.", "neighbour"), (2, "Fill it in.", "chosen"), (3, "Sign it.", "chosen")]
    assert await surviving(None) == [
        *first_passage,
        (4, "Send it to HR.", "neighbour"),
        (5, "Ask your lead.", "neighbour"),
        (6, "Lunch is at noon.", "chosen"),
        (7, "The office opens at nine.", "neighbour"),
    ]
    # As many as a question record keeps scores of survived: the number says which cut was made. The worst chosen
    # sentence goes with both its neighbours.
    assert await surviving(4) == [*first_passage, (4, "Send it to HR.", "neighbour")]
    assert await surviving(6) == await surviving(5) == await surviving(4)
    # The next worst stays as the neighbour of the best; the neighbour only it needed goes.
    assert await surviving(3) == [*first_passage[:2], (3, "Sign it.", "neighbour")]
    assert (await surviving(2), await surviving(0)) == ([], [])


async def test_passages_holding_no_sentence_give_none_and_the_reranking_model_is_not_asked():
    reranking = FakeRerankingModel()

    given = await given_for(
        IndexFinding(passage(0, "  ")), reranking, question="Leave?", earlier_questions=[], hub=HUB, numbers=Numbers()
    )

    assert (given.sentences, given.best_score, reranking.asked) == ([], None, [])


def test_the_numbers_are_those_of_the_wiki_wide_settings_in_force_and_the_wikis_defaults_when_left_out():
    assistant = {"sentences_given": 4, "neighbours_each_side": 2, "chat_exchanges_sent": 3, "prompt_max_tokens": 16_500}
    indexing = {"passage_size_tokens": 500, "passage_overlap_tokens": 0}

    assert (Numbers.of(assistant, indexing), Numbers()) == (
        Numbers(sentences_given=4, neighbours_each_side=2, passage_overlap=0),
        Numbers(sentences_given=10, neighbours_each_side=2, passage_overlap=50),
    )


# ---------- the answer is built on it ----------


async def test_asked_again_with_what_a_question_record_keeps_the_module_gives_what_the_answer_was_built_from(
    client: WikiClient, monkeypatch
):
    """Over the HTTP API, then of the module on the API's database account, as the evaluation's rebuild asks it: a
    prompt cut at its limit, whose number of sentences that survived is taken from the record."""
    await add_first_system_administrator(client, "given@test.com")
    token = await login(client, "given@test.com")
    hub_id, _ = await add_indexed_page(client, token, "Notes", "|".join(f"note {i} {FILLER}" for i in range(8)))
    other_hub_id, _ = await add_indexed_page(client, token, "Elsewhere", f"note 7 {FILLER}")
    session_id = await start_session(client, token, hub_id)
    question = "note 7"
    found = await client.search_index.search(question, [uuid.UUID(hub_id)])
    # The reranking model's order is not the search's: the passage found last fits best.
    ranked(client, *(p.text for p in reversed(found)))
    # Room for the system prompt, the question and about three and a half sentences, of the four given.
    passage_tokens = estimated_tokens(datamarked(found[0].text))
    limit = estimated_tokens(SYSTEM_PROMPT_TEMPLATE + question) + int(3.5 * passage_tokens)
    in_force(monkeypatch, prompt_max_tokens=limit)
    await set_assistant(client, auth_header(token), sentences_given=4)
    client.providers.local.answering.answer = NAMING_EVERY_PASSAGE

    answered = await client.post(
        f"/chat/sessions/{session_id}/messages", headers=auth_header(token), json={"content": question}
    )

    assert answered.status_code == 200, answered.text
    [record] = await records(client)
    assert len(record.reranking_scores) == 3
    async with client.sessions() as db:
        numbers = Numbers.of(await ASSISTANT.get(db), await INDEXING_SETTINGS.get(db))
    asked = dict(question=record.question, earlier_questions=[], numbers=numbers, asker=record.asker_id)
    index, reranking = client.app.dependency_overrides[get_search_index](), client.providers.reranking
    given = await given_for(
        index, reranking, **asked, hub=record.hub_id, chat_session=record.session_id,
        surviving=len(record.reranking_scores),
    )  # fmt: skip

    assert numbers == Numbers(sentences_given=4)
    assert (given.scores, [p.recorded() for p in given.passages_kept]) == (record.reranking_scores, record.found)
    assert given.given_as == record.given_as == ["chosen"] * 3
    assert [p.text for p in given.passages_kept] == [p.text for p in found[-3:]]
    # A quote number is the same to the answering model, to the asker and in the record.
    numbered = [(s.number, s.text) for s in given.sentences]
    prompt, _ = client.providers.local.answering.received
    assert numbered == [(int(n), unmarked(text)) for n, text in SENTENCE_IN_THE_PROMPT.findall(prompt)]
    assert numbered == [(q["number"], q["content"]) for q in sources_of(sse_events(answered.text))]
    assert numbered == [(q["number"], q["text"]) for q in record.quotes]
    # The search looks in the chat session's hub alone, whatever hub it is asked of, and finds nothing for nobody.
    elsewhere = await given_for(index, reranking, **asked, hub=uuid.UUID(other_hub_id), chat_session=record.session_id)
    nobody = await given_for(
        index, reranking, question=question, earlier_questions=[], numbers=numbers, hub=record.hub_id
    )
    assert (list(elsewhere.found), list(nobody.found)) == ([], [])


async def test_an_answer_is_given_as_many_sentences_as_the_assistants_wiki_wide_setting_says(client: WikiClient):
    """Over the HTTP API, with room in the prompt for every sentence found: the number set by a system administrator
    is the number given, not the wiki's default."""
    await add_first_system_administrator(client, "number@test.com")
    token = await login(client, "number@test.com")
    hub_id, _ = await add_indexed_page(client, token, "Notes", "|".join(f"note {i} of the office" for i in range(4)))
    session_id = await start_session(client, token, hub_id)
    found = await client.search_index.search("note", [uuid.UUID(hub_id)])
    best_first = [p.text for p in reversed(found)]
    ranked(client, *best_first)
    await set_assistant(client, auth_header(token), sentences_given=2)
    client.providers.local.answering.answer = NAMING_EVERY_PASSAGE

    answered = await client.post(
        f"/chat/sessions/{session_id}/messages", headers=auth_header(token), json={"content": "note"}
    )

    assert answered.status_code == 200, answered.text
    assert len(found) == 4
    # Of the four sentences found the two best are given, as the page's passages follow one another ("note 0" is its
    # first): the prompt holds them, and the record keeps their scores in the order of their numbers.
    first, second = sorted(best_first[:2])
    prompt, _ = client.providers.local.answering.received
    assert [(int(n), unmarked(text)) for n, text in SENTENCE_IN_THE_PROMPT.findall(prompt)] == [(1, first), (2, second)]
    [record] = await records(client)
    assert record.reranking_scores == ([1.0, 0.99] if first == best_first[0] else [0.99, 1.0])
    assert [(q["number"], q["text"]) for q in record.quotes] == [(1, first), (2, second)]


# ---------- the script that measures the relevance limit asks it ----------


def test_the_script_that_measures_the_relevance_limit_prints_each_questions_best_score_as_the_module_gives_it(
    monkeypatch, capsys
):
    """The script run as from the terminal. Its corpus, its questions and its embedding model stand in: the search
    index finds what the test says for each question in turn, and no model is called."""
    lunch = not_found.Question("answered", "en", "When is lunch?")
    moons = not_found.Question("unrelated", "en", "How many moons does Jupiter have?")
    vpn = not_found.Question("unanswered", "en", "Which VPN client do I install?")
    reranking = FakeRerankingModel(SCORES)
    indexes = [IndexFinding(LEAVE, LUNCH), IndexFinding(), IndexFinding(passage(2, "The office opens at nine."))]
    loaded = []

    @asynccontextmanager
    async def corpus(model, database):
        loaded.append((model, database))
        giver = SimpleNamespace(reranking_model=lambda: SimpleNamespace(model=reranking))
        yield _Searching(iter(indexes)), giver, None, SimpleNamespace(id=HUB), None

    monkeypatch.setattr(relevance_limit, "indexed_corpus", corpus)
    monkeypatch.setattr(relevance_limit, "embedding_model", lambda: "the embedding model")
    monkeypatch.setattr(relevance_limit, "load_questions", lambda: [lunch, moons, vpn])

    status = relevance_limit.main()

    # The best score as the relevance limit reads it, none where the passages found hold no sentence; then the limit.
    assert (status, capsys.readouterr().out.splitlines()) == (
        0,
        [
            "Reranking model: BAAI/bge-reranker-v2-m3 of reranking at http://127.0.0.1:8081",
            "kind        lang    best  question",
            "answered    en    0.9000  When is lunch?",
            "unrelated   en         -  How many moons does Jupiter have?",
            "unanswered  en    0.2000  Which VPN client do I install?",
            "",
            "Questions each candidate limit ends, rightly (no answer in the corpus) and wrongly (an answer in it):",
            " limit  en rightly    en wrongly    lt rightly    lt wrongly",
            # A limit of 0.2 or less ends only the question that found no sentence; none ends the one with an answer.
            *(f"  {limit}  1/2  50%      0/1   0%      -             -" for limit in ("0.01", "0.02", "0.05")),
            *(f"  {limit}  1/2  50%      0/1   0%      -             -" for limit in ("0.10", "0.20")),
            *(f"  {limit}  2/2 100%      0/1   0%      -             -" for limit in ("0.30", "0.40", "0.50", "0.60")),
            *(f"  {limit}  2/2 100%      0/1   0%      -             -" for limit in ("0.70", "0.80", "0.90")),
            "",
            "Highest limit that ends no question with an answer: limit = 0.9000, as the relevance limit on the "
            "providers page",
        ],
    )
    assert loaded == [("the embedding model", "relevance_limit_measurement")]
    # Each question as it was asked, of the corpus's hub, for nobody and in no chat session.
    assert [index.searched for index in indexes] == [
        [("When is lunch?", [HUB], None, None)],
        [("How many moons does Jupiter have?", [HUB], None, None)],
        [("Which VPN client do I install?", [HUB], None, None)],
    ]
    cut = ["Leave is 25 days a year.", "Ask your lead.", "Lunch is at noon.", "The office opens at nine."]
    assert reranking.asked == [("When is lunch?", cut), ("Which VPN client do I install?", cut[-1:])]


class _Searching:
    """A search index that answers each search by the next of `indexes`."""

    def __init__(self, indexes):
        self.indexes = indexes

    async def search(self, *args, **kwargs):
        return await next(self.indexes).search(*args, **kwargs)
