# FitScore: how should it be calculated?

**Status: an experiment, not a feature.** FitScore is still deferred (PRD section 11, AGENTS.md rule 5). Nothing in the app calculates or shows it. This page compares eight ways of doing it, so you can decide later with numbers in front of you.

Run it yourself: `.venv/bin/python docs/fitscore/simulate.py` (about 10 seconds, standard library only).

## The short answer

Score **showing up**, not strength. The best of the eight formulas is **H, the "forgiving habit" score**, out of 100:

| Part | Points | Calculated from |
| --- | --- | --- |
| Habit | 60 | The best 4 of the last 6 weeks: sessions done ÷ sessions planned, never more than the plan. A session counts only if it has 6 or more sets. |
| Progress | 25 | Each exercise against the member's *own* previous 4–12 weeks, using their second-best session on both sides. Holding steady earns 70% of the points, 2.5% better earns all of them, 10% worse earns none. With nothing to compare yet: 70%. |
| Balance | 15 | How many of six muscle groups were trained at least 4 times in those 6 weeks. |

**My recommendation: don't put it in the pilot.** Use the pilot's real logs to test the formula first (see "Before this could ship").

## What I simulated

500 invented members (men and women with different bodyweights, strength, attendance and plans of 2 to 4 days) each "trained" for 26 weeks, plus some awkward ones on purpose: a plateaued strong lifter, a 62-year-old who no longer gains, someone who only does planks, people back from a break, and five ways of cheating.

**What this can and can't show.** The members are made up, so the numbers show how the *formulas* behave. They don't prove anything about real people.

| | Formula | Idea |
| --- | --- | --- |
| A | Volume | Total kg lifted |
| B | Strength level | Estimated one-rep max against bodyweight standards |
| C | Attendance | Sessions done ÷ planned, last 4 weeks |
| D | Improvement | How much stronger than before |
| E | Points | Points per workout that add up |
| F | Simple blend | 40% attendance, 40% improvement, 20% variety of muscle groups |
| G | Habit first | Like H, but using the best 3 of the last 4 weeks |
| **H** | **Forgiving habit** | The table above |

## Results

### 1. Does it measure effort, or the body you were born with?

Correlation: 1 means "moves exactly with", 0 means "unrelated".

| Formula | Effort (want 1) | Bodyweight (want 0) | Experience (want 0) | Men minus women (want 0) | Days in plan (want 0) |
| --- | --- | --- | --- | --- | --- |
| A volume | 0.56 | 0.52 | 0.18 | +26 | 0.42 |
| B strength level | 0.18 | 0.44 | 0.44 | +27 | 0.08 |
| C attendance | 0.84 | 0.04 | −0.03 | +3 | −0.02 |
| D improvement | 0.27 | 0.00 | −0.47 | +3 | −0.02 |
| E points | 0.77 | 0.05 | 0.03 | +2 | 0.60 |
| F simple blend | 0.64 | 0.02 | −0.34 | +2 | −0.03 |
| G habit first | 0.77 | 0.05 | −0.14 | +3 | −0.04 |
| **H forgiving habit** | **0.81** | 0.04 | −0.14 | +2 | −0.04 |

Volume and strength level mostly reward being big, male or already strong. Improvement punishes experienced lifters, because beginners gain faster.

### 2. Can it be cheated?

Points gained over an honest member. Near 0, or negative, is good.

| Formula | Honest score | Junk volume | Starting artificially low | One-set visits | A typo (extra zero) | 7 days a week |
| --- | --- | --- | --- | --- | --- | --- |
| A volume | 51 | +49 | 0 | −48 | +27 | +49 |
| B strength level | 60 | −27 | 0 | −54 | +40 | +2 |
| C attendance | 86 | 0 | 0 | +14 | 0 | +14 |
| D improvement | 39 | −7 | +61 | −39 | +61 | +5 |
| E points | 75 | +25 | 0 | +6 | 0 | +25 |
| F simple blend | 70 | −3 | +25 | −26 | +25 | +8 |
| G habit first | 90 | −2 | +2 | −70 | +1 | +6 |
| **H forgiving habit** | 91 | −2 | +2 | −71 | +1 | +5 |

The last column matters for health: A and E pay people to skip rest days.

### 3. Is it calm, and does it forgive a holiday?

| Formula | Normal weekly wobble | Drop after 1 week off | Drop after 2 weeks off | Weeks to recover |
| --- | --- | --- | --- | --- |
| A volume | 3 | 14 | 28 | 4 |
| B strength level | 0.4 | 0.2 | 1 | 1 |
| C attendance | 5 | 24 | **49** | 5 |
| D improvement | 13 | 10 | 46 | 7 |
| E points | 3 | 0 | −2 (rises) | 1 |
| F simple blend | 6 | 14 | 37 | 7 |
| G habit first | 4 | 4 | 32 | 5 |
| **H forgiving habit** | 3 | **2** | **13** | 4 |

