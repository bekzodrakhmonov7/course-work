"""The acts of the hub-access module (ADR 0015), each named as its method of `HubAccess` is: what a refusal names."""

import enum


class HubAct(str, enum.Enum):
    read = "read"
    change = "change"
    dispose_of = "dispose_of"
    list_deleted = "list_deleted"
    read_deleted = "read_deleted"
    restore_deleted = "restore_deleted"
    ask = "ask"
    administer = "administer"
    read_gap_report = "read_gap_report"
    read_question_records = "read_question_records"
    attend_to = "attend_to"
