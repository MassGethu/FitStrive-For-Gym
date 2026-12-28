# FitScore

**Status, Dec 22, 2026: built (PRD M13).** The formula is in `workouts/fitscore.py`. `workouts/standing.py` runs it on a member's own logs and draws the result on their home page, as Ascent or Loaded bar. Nothing is stored except their weight, planned days and chosen view.

The Dec 18 study further down recommended formula H, which scores showing up. H answers "am I on track?". It can't answer "where do I stand?", so this formula adds that.

## The formula

**FitScore (out of 1000) = 4 × Strength + 4 × Rhythm + 2 × Climb**, each part 0 to 100.

| Part | Points | Question | How |
| --- | --- | --- | --- |
| Strength | 400 | How strong are you for your body? | Between three marks: 0 = half the Indian benchmark, 50 = the Indian benchmark, 100 = the world mark. Averaged over legs, push and pull |
| Rhythm | 400 | Do you do what you planned? | Sessions done ÷ planned, best 4 of the last 6 weeks |
| Climb | 200 | Are you moving, for someone at your level? | Share of the gap to 100 you closed: steady = 60, closing 5% of the gap = 100 |

**The benchmark is the Schools idea, made continuous: Indian at the start, global at the top.** Schools took the worst and best of an age and scored between them. Here 100 is a top-10% drug-tested powerlifter aged 18 to 35 ([809,986 competition entries](https://pubmed.ncbi.nlm.nih.gov/39060209/)). 50 is half of that, scaled down to India (next section). Half of 50's lift is 0. Both marks are then adjusted for bodyweight ([published exponents](https://pubmed.ncbi.nlm.nih.gov/10613442/) for squat and bench) and age.

| Best single lift | Man, 70 kg: 0 / 50 / 100 | Woman, 58 kg: 0 / 50 / 100 |
| --- | --- | --- |
| Squat | 46 / 92 / 209 kg | 28 / 56 / 135 kg |
| Bench press | 30 / 60 / 145 kg | 15 / 30 / 81 kg |
| Deadlift | 55 / 111 / 246 kg | 34 / 67 / 162 kg |

**Why different goals can share it.** Whatever the goal, good training moves strength *for your body*. Build muscle or strength and your lifts go up. Lose fat and your bodyweight goes down while your lifts hold. Train for health at 62 and you're compared with 62. The exception is a cardio goal: we log no pace or distance, so it only earns Rhythm.

**Why a logarithm.** Strength grows in percentages, and gains flatten after 1 to 2 years for every age and sex ([14,690 people](https://pure.solent.ac.uk/en/publications/long-term-time-course-of-strength-adaptation-to-minimal-dose-resi/)). So +5% earns the same at 20 kg and 200 kg, and Climb expects less from someone near their limit.

## Are the benchmarks Indian?

They are now. Until Dec 22 they weren't: they came from an international paper whose numbers match ordinary American competitions almost exactly, and were checked against American averages.

**How the Indian marks were made.** [OpenIPF](https://www.openipf.org/mlist/pi) publishes every lift from Powerlifting India's drug-tested meets. We compared Indian national championships with American ones: ages 18 to 35, no equipment suits, adjusted for bodyweight, 3,415 Indian and 2,448 American entries, 2017 to 2026. The multiplier is India ÷ USA:

| | Squat | Bench | Deadlift |
| --- | --- | --- | --- |
| Men | 0.88 | 0.83 | 0.90 |
| Women | 0.82 | 0.75 | 0.83 |

- **How sure is this?** The direction, fairly. The size, less so. With only meets from 2022 on, the gap is up to 4 points smaller. Against American college nationals (ages 18 to 23) it is smaller again. Indian regional meets look level with American local ones, but regional lifters are more selected.
- **It follows your idea that levels meet at the top.** Ordinary people differ more than national lifters do: median grip for men around 35 to 40 is 35 kg in South Asia and 50 kg in Europe and North America ([PURE study](https://pmc.ncbi.nlm.nih.gov/articles/PMC4833755/), read in a [summary](https://evidencedigest.com/grip-strength-reference-ranges/), not adjusted for body size).
- **Age needs no Indian version.** From about 40 to 70, both countries lose roughly 1 point in 100 a year.
- **Deadlift and bodyweight:** we had guessed an exponent of 0.6. Both countries' results say about 0.4, so it's now 0.4.
- **One scale for every member.** We don't ask anyone's ethnicity. India is a setting of the app, not of a person.

**Biggest hole:** we found no gym strength data for ordinary Indian women, so their mark rests on competitors alone. **The real fix is your own gym:** once about 50 members have 8 weeks of logs, their middle Strength should be near 50. If it isn't, change the `INDIA` numbers in `workouts/fitscore.py`.

## Does it work?

Run `.venv/bin/python docs/fitscore/standing.py` (5 seconds). Its 1000 invented members deliberately break the formula's assumptions about size and age. They show how the formula behaves, not how real people will.

**Against real people it wasn't built from.** Average bench press of each group:

| Group | Bench at bodyweight | World-only scale | Indian scale |
| --- | --- | --- | --- |
| Bengaluru men, never trained (120) | 53 kg at 64 kg | 31 | 44 |
| Bengaluru men, after 8 weeks of training (48) | 64 kg at 66 kg | 44 | 56 |
| Vijayawada men, 6+ months in a gym (40) | 44 kg at 72 kg | 12 | 26 |
| Vijayawada men, 8 weeks later (20) | 49 kg at 72 kg | 21 | 35 |
| American men 20-29 | 85 kg at 80 kg | 56 | 65 |
| American women 20-29 | 41 kg at 63 kg | 47 | 63 |

Sources: [Bengaluru](https://pmc.ncbi.nlm.nih.gov/articles/PMC11099261/), [Vijayawada](https://doi.org/10.29219/fnr.v67.8972) (rows after training use only the groups that got no supplement), Americans from Cooper Institute medians ([third-party copy](https://fitnessnorms.pages.dev/strength/cooper-bench-press/trend/)). The two Indian groups disagree with each other, and 50 falls between them.

**Is it equal?** 0 means unrelated.

| | Bodyweight | Age | Men minus women | Days in plan | Showing up | Strength for body |
| --- | --- | --- | --- | --- | --- | --- |
| Total kg lifted | 0.52 | −0.28 | +1.38 | −0.01 | 0.05 | 0.52 |
| Squat ÷ bodyweight | 0.03 | −0.34 | +0.94 | 0.00 | 0.11 | 0.72 |
| **FitScore** | −0.07 | −0.05 | −0.02 | −0.05 | **0.70** | **0.53** |

**Different goals, week 4 to week 52:** lose fat 557 → 643, build muscle 557 → 627, get strong 626 → 694, healthy at 62 595 → 653, from zero 477 → 545, already advanced 752 → 787.

**Familiar members:** light woman, regular 675. Heavy man, regular 673. Strong but comes 1 time in 3: 588. Beginner, regular 647. Strong and regular 789.

**Cheating** (against an honest 734): junk volume −173, starting artificially low −5 (never ahead after a first month; see below), a repeated typo −1, training daily +46, one-set visits earn no score.

**Time off:** a normal week moves it about 22 points. One week off costs 27, two weeks 66, four weeks 250.

**Why 40/40/20?** At 50/30/20 the strong member who skips two in three scores about the same as the light woman who never misses. At 30/50/20 the score stops saying much about where you stand.

## Ranks

The Schools ladder, from fixed scores, the same for everyone: Bronze 3 (0), Bronze 2 (300), Bronze 1 (360), Silver 3 (420), Silver 2 (470), Silver 1 (520), Gold 3 (570), Gold 2 (620), Gold 1 (670), Elite (730), Champion (800), Unreal (880).

- Placement (Dec 24): the score shows from the first workout and the rank after three. In the first 4 weeks Rhythm is days trained ÷ days due by now, so each early workout lifts the score and someone on plan never drops.
- Everyone has a score (Dec 28). Without a weight entered it uses 65 kg for men, 55 for women and 60 otherwise (ICMR-NIN 2020 reference adults), and a 3-day plan. An area never trained, or logged without kg, is 0 for Strength until it's there; it no longer blocks the score.
- Starting light on purpose (Dec 28): Climb counts gains from the best of the first 4 weeks of an exercise. Before, one light week paid up to 80 points a month later. Now one or two light weeks pay nothing. Three or four can still peak about 20 higher for two weeks, after costing about 145 points for each week held back.
- You go up at once. The rank shown is from your best score of the last 4 weeks, so one bad week takes nothing.
- The rank is not a position against other members. The opt-in leaderboard (PRD M14, Dec 24) is separate, and orders people by the total score. This study suggested ranking Climb instead, so a beginner can win: try that ("most improved") if people lower down lose interest.

## What's weak about it

- **The exercise table is mostly our estimate.** Only squat, bench and deadlift have published numbers. If one exercise is 20% off, the score is about 17 points off. Machines differ between gyms: the Vijayawada men's leg press averaged about 60 kg, where our table expects about 180. A trainer should check `LIFTS`.
- **Dumbbells:** the table expects the weight of one dumbbell. Someone who logs the pair gains about 67 points per area, so the logging screen must say which.
- **The reference bodyweights and the Climb numbers are our choices,** not published values.
- **Strength for body isn't health.** Never present it as a medical number.

## Decided when it was built

- **It's opt-in and private.** Only the member sees the score, rank and weight, unless they join the leaderboard, which has its own consent wording and never shows the weight. Showing it to a trainer would need a new consent version.
- **The member sets the planned days** (2 to 6). Choosing 2 to make it easy is possible, so the leaderboard shows the planned days beside each score. If trainers ever see it, let the trainer set it.
- **A gym's own exercises count for Rhythm and Climb, never Strength.** We can't know what they compare with.

**Still to do:** a trainer checks the exercise table, then scores 5 to 10 real members by gut feel. If the formula disagrees badly, fix the formula.

---

# Earlier study (Dec 18): eight simpler formulas

**Replaced by the formula above, kept for its comparisons.** It compares eight ways of doing it, so you can decide later with numbers in front of you.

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