This table is why H beats plain attendance. A two-week wedding trip halves a plain attendance score, and that is when people quit.

### 4. Eight familiar members

| Member | A volume | B strength | C attendance | D improve | E points | F blend | G habit | **H** |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Beginner, regular | 57 | 68 | 86 | 68 | 75 | 81 | 92 | **93** |
| Strong lifter, plateaued, regular | 97 | 100 | 86 | 9 | 75 | 58 | 86 | **87** |
| Light woman, regular | 23 | 44 | 86 | 64 | 75 | 80 | 91 | **92** |
| Heavy man, regular | 75 | 60 | 86 | 39 | 75 | 70 | 90 | **92** |
| Age 62, 2 days, no gains | 29 | 52 | 94 | 11 | 55 | 62 | 89 | **90** |
| Heavy man, comes 1 time in 3 | 50 | 96 | 34 | 20 | 29 | 41 | 55 | **58** |
| Only trains chest and arms | 33 | 24 | 84 | 37 | 58 | 55 | 79 | **81** |
| Only does planks | 0 | 0 | 85 | 38 | 48 | 52 | 78 | **80** |

Under strength level, the heavy man who skips two sessions in three scores 96 and the light woman who never skips scores 44. No member would accept that.

### 5. Why 60 / 25 / 15?

| Habit / progress / balance | Follows effort | Follows experience | Beginner minus plateaued lifter | Full body minus chest-and-arms |
| --- | --- | --- | --- | --- |
| 100/0/0 | 0.84 | −0.03 | 0 | 0 |
| 80/10/10 | 0.84 | −0.09 | 3 | 7 |
| 70/20/10 | 0.83 | −0.11 | 5 | 7 |
| **60/25/15** | 0.81 | −0.14 | 7 | 11 |
| 50/30/20 | 0.79 | −0.17 | 8 | 14 |
| 40/40/20 | 0.73 | −0.22 | 10 | 14 |
| 25/50/25 | 0.60 | −0.30 | 13 | 18 |

It's a judgement, not a proof. 60/25/15 is about as far as you can push progress and balance before the score stops following effort. 70/20/10 would be nearly as good.

### 6. A new member who never misses

| Formula | Week 1 | Week 2 | Week 4 | Week 8 | Week 16 | Week 26 |
| --- | --- | --- | --- | --- | --- | --- |
| A volume | 13 | 26 | 53 | 56 | 63 | 70 |
| B strength level | 51 | 52 | 54 | 58 | 64 | 71 |
| C attendance | 25 | 50 | 100 | 100 | 100 | 100 |
| D improvement | 0 | 0 | 0 | 0 | 94 | 79 |
| E points | 3 | 7 | 13 | 27 | 54 | 88 |
| F simple blend | 30 | 40 | 60 | 60 | 98 | 92 |
| **G and H** | 92 | 92 | 92 | 99 | 99 | 98 |

H gives 92 after one week, which is encouraging but not yet earned. So show "Building your score" for the first 3 weeks instead of a number.

## What's weak about H

- **Plain attendance (C) is nearly as good and far simpler.** H's real wins are three: it forgives a break, an empty visit earns nothing, and it notices skipped legs. If explaining three parts feels like too much, use the habit part alone.
- **"Follows effort" is partly built in.** In the simulation, effort *is* how often someone turns up, and 60 of H's points measure that.
- **Regular members bunch up around 90.** That's fine for "am I on track?", but useless for ranking people. That suits us.
- **Balance is only 15 points**, so someone who trains only chest and arms still gets 81.
- **Strength estimates are rough.** One-rep-max formulas can be off by around 10%, more at high reps. H ignores reps above 12 and compares people only with themselves.

## How other apps do it

- **Tonal** and **Caliber** give a *strength* score ([Tonal](https://knowledge.tonal.com/s/article/Strength-Score), [Caliber](https://caliberstrong.freshdesk.com/support/solutions/articles/48001257574-strength-score-user-guide)). That works for keen lifters who enter their bodyweight. We don't store bodyweight, and it's the unfair pattern in tables 1 and 4.
- **Fitbod** scores each muscle from your logged lifts ([Fitbod](https://help.fitbod.me/hc/en-us/articles/12732749777047)).

None of these answers the question our gym has: is this member still coming, and are they training well?

## Before this could ship

1. **You approve it**, and PRD section 11 and AGENTS.md rule 5 change first.
2. **One new field: sessions per week**, set by the trainer on a member's program. The app doesn't know it today, and the number of days in a program is a bad stand-in: an A/B plan has 2 days but is done 3 times a week.
3. **Test it on the pilot's real logs.** After two weeks, compare H with what the trainers think of each member. H needs about 6 weeks of logs to be judged properly.
4. **Rules to keep:** calculated, never stored. Seen only by the member and their current trainer, through `core/permissions.py`. No leaderboard, ranks or streaks. Never call a rest day a miss. Show which part to improve next, not just a number.
