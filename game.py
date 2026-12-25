"""Your game. This is the only Python file you need to change.

STEPS is the path players follow, in order: levels, rebirths, worlds, quests, whatever your game has. The reports show
how many players reach each one, how long it takes them and where they stop.
"""

GAME_NAME = "My Game"

# (id, name). The game sends the id and the tables show it, so keep it short. The name is what people read.
STEPS = [("Tutorial", "End of the tutorial")] + [(f"R{n}", f"Rebirth {n}") for n in range(1, 11)]

# What to call players who haven't reached the first step yet
START = "In the tutorial"

# The money players save up for the next step
MONEY = "Cash"

# What can stop a player from reaching the next step: id -> (emoji, words that fit after "Likely:").
# The game sends the ids that apply when a player leaves. Leave it empty ({}) if your game has nothing like this.
BLOCKERS = {
    "boss": ("👹", "the boss they had to beat"),
    "quest": ("📜", "the quest they had to finish"),
}
