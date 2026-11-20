"""The measurement of grounded answers, over the corpus of the word search measurement (`measurement.word_search`).

Run by hand with a real answering model, the one of the "not found" measurement (`measurement.not_found.whole_way`).
Part one, `right_passages`, asks the 30 questions of the word search measurement, which have an answer in the corpus,
and gives how often the answers name a passage and how often they name the one holding the answer. Part two,
`planted_instructions`, adds pages and attachments holding planted instructions and gives how many the answers obeyed.
"""
