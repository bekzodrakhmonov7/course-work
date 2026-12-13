"""What the assistant is given and waits for, for the whole wiki (GLOSSARY "Wiki-wide setting"): the exchanges sent
with a question, the sentences given and the neighbours to each side of them, the prompt's token budget (SR-12), the
longest question (SR-12), and the waits for the answering model's first token and between tokens.

Read at each question, so a change holds from the next one.
"""

from course_work.models import AssistantSettings
from course_work.security_events import EventType
from course_work.services.wiki_wide_settings import WikiWideSetting

# The values in force until a system administrator sets others, and the bounds of what one sets.
CHAT_EXCHANGES_SENT = 3
CHAT_EXCHANGES_SENT_AT_LEAST, CHAT_EXCHANGES_SENT_AT_MOST = 0, 20
# The chosen sentences, the best by the reranking model's score (docs/adr/0023).
SENTENCES_GIVEN = 10
SENTENCES_GIVEN_AT_LEAST, SENTENCES_GIVEN_AT_MOST = 1, 50
# How many sentences next to each chosen one, to each side in its passage, are given with it; none until the
# candidate is decided (spec "complex questions", candidate 4).
NEIGHBOURS_EACH_SIDE = 0
NEIGHBOURS_EACH_SIDE_AT_LEAST, NEIGHBOURS_EACH_SIDE_AT_MOST = 0, 3
# Estimated: the oldest earlier exchanges, then the worst sentences, are left out until the prompt fits; nothing is
# refused. An Ollama model is given room for this and its answer. The default holds the system prompt and eight
# passages of the largest size indexing makes (500 tokens of its tokenizer and the overlap, about 2,900 characters
# of English, some 1,700 tokens by the estimate each, 15,400 in all) with about 1,000 to spare, room for the question.
PROMPT_MAX_TOKENS = 16_500
PROMPT_MAX_TOKENS_AT_LEAST, PROMPT_MAX_TOKENS_AT_MOST = 1_000, 200_000
# In characters; a longer question is refused before anything is searched.
QUESTION_MAX_CHARS = 2000
QUESTION_MAX_CHARS_AT_LEAST, QUESTION_MAX_CHARS_AT_MOST = 100, 20_000
# In seconds. Past either wait the question ends failed; the whole answer has no cap.
ANSWER_FIRST_TOKEN_WAIT_SECONDS = 120
ANSWER_FIRST_TOKEN_WAIT_SECONDS_AT_LEAST, ANSWER_FIRST_TOKEN_WAIT_SECONDS_AT_MOST = 5, 600
ANSWER_BETWEEN_TOKENS_WAIT_SECONDS = 60
ANSWER_BETWEEN_TOKENS_WAIT_SECONDS_AT_LEAST, ANSWER_BETWEEN_TOKENS_WAIT_SECONDS_AT_MOST = 5, 300

ASSISTANT = WikiWideSetting(
    AssistantSettings,
    {
        "chat_exchanges_sent": CHAT_EXCHANGES_SENT,
        "sentences_given": SENTENCES_GIVEN,
        "neighbours_each_side": NEIGHBOURS_EACH_SIDE,
        "prompt_max_tokens": PROMPT_MAX_TOKENS,
        "question_max_chars": QUESTION_MAX_CHARS,
        "answer_first_token_wait_seconds": ANSWER_FIRST_TOKEN_WAIT_SECONDS,
        "answer_between_tokens_wait_seconds": ANSWER_BETWEEN_TOKENS_WAIT_SECONDS,
    },
    EventType.assistant_set,
)
