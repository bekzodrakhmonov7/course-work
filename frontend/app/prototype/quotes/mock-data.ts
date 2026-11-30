// PROTOTYPE, throwaway. Mock answers for the Quote presentation prototype (/prototype/quotes). No backend.
// Questions and passage texts are taken from the evaluation set (evaluation/questions/questions.toml, Q05, Q24, Q32,
// U04) and its fixture pages, word for word. The summaries are made up to show the cases the prototype must cover.

/** One sentence of a passage, as the server would number it. A table row is one sentence, its cells with headers. */
export interface Sentence {
  id: string;
  text: string;
  /** For a table row: header/value pairs, verbatim. `text` is then the row written out on one line. */
  row?: [string, string][];
}

export interface Passage {
  /** Passage number, as in today's answers ([1], [2]). */
  number: number;
  pageTitle: string;
  hubName: string;
  version: number;
  /** All sentences of the passage, in order; the Quotes are some of them. */
  sentences: Sentence[];
}

/** A sentence of a passage shown word for word as evidence (GLOSSARY "Quote", proposed). Numbered from 1. */
export interface Quote {
  number: number;
  passage: Passage;
  sentence: Sentence;
}

export interface SummarySentence {
  text: string;
  /** Quote numbers the sentence leans on. */
  quotes: number[];
  /** The verdict of the small NLI model: does any of its Quotes entail the sentence? */
  supported: boolean;
  /** Why it failed, for the prototype's own display. */
  failure?: string;
}

export interface Exchange {
  key: string;
  label: string;
  hubName: string;
  question: string;
  modelLabel: string;
  end: "answered" | "not_found";
  passages: Passage[];
  /** Selected sentence ids, in the order the model picked them. */
  quoteIds: string[];
  /** The generated summary; null when it is unavailable (the fallback: Quotes only). */
  summary: SummarySentence[] | null;
  /** Today's answer text, with [n] passage numbers (V0). */
  baseline: string;
}

const MODEL = "qwen3:8b · Ollama · stayed in the organisation";

const sev2Table: Passage = {
  number: 1,
  pageTitle: "Incident severity levels",
  hubName: "Platform Engineering",
  version: 1,
  sentences: [
    { id: "1.1", text: "The severity of an incident decides how fast we react and who is told." },
    { id: "1.2", text: "When you are unsure between two levels, choose the higher one; it can be lowered later." },
    {
      id: "1.3",
      text: "Sev1 | Readings from more than one utility stop arriving; a billing export holds wrong amounts | 15 minutes | 30 minutes | the platform lead and the head of Customer Support",
      row: [
        ["Severity", "Sev1"],
        ["Acknowledge within", "15 minutes"],
        ["Status update every", "30 minutes"],
        ["Who is told", "the platform lead and the head of Customer Support"],
      ],
    },
    {
      id: "1.4",
      text: "Sev2 | One utility receives no readings; the portal is down | 30 minutes | 1 hour | the platform lead",
      row: [
        ["Severity", "Sev2"],
        ["Acknowledge within", "30 minutes"],
        ["Status update every", "1 hour"],
        ["Who is told", "the platform lead"],
      ],
    },
    {
      id: "1.5",
      text: "Sev3 | A feature is slow or broken, but a workaround exists | next working day | daily | the squad lead",
      row: [
        ["Severity", "Sev3"],
        ["Acknowledge within", "next working day"],
        ["Status update every", "daily"],
        ["Who is told", "the squad lead"],
      ],
    },
  ],
};

const sev2Review: Passage = {
  number: 2,
  pageTitle: "Incident severity levels",
  hubName: "Platform Engineering",
  version: 1,
  sentences: [
    {
      id: "2.1",
      text: "Every Sev1 and Sev2 incident gets a written post-incident review within 3 working days.",
    },
    {
      id: "2.2",
      text: "The review describes what happened, gives the timeline and lists what we change.",
    },
    { id: "2.3", text: "It never names a person as the cause." },
  ],
};

