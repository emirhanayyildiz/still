# Phone addiction: what the research says, and what timetrack could do

Collected 2026-12-12 (web search; the Consensus paper search was out of quota). Numbers are as the
papers/summaries report them; most studies are small and short, so treat effect sizes as rough.

## Findings

1. **A short pause before opening an app is the best-supported trick.**
   - *one sec* field experiment, 280 people, 6 weeks: a 10-second delay before target apps.
     36% of attempts were dismissed during the pause; attempts fell 37% vs week 1; actual opens
     fell 57% overall. The **"I don't want to open it" button** mattered most; the
     "deliberation message" did nothing; the delay alone helped somewhat.
     — Grüning, Riedel & Lorenz-Spreen, *PNAS* 2023 · https://pmc.ncbi.nlm.nih.gov/articles/PMC9974409
     (run with the app's developers involved)
   - 1,039 real users' logs: frictions reduce open attempts and make opens more intentional over
     time; people take breaks from the pause and **rebound quickly** to old use when they do.
     — Haliburton et al., *CHI* 2024 · https://www.medien.ifi.lmu.de/pubdb/publications/pub/haliburton2024chi/haliburton2024chi.pdf

2. **Grayscale screen: ~20–50 min/day less, but unlocks don't change.**
   - Screen time −20 min/day; daily unlocks unchanged (checking habit is deep).
     — *Mobile Media & Communication* 2024 · https://journals.sagepub.com/doi/10.1177/20501579231212062
   - Range across studies 22 min (N=133, Holte et al. 2023) to 50 min (N=112, Zimmermann &
     Sobolev 2022); biggest drop on social media/browsing, not video.
   - Grayscale lowers usage time — Wickord & Quaiser-Pohl, *CHB Reports* 2023 · https://doaj.org/article/5665cb9f421447b792d3ed7c0377a603
   - ~39 min/day less, ~220 students · https://uc.edu/news/articles/2022/10/n21124601.html
   - Adherence is the weak point: many switch colour back on within days.

3. **Just showing the numbers barely works.** Self-monitoring screen time alone doesn't change
   behaviour (Zimmermann 2021; Zimmermann & Sobolev 2022, cited in the 2024 paper above).
   Stats help as a way to *measure* the other tricks. A 2026 RCT (Wellspent) cut time on the most
   problematic app by ~29 min/day without changing problematic-use scores.
   — *JMIR mHealth* 2026 · https://mhealth.jmir.org/2026/1/e56824

4. **Goal reminders and hiding the feed both help; combining tricks rates best.**
   - Facebook study, 58 students, 6 weeks: goal reminders → fewer, shorter visits, less total
     time (but annoying); removing the newsfeed → less scrolling, shorter visits (some FOMO).
     — Lyngs et al., *CHI* 2020 · https://arxiv.org/abs/2001.04180v2
   - Review of 367 self-control tools (dual-systems framing). — Lyngs et al., *CHI* 2019 · https://arxiv.org/abs/1902.00157
   - 334 tools' reviews: tools combining several kinds of tricks are rated higher.
     — Lyngs et al., *IJHCS* 2022 · https://ora.ox.ac.uk/objects/uuid:1b26d9f8-8a14-467a-97db-634e583036b5

5. **No phone before bed.** Avoiding the phone 30–60 min before sleep: faster sleep onset,
   longer and better sleep, better mood and working memory (small trials, mostly students).
   — *PLoS ONE* 2020 · https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7010281/

## Feature ideas for timetrack

| # | Feature | Based on | Effort |
|---|---|---|---|
| A | **Pause screen**: opening a distracting app first shows a 10 s black decrypt screen ("you opened this 14× today") with a big *close it* and a small *open anyway* | 1, 4 | largest; most proven |
| B | **Grey hours**: phone goes black-and-white in a chosen window (e.g. 22:00–08:00); one-time permission over USB, no root | 2, 5 | medium |
| C | **Daily limit line**: e.g. "distracting max 1h" marked on the meter, one quiet notification when crossed | 3, 4 | small |
| D | **Weekly trend**: this week vs last for distracting time, opens, unlocks — shows whether A–C work | 3 | small |

Recommended first: A + C + D. Not decided yet.

Notes for A: Android can detect the foreground app (usage events or an accessibility service)
and show our own screen on top; the "close" option must be the obvious one, and expect people to
pause the feature — make re-enabling easy rather than impossible.
