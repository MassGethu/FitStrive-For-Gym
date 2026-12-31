# Phone walkthrough

A check of every role on a real phone, before the pilot (AGENTS.md build item 7) and again on the live site after deploy. About 30 minutes. Use two phones if you can (one member, one trainer or owner), or two browsers on one phone.

## Set up

```bash
.venv/bin/python manage.py demo_data --reset      # prints the password for every demo account
.venv/bin/python manage.py runserver
cloudflared tunnel --url http://localhost:8000    # second terminal; open the https address on the phone
```

Demo accounts (all `@demo.test`, same password): `owner`, `karan` and `tanvi` (trainers), `asha` (4 weeks of workouts), `meera` (slowing down), `bina` (no workouts, membership ends in 3 days), `chirag` (expired), `dev` (waiting for approval), `esha` (left the gym).

Write down anything that looks wrong, is hard to tap or is slow, with the step number. Stop the tunnel (Ctrl+C) when you finish.

## 1. Joining (new person, phone 1)

1. Log in as `owner`, open **Invite link**, and send it to the phone (WhatsApp to yourself).
2. On the phone, open the link in a private tab and sign up as a new person. Check that the date picker, the phone keyboard and the consent screen are all easy to use.
3. Try a birth date under 18: you should be refused, kindly.
4. After signing up you should see "waiting for approval" and nothing else.

## 2. Owner

1. Home: the counts (approvals, expiring, active, expired) match the demo data. **Renewals ahead** opens on the busiest week. Tap other bars: the names change. The first bar has the same number as "Expiring this week", and Bina's name there has a WhatsApp button.
2. **Approvals**: approve the person from step 1 and also `dev`. Both disappear from the list.
3. **Expiring this week**: Bina is there. Tap the WhatsApp button and check that the message is right and goes to her number (don't send it).
4. Open Bina: add a payment of ₹750. The amount she owes drops to ₹0.
5. Open Chirag (expired): **Renew**. The new membership starts today.
6. Change Asha's trainer to Tanvi, then back to Karan.
7. Members list and Asha's page: you see the last workout date and "this week" count, and **no** sets, weights, exercises or comments.
8. Remove the person you approved in step 2 (bottom of their page). They drop off the list.
9. **Trainers**: send the trainer link to the phone and sign up as a new trainer in a private tab. They see "waiting for approval". **Approvals** shows them under **Asking to be a trainer**: approve them, and their home shows **Your clients**, empty.
10. **Trainers → Remove** that trainer. Their next page says they're not in a gym.

## 3. Trainer (`karan`)

1. **Your clients**: Meera is on top under **Check in with** ("Was about 3 a week"), then Asha under **On track** and Bina under **Just started**. Esha (left the gym) is not there.
2. Open Asha: recent workouts, best sets, Progress link. You see no phone number, email or birth date.
3. Open her latest workout and edit the comment. Save an empty comment and the comment is removed. Write one again.
4. **Templates**: open "Strength base", change a weight, and check that Asha's own program did **not** change.
5. Open Asha's program and change a target. Log in as Asha (step 4) and check that she sees the change.
6. Bina: **Log a workout for Bina**, do two sets, Finish. It shows "Logged by Karan Mehta".
7. Log in as `tanvi`: she sees Chirag only, and opening Asha's address (copy it from Karan's phone) gives "not found".
8. **Templates → Starter programs**: open one, **Add to my templates**, change a number, then give it to Bina.
9. **Exercise library**: tap a few video links. YouTube opens, and the video really shows that exercise.
10. **Reaction**: open Asha's latest workout and tap 👏, then 💪, then 💪 again to take it back, then 🔥. The page doesn't jump. As `tanvi`, that address gives "not found".

## 4. Member (`asha`, ideally at the gym on mobile data)

1. Home shows her score as a mountain (Ascent). Tap **Loaded bar**, then **Ascent** again. Tap **Start Day A · Legs**.
2. Log every set with one thumb. Change a weight, mark a set done, add a set, remove one.
3. **Offline test:** turn on airplane mode halfway, log two more sets, lock the phone, unlock it, reload the page. Nothing is lost. Tap Finish: it waits. Turn airplane mode off: it sends, and the summary shows personal bests.
4. **History**: the workout is there with Karan's comment on the earlier one. Edit a set and delete a test workout.
5. **Progress**: the body lights up with the last 7 days. Tap a few muscles, on the body and in the list: the same exercises show. Then week bars (empty weeks are grey, never red), squat chart going up, "+… kg vs your first session".
6. **My program**, **My gym** (plan, end date, payments) and **Your profile** (change your phone number).
7. **Exercise guide**: search "squat", filter by muscle, open a video and come back.
8. **FitScore** (as `bina`, who has never logged): Home says her first score comes after one workout; there is nothing to turn on. Log one with two exercises, leaving the kg empty: a line asks for the kg, and one number fills the other empty boxes. After Finish she has a score for a typical weight. **Add yours**, enter a weight, then **Delete my weights** on the same page: the score stays. As `karan`, check that Asha's page shows no score and no body weight.
9. **Leaderboard** (as `asha`): Menu → **Leaderboard** shows the join screen and no names. Log in as `farah`: five people are listed and Asha isn't. As Asha, join with a nickname and check it appears for Farah, then leave and check it's gone. As `karan`, the address /log/leaderboard/ is refused.
10. **Greeting and feeling** (as `asha`): Home greets her by name with one true line, and moves only on the first visit of the day. On **Today**, press and hold each of the three buttons: the bar's plates should change smoothly. Start with **Tired or slept badly**: lighter weights, and **Usual workout** puts the normal ones back. Finish it, then start the same day again with **Normal**: the light weights must not come back.
11. **During the workout**: the warm-up note goes away at the first ticked set. Started with **Strong**, an exercise they've earned more on says "Using … kg", with the sets already filled in; **Undo** puts last time's weight back. With **Normal** it says "Try … kg": tap **Use it**, then **Undo**. Ticking sets must feel instant on the slowest phone you have. As `karan`, nothing on Asha's pages says she was tired.
12. **Animations**: from **Today**, tap a feeling: the bar should travel into the first exercise without stutter (up-to-date Chrome or Safari; other browsers just change page). In the workout, add and remove sets quickly: the numbers stay in order. Lift more than last time and tap **Finish**: the gold card counts up once. Turn on "reduce motion" in the phone's settings: none of it moves.
13. **Rest and last set**: tick a set. A ring fills around the next one and "Rest 2:30" (barbell) or "Rest 1:30" (anything else) counts down next to **Finish**. Tap the time, then **+30 sec**: the ring drops back a little, and the next set of that exercise starts with the longer rest, next week too. Lock the phone for half a minute: the time is still right. Tick early: the ring moves on. On the last set of the day, the plates come off and Finish glows once; untick it and they go back on.
14. **Trainer's reaction**: Home shows Karan's reaction on a card that lands once. Tap it to open that workout. Log another workout: the card is gone from Home, but the emoji is still in **History**.

## 5. Leaving (`esha`)

1. Log in as `esha`: home says she's not in a gym, and **Your records** still opens her history, progress and program.
2. **My program** has no edit buttons; the score and **Start** button are gone.
3. As `karan`, Esha's old address gives "not found".

## 6. All phones

- Text is readable in sunlight and nothing needs zooming in or scrolling sideways.
- Every button is easy to hit with a thumb; nothing important sits under the browser's bottom bar.
- Back (the phone's back gesture) never loses a half-logged workout.
- Log out, then log in again with the password manager's autofill.
- Forgot password: the email arrives (in the `runserver` terminal locally) and the link works on the phone.
