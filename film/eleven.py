"""Eleven Minutes Early — the postmaster's account. Times include room for silence."""
from voices import HERE, OUT, P, record
from stage import BUILD

MOVIE = OUT/'Eleven-Minutes-Early.mp4'
DRY = HERE/'art/eleven.flac'
SECONDS = 55
KNOCKS = (43.48, 44.05, 45.29)
LINES = [
    (.32, 4.85, P, "In this town, the postman's been dead for thirty-seven years."),
    (5.30, 8.70, P, "This morning, he was eleven minutes early."),
    (9.50, 12.25, P, "We buried Arthur with his satchel."),
    (12.92, 14.63, P, "We kept his map."),
    (15.30, 17.95, P, "Every night, the ink moves."),
    (18.68, 21.20, P, "It tries a different route."),
    (21.82, 23.66, P, "Keeps the shorter one."),
    (24.16, 25.68, P, "When it gets stuck…"),
    (26.14, 29.76, P, "it goes back to an old one and starts again."),
    (30.18, 31.79, P, "A hundred houses."),
    (31.94, 33.29, P, "One letter each."),
    (33.58, 34.98, P, "That was the rule."),
    (35.61, 39.29, P, "This morning, mine came in my own handwriting."),
    (40.17, 42.58, P, "I haven't written it yet."),
]

if __name__ == '__main__':
    record(BUILD, LINES, SECONDS, DRY, MOVIE.with_suffix('.srt'), speed=.88)