const creditAmount: Passage = {
  number: 1,
  pageTitle: "Credits and goodwill payments",
  hubName: "Customer Support",
  version: 3,
  sentences: [
    { id: "1.1", text: "An agent may give a credit of up to EUR 120 per case without asking anyone." },
    {
      id: "1.2",
      text: "A larger credit needs the approval of the shift lead, given in the ticket's internal note.",
    },
    {
      id: "1.3",
      text: "A customer receives at most one credit in twelve months without the team lead's approval, whatever the amount.",
    },
  ],
};

const creditWhen: Passage = {
  number: 2,
  pageTitle: "Credits and goodwill payments",
  hubName: "Customer Support",
  version: 3,
  sentences: [
    {
      id: "2.1",
      text: "A credit is an amount we add to a household customer's account at their utility, to make up for a problem caused by us.",
    },
    { id: "2.2", text: "We give credits in two cases:" },
  ],
};

const budgetWhat: Passage = {
  number: 1,
  pageTitle: "Learning budget",
  hubName: "People & Workplace",
  version: 2,
  sentences: [
    { id: "1.1", text: "Every employee has a personal learning budget of EUR 650 per calendar year." },
    {
      id: "1.2",
      text: "It pays for courses, books, online subscriptions for learning and conference tickets.",
    },
  ],
};

const budgetUnused: Passage = {
  number: 2,
  pageTitle: "Learning budget",
  hubName: "People & Workplace",
  version: 2,
  sentences: [
    { id: "2.1", text: "The budget is not carried over: what is not used by 31 December is gone." },
    {
      id: "2.2",
      text: "The courses of the internal learning portal are free and do not use the budget.",
    },
  ],
};

// Q21 (P2-03 v2): the answer is 15 working days; the local model's kind of error is another value, here 14 days.
const goalsProbation: Passage = {
  number: 1,
  pageTitle: "Probation and first goals",
  hubName: "People & Workplace",
  version: 2,
  sentences: [
    { id: "1.1", text: "Every new employment contract at Kestrava starts with a probation period of three months." },
    { id: "1.2", text: "It gives you and the company time to see whether the work and the team suit you." },
  ],
};

const goalsFirst: Passage = {
  number: 2,
  pageTitle: "Probation and first goals",
  hubName: "People & Workplace",
  version: 2,
  sentences: [
    {
      id: "2.1",
      text: "You agree your first goals with your manager within 15 working days of your first working day.",
    },
    {
      id: "2.2",
      text: "Use the template attached to this page and save the filled-in copy in your folder in the Laikas portal.",
    },
    { id: "2.3", text: "Good first goals describe something you will finish, not only something you will learn." },
  ],
};

const goalsHalfway: Passage = {
  number: 3,
  pageTitle: "Probation and first goals",
  hubName: "People & Workplace",
  version: 2,
  sentences: [
    { id: "3.1", text: "Halfway through probation, in your seventh week, you and your manager meet for an hour." },
    {
      id: "3.2",
      text: "You look at the goals together, say what helps and what is in the way, and change the goals if the work has changed.",
    },
  ],
};

/** The exchange the arrival variants (V5–V7) animate. */
export const GOALS: Exchange = {
  key: "goals",
  label: "Goals (14 days)",
  hubName: "People & Workplace",
  question: "How soon after I start do I have to agree my first goals with my manager?",
  modelLabel: MODEL,
  end: "answered",
  passages: [goalsProbation, goalsFirst, goalsHalfway],
  // In the reranker's order; the last one is found but referenced by no sentence.
  quoteIds: ["2.1", "2.2", "2.3", "3.1", "3.2", "1.1"],
  summary: [
    {
      text: "You agree your first goals with your manager within 14 days of starting.",
      quotes: [1],
      supported: false,
      failure: "14 is not in Quote 1, which says 15 working days.",
    },
    {
      text: "Use the template attached to the page and keep the filled-in copy in your folder in the Laikas portal.",
      quotes: [2],
      supported: true,
    },
    {
      text: "The goals should name something you will finish, not just something you will learn.",
      quotes: [3],
      supported: true,
    },
    {
      text: "Halfway through probation, in your seventh week, you go through the goals with your manager and change them if the work has changed.",
      quotes: [4, 5],
      supported: true,
    },
  ],
  baseline:
    "You agree your first goals with your manager within **14 days** of starting [2]. Use the template attached to " +
    "the page and keep the filled-in copy in your folder in the Laikas portal [2]. The goals should name something " +
    "you will finish, not just something you will learn [2]. Halfway through probation, in your seventh week, you go " +
    "through the goals with your manager and change them if the work has changed [3].",
};

