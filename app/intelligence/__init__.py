"""Rules that turn stored articles into company mentions and events.

text       sentences, and removal of instruction-like sentences
companies  which company a sentence is about
figures    numbers, units and tables
classify   event type, status and corrections
sentiment  the tone for one company, with the words that show it
extract    combines the above: one article -> one Mention per company
events     merges mentions into events
rebuild    runs everything over the database
"""
