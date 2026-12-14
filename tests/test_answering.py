"""Answering a question in a hub, asked of the module itself and not over HTTP: what the asker is shown, as typed events,
and the question record kept however the question ends. The module never raises; a caller that stops reading still
gets the record kept.

The answering model is fake: it writes the chunks each test gives it. The arrangement goes over HTTP; only the
answer is asked of the module (`tests/answers.answered`).
"""

from course_work.schemas import ModelLabel
from course_work.services.rag.answering import (
    INTERNAL_ERROR,
    PROVIDER_FAILED,
    RERANKING_MODEL_UNAVAILABLE,
    Done,
    Failed,
    Removed,
    Sentence,
)
from tests.answers import answered, handbook_with_page, ranked, stored_messages, writes
from tests.api import WikiClient, security_events
from tests.question_records import records

LOCAL = ModelLabel(provider="local", name="local-answering", location="on_premises")


async def test_an_answer_is_its_sentences_with_their_quotes_then_done_and_its_record_ends_answered(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client)
    ranked(client, "The office opens at nine.", "Parking is free for staff.")
    writes(client, "It opens at nine [1]. ", "Staff park ", "free [2].")

    events = await answered(client, session_id, "When and where?")

    [first, second, done] = events
    assert (first.content, first.quote_numbers, [q.content for q in first.quotes]) == (
        "It opens at nine.",
        [1],
        ["The office opens at nine."],
    )
    assert (second.content, second.quote_numbers) == ("Staff park free.", [2])
    assert isinstance(done, Done) and (done.grounded, done.label) == (True, LOCAL)
    [record] = await records(client)
    assert (record.end, record.model, record.reason) == ("answered", "local-answering", None)
    assert (await stored_messages(client, token, session_id))[1][0:2] == ("assistant", "It opens at nine. Staff park free.")


async def test_a_sentence_with_a_number_its_quote_lacks_is_removed_and_shows_none_of_its_text(client: WikiClient):
    _, _, _, session_id = await handbook_with_page(client)
    ranked(client, "The office opens at nine.", "Lunch is at noon.")
    writes(client, "It opens at nine [1]. ", "Lunch is at 3 [3].")

    events = await answered(client, session_id, "When?")

    assert [type(e) for e in events] == [Sentence, Removed, Done]
    assert [q.content for q in events[1].quotes] == ["Lunch is at noon."]


async def test_a_failing_answering_model_ends_failed_with_one_provider_error_event(client: WikiClient):
    _, _, _, session_id = await handbook_with_page(client)
    client.providers.local.answering.fail = True

    events = await answered(client, session_id, "When?")

    assert events == [Failed(PROVIDER_FAILED, LOCAL)]
    [record] = await records(client)
    assert (record.end, record.model) == ("failed", "local-answering")
    [event] = await security_events(client, type="provider_error")
    assert event["details"] == {"model": "local-answering"}


async def test_an_unreachable_reranking_model_ends_failed_before_any_answering_model(client: WikiClient):
    _, _, _, session_id = await handbook_with_page(client)
    client.providers.reranking.unreachable = True
    given = writes(client, "It opens at nine [1].")

    events = await answered(client, session_id, "When?")

    assert [(type(e), e.note) for e in events] == [(Failed, RERANKING_MODEL_UNAVAILABLE)]
    assert given == []
    [record] = await records(client)
    assert (record.end, record.model) == ("failed", None)


async def test_a_failure_of_its_own_is_an_event_never_raised_and_the_record_ends_failed(client: WikiClient):
    _, _, _, session_id = await handbook_with_page(client)

    class BrokenIndex:
        async def search(self, *args, **kwargs):
            raise RuntimeError("the index is broken")

    events = await answered(client, session_id, "When?", search_index=BrokenIndex())

    assert events == [Failed(INTERNAL_ERROR, None)]
    [record] = await records(client)
    assert record.end == "failed"


async def test_an_asker_who_stops_reading_after_the_first_sentence_still_gets_the_record_kept_stopped(
    client: WikiClient,
):
    _, _, _, session_id = await handbook_with_page(client)
    ranked(client, "The office opens at nine.", "Parking is free for staff.")
    writes(client, "It opens at nine [1]. ", "Staff park free [2].")

    events = await answered(client, session_id, "When?", until=Sentence)

    assert [type(e) for e in events] == [Sentence]
    [record] = await records(client)
    assert record.end == "stopped"
    assert record.quotes  # what was built as far as it arrived