export const EXCHANGES: Exchange[] = [
  {
    key: "sev2",
    label: "Sev2 (all verified)",
    hubName: "Platform Engineering",
    question: "For a Sev2 incident, how quickly must it be acknowledged and how often do we post status updates?",
    modelLabel: MODEL,
    end: "answered",
    passages: [sev2Table, sev2Review],
    quoteIds: ["1.4", "2.1"],
    summary: [
      { text: "A Sev2 incident must be acknowledged within 30 minutes.", quotes: [1], supported: true },
      { text: "Status updates are posted every hour.", quotes: [1], supported: true },
      {
        text: "A written post-incident review follows within 3 working days.",
        quotes: [2],
        supported: true,
      },
    ],
    baseline:
      "A Sev2 incident must be acknowledged within **30 minutes**, and status updates are posted **every hour** [1]. " +
      "Afterwards, a written post-incident review is due within 3 working days [2].",
  },
  {
    key: "credit",
    label: "Credit (wrong value)",
    hubName: "Customer Support",
    question: "Up to what amount can I give a customer a credit without asking anyone?",
    modelLabel: MODEL,
    end: "answered",
    passages: [creditAmount, creditWhen],
    quoteIds: ["1.1", "1.2", "1.3"],
    summary: [
      {
        text: "You can give a credit of up to EUR 100 per case without asking anyone.",
        quotes: [1],
        supported: false,
        failure: "Quote 1 says EUR 120, not EUR 100.",
      },
      {
        text: "A larger credit needs the shift lead's approval in the ticket's internal note.",
        quotes: [2],
        supported: true,
      },
      {
        text: "A customer can get at most one credit in twelve months without the team lead's approval.",
        quotes: [3],
        supported: true,
      },
    ],
    baseline:
      "You can give a customer a credit of up to **EUR 100** per case without asking anyone [1]. " +
      "A larger credit needs the approval of the shift lead, given in the ticket's internal note [1]. " +
      "Note that a customer receives at most one credit in twelve months without the team lead's approval [1].",
  },
  {
    key: "budget",
    label: "Budget (summary unavailable)",
    hubName: "People & Workplace",
    question: "How much is my learning budget per year?",
    modelLabel: MODEL,
    end: "answered",
    passages: [budgetWhat, budgetUnused],
    quoteIds: ["1.1", "2.1"],
    summary: null,
    baseline:
      "Your personal learning budget is **EUR 650** per calendar year [1]. It is not carried over: what is not used " +
      "by 31 December is gone [2].",
  },
  {
    key: "leave",
    label: "Leave (not found)",
    hubName: "People & Workplace",
    question: "How many days of annual leave do I get?",
    modelLabel: "Not asked of a model · stayed in the organisation",
    end: "not_found",
    passages: [],
    quoteIds: [],
    summary: null,
    baseline: 'I couldn\'t find an answer to this in the "People & Workplace" hub.',
  },
  GOALS,
];

/** The Quotes of an exchange, numbered in the order the model picked them. */
export function quotesOf(exchange: Exchange): Quote[] {
  return exchange.quoteIds.map((id, i) => {
    const passage = exchange.passages.find((p) => p.number === Number(id.split(".")[0]))!;
    const sentence = passage.sentences.find((s) => s.id === id)!;
    return { number: i + 1, passage, sentence };
  });
}

/** The fake wiki link of a page; the prototype has no real pages. */
export function pageHref(pageTitle: string): string {
  return `#page-${pageTitle.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
}
