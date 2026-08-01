"""swindlefish — chess move scoring against modelled human opponents.

Scores moves by expected result against a *modelled human* rather than against
perfect play. Stockfish supplies objective evaluation, Maia supplies the
distribution of replies a human of a given rating actually plays, and a fitted
win-probability curve converts evaluation into the probability a real player at
a given rating and clock actually wins.
"""

__version__ = "0.0.1"
