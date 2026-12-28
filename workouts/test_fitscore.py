"""Tests for the FitScore formula (workouts/fitscore.py). No database needed."""

import datetime
import math
from dataclasses import replace

from django.test import SimpleTestCase

from . import fitscore as fs

TODAY = datetime.date(2026, 12, 20)
MAN = fs.Body(age=28, bodyweight=80, sex="male")
WOMAN = fs.Body(age=28, bodyweight=63, sex="female")


def history(body, level=1.0, weeks=12, per_week=3, growth=0.0, lifts=("Back squat", "Barbell bench press", "Barbell row"), sets=3, mark=fs.benchmark):
    """Workouts at `level` times this body's benchmark (or another `mark`), `growth` stronger each week up to today."""
    out = []
    for ago in range(weeks * 7):
        if ago % 7 not in range(0, per_week * 2, 2):
            continue
        entries = []
        for name in lifts:
            _, lift, share = fs.LIFTS[name]
            one_max = mark(lift, body) * share * level * (1 - growth) ** (ago // 7)
            entries.append(fs.Entry(name, ((10, one_max / (1 + 10 / 30)),) * sets))
        out.append(fs.Workout(TODAY - datetime.timedelta(days=ago), tuple(entries)))
    return out


def score(workouts, body=MAN, planned=3, **kw):
    return fs.fitscore(workouts, body, planned, TODAY, **kw)


class StrengthTests(SimpleTestCase):
    def test_half_the_indian_benchmark_is_0_the_benchmark_50_the_world_mark_100(self):
        for level, points in ((0.5, 0), (1, 50), (4, 100), (0.1, 0)):
            self.assertAlmostEqual(score(history(MAN, level)).strength, points, places=6)
        self.assertAlmostEqual(score(history(MAN, mark=fs.world_mark)).strength, 100, places=6)

    def test_same_standing_scores_the_same_for_every_body(self):
        bodies = [MAN, WOMAN, fs.Body(65, 58, "female"), fs.Body(45, 120, "male"), fs.Body(30, 70, "")]
        for mark, level in ((fs.benchmark, 0.8), (fs.benchmark, 1), (fs.world_mark, 1)):
            totals = {score(history(b, level, mark=mark), b).total for b in bodies}
            self.assertEqual(len(totals), 1)

    def test_the_scale_is_indian_at_the_start_and_global_at_the_top(self):
        """The same person gains a lot over a world-only scale at 50, and nothing at 100."""
        for body in (MAN, WOMAN):
            for lift in fs.BODY_EXPONENT:
                world = fs.world_mark(lift, body)
                extra = [fs.lift_points(world * part, lift, body) - (100 + 50 * math.log2(part)) for part in (0.5, 0.7, 0.9, 1)]
                self.assertEqual(extra, sorted(extra, reverse=True))
                self.assertGreater(extra[0], 5)
                self.assertAlmostEqual(extra[-1], 0)

    def test_more_kg_never_scores_less(self):
        points = [fs.lift_points(kg, "bench", WOMAN) for kg in range(5, 120)]
        self.assertEqual(points, sorted(points))

    def test_unspecified_sex_sits_between_the_two(self):
        low, mid, high = (fs.benchmark("bench", replace(MAN, sex=s)) for s in ("female", "", "male"))
        self.assertTrue(low < mid < high)

    def test_losing_weight_with_the_same_lifts_raises_the_score(self):
        log = history(MAN)
        lighter = replace(MAN, bodyweight=72)
        after = score(log, lighter, bodyweight_before=80)
        self.assertGreater(after.strength, score(log).strength)
        self.assertGreater(after.climb, score(log).climb)

    def test_skipping_legs_shows(self):
        upper = score(history(MAN, lifts=("Barbell bench press", "Barbell row")))
        self.assertIsNone(upper.areas["legs"])
        self.assertAlmostEqual(upper.strength, 100 / 3)

    def test_an_area_the_trainer_skips_is_left_out(self):
        injured = score(history(MAN, lifts=("Barbell bench press", "Barbell row")), skip=("legs",))
        self.assertAlmostEqual(injured.strength, 50)

    def test_a_repeated_typo_changes_nothing(self):
        log = history(MAN)
        typo = [fs.Workout(w.day, tuple(replace(e, sets=tuple((r, kg * 10) for r, kg in e.sets)) for e in w.entries)) for w in log[:2]]
        self.assertEqual(score(typo + log[2:]).total, score(log).total)

    def test_assisted_pull_ups_never_count_because_more_kg_is_easier(self):
        extra = [replace(w, entries=(*w.entries, fs.Entry("Assisted pull-up", ((8, 60),) * 3))) for w in history(MAN)]
        self.assertEqual(score(extra).total, score(history(MAN)).total)

    def test_every_lift_in_the_table_is_a_seeded_exercise(self):
        from importlib import import_module

        seeded = {name for name, _, _ in import_module("training.migrations.0002_seed_exercises").EXERCISES}
        self.assertEqual((set(fs.LIFTS) | set(fs.BODYWEIGHT_SHARE) | fs.NOT_COMPARABLE) - seeded, set())


class RhythmTests(SimpleTestCase):
    def test_doing_the_plan_is_full_marks_and_more_is_not_extra(self):
        self.assertEqual(score(history(MAN, per_week=3)).rhythm, 100)
        self.assertEqual(score(history(MAN, per_week=4)).rhythm, 100)

    def test_a_two_day_plan_can_score_as_high_as_a_four_day_plan(self):
        two, four = score(history(MAN, per_week=2), planned=2), score(history(MAN, per_week=4), planned=4)
        self.assertEqual(two.total, four.total)

    def test_two_weeks_away_are_forgiven(self):
        log = [w for w in history(MAN) if (TODAY - w.day).days >= 14]
        self.assertEqual(score(log).rhythm, 100)

    def test_one_set_visits_do_not_count(self):
        visits = [fs.Workout(TODAY - datetime.timedelta(days=d), (fs.Entry("Barbell curl", ((10, 10),)),)) for d in range(42)]
        self.assertEqual(score(visits).rhythm, 0)

    def test_cardio_counts_by_time(self):
        run = lambda minutes: [  # noqa: E731
            fs.Workout(TODAY - datetime.timedelta(days=2 * d), (fs.Entry("Treadmill", ((1, None),), cardio=True),), minutes)
            for d in range(21)
        ]
        self.assertEqual(score(run(30)).rhythm, 100)
        self.assertEqual(score(run(5)).rhythm, 0)


class ClimbTests(SimpleTestCase):
    def test_holding_steady_is_60(self):
        self.assertAlmostEqual(score(history(MAN)).climb, 60)

    def test_the_same_gain_is_worth_more_near_the_top(self):
        small = dict(growth=0.002)
        self.assertGreater(score(history(MAN, 1.7, **small)).climb, score(history(MAN, 0.7, **small)).climb)

    def test_starting_light_on_purpose_earns_nothing_later(self):
        honest = history(MAN, weeks=8)
        for held_back in (1, 3, 6):  # first workouts at 60%, then normal
            first = sorted(honest, key=lambda w: w.day)[:held_back]
            light = [
                replace(w, entries=tuple(replace(e, sets=tuple((r, kg * 0.6) for r, kg in e.sets)) for e in w.entries))
                if w in first else w for w in honest
            ]
            for ago in range(0, 28):  # every day of the second month
                day = TODAY - datetime.timedelta(days=ago)
                self.assertLessEqual(
                    fs.fitscore(light, MAN, 3, day).total, fs.fitscore(honest, MAN, 3, day).total, (held_back, ago)
                )

    def test_a_typo_in_the_first_days_costs_nothing(self):
        honest = history(MAN, weeks=8)
        first = min(honest, key=lambda w: w.day)
        typo = replace(first, entries=tuple(replace(e, sets=tuple((r, kg * 10) for r, kg in e.sets)) for e in first.entries))
        self.assertGreaterEqual(score([typo if w is first else w for w in honest]).climb, 60)

    def test_getting_weaker_lowers_it(self):
        self.assertLess(score(history(MAN, growth=-0.01)).climb, 60)


class TotalAndRankTests(SimpleTestCase):
    def first_workouts(self, *days_in, today):
        """Full-body workouts on these days of someone's first weeks, scored `today` days in."""
        start = TODAY - datetime.timedelta(days=today)
        sets = tuple(fs.Entry(n, ((8, 40.0),) * 3) for n in ("Back squat", "Barbell bench press", "Barbell row"))
        return score([fs.Workout(start + datetime.timedelta(days=d), sets) for d in days_in if d <= today])

    def test_each_placement_workout_raises_the_score(self):
        one, two, three = (self.first_workouts(0, 2, 4, today=d).total for d in (0, 2, 4))
        self.assertTrue(one < two < three)

    def test_someone_on_plan_never_drops_in_their_first_five_weeks(self):
        days = [week * 7 + d for week in range(5) for d in (0, 2, 4)]
        totals = [self.first_workouts(*days, today=d).total for d in range(35)]
        self.assertEqual(totals, sorted(totals))

    def test_stopping_after_the_reveal_still_costs_points(self):
        self.assertLess(self.first_workouts(0, 2, 4, today=13).total, self.first_workouts(0, 2, 4, today=4).total)

    def test_placement_counts_real_workouts_and_stops_at_three(self):
        tiny = fs.Workout(TODAY, (fs.Entry("Back squat", ((8, 40.0),)),))
        self.assertEqual(fs.placement([tiny], TODAY), 0)
        self.assertEqual(fs.placement(history(MAN), TODAY), fs.PLACEMENT)

    def test_no_number_without_a_workout_but_one_area_is_enough(self):
        self.assertIsNone(score([]).total)
        only_push = score(history(MAN, lifts=("Barbell bench press",), sets=6))
        self.assertLess(only_push.total, score(history(MAN)).total)  # a score, with room to add legs and pull

    def test_total_is_the_weighted_parts_and_stays_in_range(self):
        s = score(history(MAN, 1.3, growth=0.004))
        self.assertEqual(s.total, round(4 * s.strength + 4 * s.rhythm + 2 * s.climb))
        self.assertEqual(sum(fs.WEIGHTS.values()) * 100, 1000)
        self.assertEqual(score(history(MAN, 9, growth=0.05)).total, 1000)

    def test_stopping_fades_the_score(self):
        gone = [w for w in history(MAN, weeks=30) if (TODAY - w.day).days >= 60]
        self.assertLess(score(gone).total, 300)

    def test_ranks_go_up_at_once_and_one_bad_week_takes_nothing(self):
        start = dict((name, at) for at, name in fs.RANKS)
        gold = start["Gold 3"]
        self.assertEqual(fs.held_rank([None, 100, gold]), "Gold 3")
        self.assertEqual(fs.held_rank([gold, 100, 100, 100]), "Gold 3")
        self.assertEqual(fs.held_rank([gold, 100, 100, 100, 100]), "Bronze 3")
        self.assertIsNone(fs.held_rank([None]))
        self.assertEqual(fs.rank_for(1000), "Unreal")
