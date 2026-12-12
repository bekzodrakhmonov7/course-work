"""How much the assistant may be used, for the whole wiki (SR-12, GLOSSARY "Wiki-wide setting"): the questions one
person may post in 60 seconds, across hubs, and the tokens, in and out, one person and one hub may use a UTC day,
summed from the question records. Questions already running may pass the daily token quota and budget.

Read at each question, so a change holds from the next one.
"""

from course_work.models import UsageLimits
from course_work.security_events import EventType
from course_work.services.wiki_wide_settings import WikiWideSetting

# The values in force until a system administrator sets others, and the bounds of what one sets.
QUESTIONS_PER_MINUTE = 20
QUESTIONS_PER_MINUTE_AT_LEAST, QUESTIONS_PER_MINUTE_AT_MOST = 1, 600
USER_DAILY_TOKENS = 200_000
USER_DAILY_TOKENS_AT_LEAST, USER_DAILY_TOKENS_AT_MOST = 1_000, 100_000_000
HUB_DAILY_TOKENS = 2_000_000
HUB_DAILY_TOKENS_AT_LEAST, HUB_DAILY_TOKENS_AT_MOST = 1_000, 1_000_000_000

USAGE_LIMITS = WikiWideSetting(
    UsageLimits,
    {
        "questions_per_minute": QUESTIONS_PER_MINUTE,
        "user_daily_tokens": USER_DAILY_TOKENS,
        "hub_daily_tokens": HUB_DAILY_TOKENS,
    },
    EventType.usage_limits_set,
)
