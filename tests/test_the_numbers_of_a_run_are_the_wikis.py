"""The evaluation's rebuild of the sentences given asks the assistant's one module with the numbers of a run (spec:
complex questions, "One place that knows what the answering model is given"): what it reads from a run's folder is
named as the wiki names its wiki-wide settings, and what its script reads of the module's answer is what the module
gives. The harness's own tests stand in for the wiki with invented modules; here the two are held together. No
database and no model."""

from dataclasses import fields

from course_work.services.assistant_settings import ASSISTANT
from course_work.services.indexing_settings import INDEXING_SETTINGS
from course_work.services.rag.given import Numbers, Sentence
from evaluation.harness.sentences_given import numbers_of, script


def test_the_module_makes_its_numbers_of_what_a_runs_folder_says_was_in_force():
    # A run's folder keeps each group of wiki-wide settings whole, as the wiki lists it.
    assistant = {**ASSISTANT.defaults, "sentences_given": 12, "neighbours_each_side": 2}
    indexing = {**INDEXING_SETTINGS.defaults, "passage_overlap_tokens": 0}

    of_the_run = numbers_of({"wiki_wide_settings": {"assistant": assistant, "indexing": indexing}})

    assert Numbers.of(of_the_run["assistant"], of_the_run["indexing"]) == Numbers(
        sentences_given=12, neighbours_each_side=2, passage_overlap=0
    )


def test_a_runs_folder_of_before_the_neighbours_were_a_setting_is_asked_with_none_whatever_the_default_is_now():
    assistant = {name: value for name, value in ASSISTANT.defaults.items() if name != "neighbours_each_side"}

    of_the_run = numbers_of({"wiki_wide_settings": {"assistant": assistant, "indexing": INDEXING_SETTINGS.defaults}})

    assert Numbers.of(of_the_run["assistant"], of_the_run["indexing"]).neighbours_each_side == 0


def test_the_script_reads_of_a_sentence_given_and_of_the_numbers_what_the_module_gives_them():
    given = script([])

    of_a_sentence = {"number", "text", "passage", "score", "given_as"}
    assert of_a_sentence <= {field.name for field in fields(Sentence)}
    assert all(f"s.{name}" in given for name in of_a_sentence)
    # Every number of the module is one the rebuild asks with and writes: a number a later candidate adds is taken
    # from the run's folder too, or this fails.
    of_the_numbers = {field.name for field in fields(Numbers)}
    assert of_the_numbers == {"sentences_given", "neighbours_each_side", "passage_overlap"}
    assert all(f"numbers.{name}" in given for name in of_the_numbers)
