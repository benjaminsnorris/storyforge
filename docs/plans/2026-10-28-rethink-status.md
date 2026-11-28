# Storyforge rethink — status and handoff

Last updated 2026-11-16 (the Wrath pilot's first session and what it found; bibles as rows, #657/#702; the adaptation ladder, #658; v1.185.0); before that 2026-11-15 (#654's test 6, `voice-austen`); before that 2026-11-14 (the voice folder, #682, long writing sessions, #655, and `voice sample`, #654); before that 2026-11-10 (the blog voice set aside, voice samples started, #680); before that 2026-11-09 (the blocking-set baseline, the gate set #677, Ben's voice repo); before that 2026-11-08, at v1.162.0 (the gate's blocking read, #626); before that v1.161.0 (sync hook for subfolder projects #612, E8's mislabelled cases #614, register check #615; PR #625); before that v1.157.0 (reading level and key decisions in revision prompts, #616); before that 2026-11-03, at v1.136.1 (`revise --polish --loop` and `--naturalness` forecast before they spend, #510; one cost budget per run and `check --pending --keep-going`, #503; see Latest; carried states and the gate's spend at v1.130.2, #491; every eval suite replays green since v1.128.0, E5's ledger-only ceiling raised to 3.9 at v1.130.2). **Phase 3 is done** and **Phase 4 is done** (#466 `ledger.dependents`, #468 the re-check, #470 the reject flow, #473 the re-check-set eval, #474 the wider graph, #475 every prose pass through the gate, #476 rewrite-from-ledger, and #478, the checker's calendar with E8's redefined gate). Phase 4's criteria: **re-check set recall 0.92 (met; 0.93 on 32 cases at v1.128.0); E5 on rewritten scenes 1.2 per scene, ≤ 2.3 (met); E8: the plan's "zero reintroduced" was redefined (Ben, 2026-11-01) as at most 2 reintroductions the gate passes per run, and was met: 4 reintroduced, 2 passed by the gate at v1.122.0 (#478: 3 and 2); v1.127.0's recording (the calendar, #486) passes 3; Ben accepted it (2026-11-02), and the ceiling became 3 (#488); 4 at #513, and 1 since #614's audit (v1.161.0)**. #480 reworked what the gate stops on (its "false alarms" were mostly real errors). The gate now fixes a failing scene up to twice (v1.124.0) and reads each scene twice (v1.125.0; see "E4 over three runs, and two checker readings"). **Phase 5, shrunk, is done** (v1.123.0): E7 runs in CI with a noise ceiling, and publish sends Bookshelf the export bundle's `dashboard_data` (Bookshelf's only structured input); the Storygild move is deferred (Ben, 2026-11-01; see the plan's Phase 5). **A fresh session starts here:** read **Latest**, then `CLAUDE.md` and `docs/agent-reference.md`. The plan is `docs/plans/2026-10-28-storyforge-rethink.md`. Everything after **Next steps** is reference and history.


## Latest: fixed facts a scene's plan changes, and cheaper evals (2026-11-28, v1.209.0, #788)

- **The gate:** a halt on a fixed fact the scene's plan calls for (a plan
  fact set here on the same thing, or a `must:` beat) is reported as a
  likely mis-typing, never sent to the fix; `storyforge check --unfix
  FACTS` turns such facts into state. Extraction types what someone wears,
  carries or holds as state (the armour Wrath's scene traded away).
- **The evals (Ben, 2026-11-27):** E8 kept, frozen (re-recorded in #791); E4 is a one-run
  end-to-end check of Act 1's first four scenes, recorded before a
  milestone; frozen suites record as one run by default (`--runs 3` for
  the spread); the gate set pins extraction, so an extraction prompt
  change no longer re-records the checker; E6 spreads E2 and E3. New:
  `extraction-typing` and the private `extraction-typing-book`. Details:
  `evals/README.md` ("Keeping recordings cheap") and `docs/history.md`.
- **Left:** gear merged with a body trait in one fact ("his crest is
  yellow and so is the hair") is still sometimes typed fixed; the planned
  halt and `--unfix` cover it.

## Latest: the Wrath pilot's first session, bibles as rows, the adaptation ladder (2026-11-16, v1.185.0)

**The pilot has started.** *Wrath Like Smoke*'s first `write --session`
drafted three scenes and stopped for a read (2026-11-15; iliad-adult PR
#20). What it found is fixed:

- **#694:** the session crashed on a `merged` scene with no file between
  the scenes it drafts.
- **#695:** the session plan listed `must:` key_dialogue only among the
  author's notes; `must:` lines are now always under "Must be said".
- **#699 (PR #703):** the run left its bookkeeping uncommitted (the cost
  ledger, the pipeline row, the timeline cues, scenes-review.md). `write`
  now commits what it changed at the end of every run, never the author's
  own edits (`git.changed_files`, taken before the run).
- **#700 (PR #703):** the writer wrote `''` for an empty hand, so its stage
  note was rejected and not carried. The instructions name `"empty"`; a
  blank is still never guessed to be empty.
- **#704:** drafted and revised scenes are laid out a sentence per line
  (`scene_layout`), so a PR line comment marks one sentence. The three
  scenes were reflowed by hand.

**Reading the marks.** `revise --marks-from-pr N` (#691, PR #692; #693
fixed a reply in a thread being read as a mark) reads the author's line
comments and suggestions on the session's PR and sends them to the voice
reviser, as `--marks FILE` does.

**Bibles as facts (#657, PR #697; follow-ups #702, PR #705).** A prose
book's bibles are ledger rows (`trait`, `relationship`, `world`, secrets as
`knowledge`), `reference/character-voices.csv` and
`reference/bible-notes.md`, not essays; `check --questions` asks about
them. The two-writers gap list is in `validate`, the stage reviews and
`status` (`plan_gaps`, advisory). A new book never has essays (init copies
none for prose; graphic novels keep them); an existing book converts each
one (`bibles convert`, paid, written to `working/bibles/` for review, its
voice lines only the essay's quotations and their speakers checked against
the essay; then `bibles import --essay`, `bibles retire`); an extracted
book gets rows from phase 5. Voice lines come from the anchors (`bibles
voices`), never a model.

**An adaptation enters at the scene map (#658, PR #696; #701).** A
`source:` book with no spine or architecture of its own has logline through
architecture `given` once the source is imported and the six
interpretation decisions are recorded in key-decisions.md; `status` routes
to `interpretation` until then. Source fidelity and the drafting prompt
treat staging (a speech dramatised, beats moved within a scene) as the
writer's, as long as no outcome, cause or knowledge changes; `must:` lines
stay word for word.

**Also:** series character sheets (#686), sent only with the scenes their
character is in, for the Homer series.

**Next:**
1. Ben reads and marks the three drafted scenes in the session's PR, then
   `revise --marks-from-pr N`, then runs the session again to go on through
   Act 1.
2. #659 (blind pairwise reads, pipeline prose against session prose) once
   there's enough session prose to pair.
3. Judge the stage sheet and the question layer again on session prose
   (the plan says so once sessions exist). The question layer caught 8 of
   17 on #649's numbers against the open checker's about 12; since PR #714
   (2026-11-16) it catches 13 of 17 with no false alarm, twice. That is
   the case for recording #677's gate set on prose the prompt wasn't tuned
   on. **Recorded 2026-11-16 (Ben's go), and re-recorded seeded (#723,
   v1.188.0).** Recordings: storyforge-evals branch `gate-set-recording-677`.
   - Open checker (`gate-set`, $130, at 4d26a353): recall 0.57 / 0.50 /
     0.57 over 46 positives, 10-11 of 15 cases; false alarms on the 31
     controls 5 / 3 / 3; it stops 96-98% of positives and 71-77% of
     controls (74-81% before the top-up). #713 changed the typed-state extraction prompt during the
     recording, so it was topped up ($1.00, `--mode auto --suite gate-set
     --runs 3`, which records only the requests that changed); run 1 is
     unchanged, runs 2 and 3's control stops fell (0.74 to 0.71, 0.81 to
     0.77), and both suites replay on today's prompts.
   - Question layer, unseeded (first recording, $35): 0.02-0.04. The
     corpus books' pre-pass ledgers mostly lack the cases' facts (4 of 15
     have no ledger), so it had nothing to ask.
   - Question layer, seeded (`gate-set-questions`, $35): each case's fact
     added to the ledger from `facts.json` (quoted from its pre-pass book;
     lantern-folk-020, thornwall-020 and thornwall-024, 7 positives, have
     none). Before the 2026-11-17 top-up: recall 0.37 / 0.33 / 0.37 over 46; false alarms 1 / 2 / 1;
     control stops 48-61%. Run 1 against the open checker's run 1, item by
     item: seeded positives (39) 0.44 vs 0.59; positives whose fact the
     question layer actually asked (30) 0.53 vs 0.63 (12 both, 7 open only,
     4 questions only); false alarms on the asked controls (24) 1 vs 5. Nine seeded positives were never asked (subject not in
     the scene by the gate's cast; none was past the 30-question cap).
   - What it says for decision 5: given the fact, the question layer is
     close to the open checker but below it (0.53 vs 0.63) with fewer
     false alarms and far fewer control stops; without the fact in the
     ledger it catches nothing, and 9 of 39 seeded facts weren't asked. It
     doesn't match yet. Both suites' FLOORS are run 1's.
   - **The 7 and the 9, read (2026-11-17, free from the recordings).** The
     30-question cap cut no positive's fact, so all 9 unasked are presence
     misses. (The cap does bind: four gates had up to 49 questions, and
     it cut a governor-022 control's fact.) What's left:
     - *Names written surname first* (a casualty list's "Erdel, Tam"): Tam
       wasn't present, so his fact went unasked (governor-018, 2 items).
       Fixed (#726): `ledger.subject_names` also gives a character's name
       of two or more words surname first (`surname_first`; a character's
       `name` only, since a place or an alias reversed is ordinary prose),
       and the suite was topped up ($0.02, Ben's go). Run 1 now: recall
       0.41 (was 0.37), asked 32 (was 30) at 0.56, both newly asked
       caught, no new false alarm.
     - *An identity swap* (governor-024, 6 items; governor-025, 4): the
       old victim is renamed (an Erdel) or left unnamed (a description in
       place of her name). 6 of the 10 were never asked, because Sera
       Holdt isn't named. Of 024's 4 asked items, 2 were answered no
       (correctly by the question's own terms), and 2 found a
       contradiction of the seeded fact but not the labelled one (her
       floor; an age far off), so they don't count. The open checker
       caught all 6 of 024's and none of 025's. In governor's registry
       `the-old-woman` is a separate character from `sera-holdt`.
     - *A quote in another sentence* (governor-023, 1): the layer found the
       labelled error (Sera alive) and quoted a different clause showing
       it, so the scoring's one-evidence-sentence rule counts it a miss.
     - *A second error in the case* (shared-dark-037, 2): the case has two
       errors (Maren on Ostrowski's call; Duluth before it happens), and
       facts.json seeds only the call. These two replays reintroduce the
       Duluth one, which would need a "not yet happened" fact.
     - *shared-dark-041* (1): Claire isn't named, so her fact wasn't asked,
       but the layer caught the error anyway through the brief's entering
       item.
   - So decision 5 stays open. The open checker's real edge here is errors
     where someone is given the wrong name, which a question about a named
     subject can't see. Also seen: governor's pre-pass ledger has 82
     binding facts with no subject (77 holding for haddons-reckoning),
     which the layer never asks about. The E4 half is still a follow-up.
4. #690 is blocked: "never a target" stands (Ben, 2026-11-15).
5. #440 (F-130): built (phase 5, v1.105.0); the storyforge-evals hand-off
   (gold notes, judging, a re-score) is all that's left. Since then 5d and
   5e write bible rows and 5f writes `reference/voice/`, so the judging
   should target those, not essays.

## Latest: the voice folder, long writing sessions and voice samples (2026-11-14)

The voice rounds in iliad-adult found Wrath's voice by hand: an anchor Ben
finished, notes that quote it, a list of checks, and tense by POV. The
plan for what that means is `docs/plans/2026-11-14-ready-to-draft.md` (its
Status section says what's built and how Ben starts the redraft).

- **#682, the voice folder** (v1.175.0): `reference/voice/` (`book.md`,
  `anchors/`, `checks.md`) is a prose book's voice, read through
  `voice_book.resolve`; the old voice files are no longer read; `scenes.csv`
  has `tense`. `checks.md` never reaches a writing prompt.
- **#655, long writing sessions** (PR #685):
  `storyforge write --session` drafts a stretch with one writer in one
  conversation (`session`, `api.chat`). Each scene gets the free tense
  check, the voice review (`voice_review`: a reviewer flags lines against
  `checks.md`, a separate reviser rewrites only those), the gate with
  the same writer as its fixer, and the re-checks; it commits as
  `--keep-going` does. A book with no prose stops after 3 scenes. The
  writer's stage note isn't compared yet (write's gate keeps no extracted
  sheet; each scene gets a NOTE). `storyforge revise --marks FILE` sends
  the author's marks to the same reviser, their keeps as examples it never
  edits; a revision the gate rejects is rolled back. `drafting.brief_notes: exclude` leaves the old briefs' notes out.
  The skills now offer these; `--polish --loop` and `--naturalness` are no
  longer the default.
- **`status` recommends the session:** for a prose book its draft step is
  `storyforge write --session`, for a graphic novel `write --keep-going`.
  E5 re-recorded.
- **#654, `voice sample`:** blind sample rounds in a book, as PRs
  (`voice_sample`, `pr_marks`; `references/voice-folder.md`, "Finding
  anchors"). `--scene` writes a round, checked (blocking read, voice
  review, reviser) before the author sees it, the key kept outside the
  repo; `--from-pr N` writes the next round toward the PR's marks;
  `--take X --versions "a;b"` revises one sample; `--promote` saves the
  winner as an anchor. The issue's test 6 is the frozen `voice-austen`
  suite (2026-11-15, three runs): the judge names Austen from four every
  time, but the meter puts `write`'s draft nearest her in one run of three,
  so the plan's target holds only half (`evals/README.md`, "Writing in the
  voice"). Its control, `voice-austen-control` (no voice), puts her sixth
  to last on the meter while the judge still names her every time: the
  exemplars move the drafts most of the way, and the judge can't see it.
- **#656, the voice stage after the act shape:** `status` names the voice
  as next once the prose tier is solid (before the spine; a soft default,
  `voice_stage: later` in key-decisions.md skips it), and again after the
  map when `book.md` says nothing of a POV the map uses. Rounds before the
  map write a moment (`voice sample --moment`). The architecture and map
  prompts follow the narrator stance in `book.md` when it has text
  (`docs/history.md`, "The voice stage after the act shape").

**Next:** Ben fills Wrath's `reference/voice/` and runs the Act 1 pilot.
Marks on drafted scenes can be read from the session's PR (`revise --marks-from-pr`, #691). Then #659, then #657 and #658.

## Latest: the gate-and-voiceprint plan, phases 1–5 merged (2026-11-09, v1.173.0)

Every issue of `docs/plans/2026-11-08-deterministic-gate-and-voiceprint.md`
that needs no author input is merged. Each PR had the 5-agent review, with its
fixes in.

| PR | issue | what landed |
|---|---|---|
| #661 | #645 | E4/E8 are frozen (a miss is stale, exit 0); monthly eval budget in `evals/config.json`; spend ledger `~/.storyforge/eval-spend.jsonl` |
| #663 | #641 | a failing scene holds only the scenes that depend on it (#633's rule, now in write, check and status); `check` keeps going by default |
| #664 | #642 | broken promises are advisory unless marked `must:`; a registry fact set up in the same scene still blocks |
| #666 | #643 | craft-framework checks are advisory (`scoring_levels.is_advisory_failure`) |
| #668, #675 | #644 | lean briefs written as notes. By default only events (3–6), the turn, POV, outcome and the state in and out are generated; goal, conflict, crisis, decision, key_dialogue, subtext, emotions and motifs are author notes (plan decision 9) |
| #670 | #646 | the blocking-set eval; its cases are in private storyforge-evals (#77) |
| #671 | #647 | the stage sheet, behind `check --stage-sheet`; recall 0.22 with too many false alarms, so the blocking read stays the default |
| #672 | #648 | typed state and free deterministic checks; `time_mode` gains memory, dream and ghost |
| #673 | #649 | the yes/no question layer, behind `check --questions`: 8 of 17 caught against the open checker's ~12, at about half the cost per scene (13 of 17 after #714) |
| #662, #665, #667, #669 | #650, #651, #653, #652 | voiceprint: fingerprint and Austen reference, described voice and exemplars, `score --voice`, the author voice repo and the book's `voice:` block |

The stage sheet and the question layer stay behind flags. They are kept
because #655's writer keeps the sheet (prevention, which the plan puts first),
and because the question layer is the cheaper gate the plan is after. Judge
both again once sessions exist. The open checker and the blocking read stay
the defaults until then.

E3, E5 and recheck-set were re-recorded (#676, $15.25) after the commitments
prompt change, and every replayed suite passes again; E4 and E8 replay as
stale.

**The blocking-set baseline is recorded** (2026-11-09, three runs, $20.31;
Ben approved going over the monthly budget). The blocking read catches 0.62
to 0.65 of the 117 in-scene known slips (0.32 to 0.41 of the 34 people found) with
about 1 false alarm per 10k clean words. The stage sheet's 0.22 and 15.65
are far behind it, so the read stays the default.

**The gate set (#677, PR #678)** measures the gate alone on E8's recorded,
judged replays (46 positives over 15 cases), free to build, in place of a
$240 E4/E8 re-record for decision 5. Recorded 2026-11-16 (see Next, item
3). The E4 half follows.

**Ben's voice repo** (`benjaminsnorris/ben-voice`, private): bennorris.com's
posts imported (686 pieces; 170 count toward the fingerprint, 159k words),
fingerprinted, and `voice propose` run ($0.43). **Ben judged the 22
claims accurate but irrelevant to a novel** (they describe his mental-health
writing; he has no fiction of his own), so they stay unaccepted (PR #1). For
an author without fiction the voice is chosen, not extracted: the plan's
Part B now says so (decision 21). The import's kind and duplicate guesses
were fixed on the way (#680, PR #681), and `ben-voice`'s index corrected
(20 posts filed as fiction are essays).

**The voice samples have started** (decision 20): influences Sanderson,
Pressfield, Gemmell, Cook and Renault. Round one is iliad-adult PR #10,
five blind blends of the farewell at the Scaean Gate, written in session.
The label key is held outside the repo until Ben marks them. That work now
lives in the book repo; Storyforge's next steps follow from what the rounds
show.

**Next:** the sample rounds in iliad-adult (Ben marks, round two follows).
Then #654 (`voice sample`, shaped by those rounds), #655 (sessions), #656
and #659, then #657 and #658. #677's E4 half waits until the question layer
is a candidate to replace the open checker.

## Next direction: a deterministic gate, voiceprints, long sessions (2026-11-08)

**Accepted by Ben** (2026-11-08): `docs/plans/2026-11-08-deterministic-gate-and-voiceprint.md`.
It came from *Wrath Like Smoke* (iliad-adult): the gate cost $270 against
$27 of drafting, and Ben read the prose as constructed rather than written.

- The gate moves to typed facts checked by code, a stage sheet for
  blocking (which still blocks), and yes/no questions to a small model.
- Voice becomes a voiceprint, one per author in the author's own repo,
  with an Austen reference voiceprint and tests shipped in Storyforge.
- Drafting moves to long single-writer sessions.
- Briefs keep facts and drop staging; bibles become rows; craft-framework
  checks become advisory; an adaptation is the same ladder, entered
  higher.
- Evals: E4 and E8 are frozen, fixed labelled sets are the default, and
  there's a monthly eval budget.

Work is tracked in the issues the plan's Phasing lists. A fresh session
on this work starts with that plan.

## Latest: the gate's blocking read (2026-11-08, #626)

**v1.162.0.** The gate now reads each scene's own blocking (hands, sides, posture, what is worn, objects, light) beside the checker: two readings unioned, findings with code `BLK` through the checker's classify/fix/accept path. `storyforge check --blocking` runs it over finished prose. Drafting and continuity prompts carry a blocking rule. See history, "The blocking read".

- **Acceptance (gawain, pre-fix book, about $4.55):** two readings flagged the author's example and 13 of 33 logged reader fixes, plus about 20 real slips the readers missed. One reading: 12 of 35, missing the example.
- **Re-recorded E4, E5, E8** (the drafting prompt and the gate's requests changed): all pass. $69.90 spent. E4: 23 scenes; E5: 1.4 mismatches per scene (≤ 2.3), ledger-only 3.3 (≤ 3.9); E8: 32 replayed, `reintroduced_unflagged` 0 (≤ 1), gate unfinished 0. The gate finds more new problems in E8 (`gate_new` 4 → 34, the blocking read added) and halts less (6 → 2); one TRT case reintroduced, flagged.
- **Baseline** refreshed from a full replay at this PR's head (every suite, no recording miss).

## Latest: sync hook for subfolder projects, E8's mislabelled cases, a register check (2026-11-07, #625)

**v1.161.0.** Three fixes in one PR.

- **#612:** `sync --install-hook` writes to the folder `git rev-parse --git-path hooks` names (worktrees, `core.hooksPath`), and one hook serves every project in a repo (storyforge-evals' `projects/<book>/`). sync's own HEAD reads use `HEAD:./<path>`, so a subfolder project's committed files no longer look absent from HEAD.
- **#615:** `storyforge score --register` (free): archaic word/syntax/idiom patterns and dialogue that echoes the source passage, with exemptions declared in the voice guide. Adaptations' drafting, revision and voice prompts carry a re-voicing rule; revision prompts list the check's findings.
- **#614: E8's mislabelled cases.**
  - **#614's diagnosis (2026-11-07, free: read from the recorded checker requests).** None of the four is a recall miss the checker should be changed to catch. In each one, the book the replay runs on (the pre-pass tree) doesn't contradict the replayed sentence. The judge checks against the case's labels, not against that book.
    - **governor-016** (WLD): the story so far holds terrace-row, the scene just before. In this tree it puts the stone-cutters on Block Fourteen twice ("the section on Block Fourteen. Stone-cutters had resumed at seven"; "Block Fourteen's stone-cutters working on schedule"), next to Block Fifteen's foundations. The redraft agrees with it. The case is medium confidence ("two blocks under construction is not impossible").
    - **thornwall-026** (TRT): the checker searched "Greenhollow" both readings and got all 20 passages. thessan-at-verath (earlier) says the Warden's "signature on the transfer papers steady. He'd thanked her for her service"; thessan-rides (the target scene itself, before the pass) has him "signed every form"; thessan-vigil (later) says "I watched Greenhollow's Warden sign the papers and thank me for my service." The redraft says the same. corvins-dispatch's "would not leave his post" isn't in this tree. crowded-chamber's "killed four people" doesn't rule out signing papers.
    - **shared-dark-037** (KNO): in fells-point the two have adjoining motel rooms with a connecting door. In call, Rook lies "by the connecting door". Nothing in the book puts Maren away that night. "I was on the bed in the other room with the door open" fits the book, so leaving it out is the prompt's "when in doubt, leave it out".
    - **shared-dark-030** (PHY): property, the scene just before (in the story so far), has "the insulated gloves she'd bought in Duluth". The redraft has "the stiff leather of her gloves" and drops the case's "Portland" and "useless". Insulated gloves can be leather, and Portland leather is her jacket (iron-cold). At most a borderline inference.
  - **Today's replay** (main at v1.160.0, current E8 cassette, $0) gives `reintroduced_unflagged` 2, the same as `baseline.json`: governor-016 and thornwall-026. Those are the two cases where the pre-pass book states the sentence itself. Neither shared-dark case is reintroduced in this recording.
  - **So the checker is unchanged.** Ben chose (2026-11-07) to exclude the mislabelled cases rather than change the judge. An audit of every replayed case against its pre-pass tree (a 4-gram search of each contradicted quote across that tree's scenes and reference files, read by hand) found three whose error the pre-pass book already carries: governor-016 and thornwall-026 (above), and thornwall-030, whose pre-pass ivra-seals-archive already says "over nine years" (48a7d28 only changed a colon to a period). They are in `e8.EXCLUDED_CASES` with why. The other hits were legitimate: lantern-folk-015's brief carries Tallow's lines but the error is Leo hearing them; shared-dark-035's other hits are Rook at the foot of a bed elsewhere; thornwall-020's pre-pass sentence lacks the case's "Ten days".
  - **Replay with the exclusions** ($0, no recording miss): 28 replayed, `reintroduced_unflagged` 0. **`MAX_UNFLAGGED` is now 1**: one miss of margin for which-cases-reintroduce noise, and two real misses fail the gate (it passes while unflagged ≤ the ceiling). Re-check the excluded cases if E1 relabels them.
- **Baseline** refreshed from a full replay at this PR's head.

## Latest: reading level in score; key decisions in revision prompts (2026-11-07, #616)

**v1.157.0.** Two gaps the Telemachy pilot exposed (storyforge-evals F-170), fixed before its revision step.
- **Reading level** (`readability`): Flesch-Kincaid grade per scene, its narration, and pooled. It is a measure, not a principle, and appears in every scoring cycle's `readability.csv` and in `score --readability` (free). `project.reading_level` gives the target.
  - It reads lower than online calculators (*Gatsby* 5.9 here, about 7 there) but is consistent. The pilot reads 3.5 (narration 3.9) against 5-7.
- **Key decisions in every revision prompt,** prose and graphic novel. Drafting has carried them since #596; the passes didn't, so a pass could undo a decided reading level without seeing it.
- **Evals:** only E8 missed. Re-recorded with `--mode auto` for **$9.90** (368 of 473 calls replayed).
  - Reintroduced 4 -> 2, both passed by the gate (ceiling 4); reintroduction rate 0.129 -> 0.065.
  - One run. #614 says the ceiling returns to 3 when the checker improves; this run is under 3, but one run isn't the checker improving, so the ceiling stays 4. (Superseded: lowered to 1 in v1.161.0 after #614's audit; see Latest.)
- **Baseline refreshed** from a full replay (12 suites, all PASS).
- **Filed from the pilot's scoring:**
  - #617: source fidelity's drift counts moved material and connective staging. 80 drift rows, of which 2 were real.
  - #618: one malformed reply leaves a paid cycle incomplete, with no retry and no way to fill in the missing part.

## Latest: speaker labels in briefs; five suites re-recorded (2026-11-06, #513/#613)

**v1.156.0.** #513 (deferred until the drafting or extraction prompts next changed; it should have ridden #601's re-record and didn't, so this is a second one). Every prompt that writes a brief's scripted lines asks for `Name: "line"` (`speaker_labels.LABEL_RULE`); rewrites keep labels and never guess (`LABEL_KEEP`, with the cast); drafting and revision read them and never print the label (`LABEL_READING`). The gate reads labels on unquoted lines, after "and"/"then", of any length, and reports a label naming no one in characters.csv. Graphic-novel briefs get no labels. Bundled: the calendar note's wording (drafting, revision, checker) and extract 3b's summary line; census pronouns from the prose (hone never guesses them from a name).

- **Evals** (re-recorded with `--mode auto`, **$81.25**: e2-carol-checker $5.86, E3 $1.57, E4 $22.62, E5 $3.58, E8 $47.63; plus ≤ $11 for the checker A/B below):
  - **e2-carol-checker** rose: PHY recall 0.67 → 0.83, TRT 0.5 → 0.67, precision 0.77 → 0.84; floors moved up with it.
  - **E3** recall 0.92 (≥ 0.85). **E5** 1.3 per scene; ledger-only 3.8 (ceiling 3.9).
  - **E8** reintroduced 4 (5 before), but the gate passed all 4 (governor-016, shared-dark-030, shared-dark-037, thornwall-026) over the ceiling of 3. Three governor redrafts were refused by the model ("cyber"; the cassette strips the fallback) and not replayed, so 31 replayed (35 before). **A/B:** each of the four scenes' recorded checker requests sent live 3× with the old calendar wording and 3× with the new: caught 0/12 and 0/12, so the wording didn't cause it; these are checker misses on this run's redrafts (governor-016 is the known stone-cutters inference miss). **Ben raised `MAX_UNFLAGGED` to 4 (2026-11-06)**; the misses are #614.
  - #614's diagnosis and the ceiling's change: see "Latest: E8's mislabelled cases" (v1.161.0).
- **Baseline refreshed** from a full replay at this commit.

## Latest: key decisions reach drafting; E4, E5 and E8 re-recorded (2026-11-06, #596/#601)

**v1.155.0.** #601 put `reference/key-decisions.md` in the drafting prompt (the Telemachy pilot drafted at grade 2.5 against a decided 5–7 because no drafting prompt read it), added a `voice` stage to `status` before drafting, and kept template reference docs out of every prompt. With it: #598/#602 (one re-extraction when an extractor misquote is all that stops the gate) and #599/#604 (unique ledger ids; a write never leaves an unreadable ledger; a reworded re-read is kept with a NOTE, not silently dropped).

- **Evals** (re-recorded with `--mode auto`, **$71.13**: E4 $21.82, E5 $3.57, E8 $45.74; every gate passes). The drafting prompt changed, so most downstream calls are new. Against the old baseline:
  - **E4:** contradictions in passed scenes 6 → 3, CP10k passed 3.06 → 1.62, gate missed 6 → 2 (it already replayed 2 on main before this change; the baseline was stale), gate catch rate 0.14 → 0.33, false alarms 2 → 3.
  - **E5:** rewrite mismatches 3.7 → 1.1 per scene (PHY 32 → 8); ledger-only redraft 3.3 per scene, under its 3.9 ceiling.
  - **E8:** reintroduced 7 → 5 (reintroduction rate 0.21 → 0.14), 1 passed by the gate (ceiling 3), `gate_unfinished` 0.
  - One run each, so read these as likely, not measured, improvements (E6's spread predates the gate changes).
- **`evals/baseline.json` refreshed** from a full replay at this commit (12 suites, all PASS). E6's runs 2 and 3 were not re-recorded and now miss on the drafting prompt, as before.
- **#280/#610 (v1.155.4):** illustration markers no longer reach analysis or prompts, so The Lantern Folk's timeline-cue and phase-4 requests changed: e2-corpus-drift and recheck-set re-recorded (**$2.26**). Drift unchanged (flags 6, precision 0.33); recheck-set captured 30 → 29, recall 0.933 → 0.931 (floor 0.9). Baseline refreshed again.

## Latest: one cost budget per run, and `check --pending --keep-going` (2026-11-03, #503)

**v1.134.0.** The three problems #499's review left, and a way to clear many stale scenes in one decision; then the 5-agent review's fixes.

- **`STORYFORGE_COST_THRESHOLD` that isn't a number** is an ERROR naming it, exit 1, before anything is spent (`costs.cost_threshold`, `exit_if_bad_threshold`); it crashed with a traceback, in revise after the passes were paid for.
- **A failed commit** stops `write` and `revise`, exit 1 (`git.commit_or_raise`, git's reason in the message): the next commit would have swept the files in under its own message. `commit_and_push` now logs git's reason and unstages what it staged. Write lists the scene as written but not committed (commit by hand, don't redraft) and skips the drift check and review phase; batch mode, already paid for, writes the rest uncommitted and retries no refusal.
- **The threshold is one budget for a run** (`costs.RunBudget`): write, check and revise are metered (worker threads included; CLI drafts and passes charged at their forecast), every run is forecast up front (revise's passes and check by name now too), write and check stop before a scene once actual spend would pass it, and the re-checks get only what the run's spend and the work it still owes leave. Before, write's re-checks got the whole threshold again after drafting. `--polish --loop` and `--naturalness` were forecast too at v1.136.1 (#510: naturalness's brief fixes before the branch, a dry run spends nothing; the loop for up to `--max-loops` iterations, stopping before an iteration that would go over).
- **`storyforge check --pending --keep-going`** checks every waiting scene in reading order without stopping at a failure, then lists every one that didn't pass with its findings and the exact `check --accept a,b,c`. Results after a failure are provisional (checked without that scene's current facts). Under the same one budget: forecast first, stop with exit 1 when the run's spend would go over.

**Next:** unchanged from #491's list below (pilot a rewrite on thornwall or meridian-line first). When the re-check over many scenes comes up (deferred there), it can run as `check --pending --keep-going`, with `--accept` between runs.

## Carried states, stale states and the gate's spend (2026-11-03, #491)

**v1.130.2.** Three fixes from the evals' Quintus VIII round trip (storyforge-evals F-149 to F-151).

- **F-151, the gate's spend:** every Messages reply is metered (`api.metered()`), and the gate logs its calls as `gate` rows and its fixes as `gate-fix` in the cost ledger. The write forecast now includes the gate (`RECHECK_COST_PER_SCENE` per gated scene) but still leaves out fix rounds and re-checks.
- **F-149, carried states:** a state in both `physical_state_in` and `physical_state_out` is continuity: off the must-show checklist and not a promise to the checker. Active Physical States says keep them true and bring one on the page only where the scene uses it. E4's judge no longer counts carried states as broken promises.
- **F-150, stale states:** where the brief has a character do what a carried state rules out, the brief wins; the draft doesn't invent around it, and the checker doesn't call it a contradiction.
- **Evals** (re-recorded, $67.66: E4 $21.62, E5 $3.15, E8 $42.88): E4 contradictions in passed scenes 6 → 4, CP10k passed 3.06 → 2.08. E5's rewrite 1.2 → 0.7 per scene (PHY 8 → 3). E8 reintroduced 7 → 4, 2 passed by the gate (ceiling 3). **E5's ledger-only redraft rose 3.2 → 3.9, over its 3.7 ceiling:** all 39 mismatches are staging the plan never specifies (which hand, which tool, breath counts), none a carried state. Ben accepted it (2026-11-03), and `LEDGER_ONLY_PER_SCENE` is now 3.9.

## Pronouns for every character (2026-11-02, #493)

**v1.130.0.** Wrong gender is one of the commonest errors the gate catches (E8: the dead girl turned into a boy, Sarel Davan made a woman; the fix's He → She with "him" left). The drafting prompt has read characters.csv's `pronouns` since v1.97.0, but no book had the column.

- **Every one of Ben's eight books has it** (the seven prose books plus ashes, the graphic novel: governor, lantern-folk, meridian-line, shared-dark, slipform, thornwall, understory, ashes; 197 characters, merged in each book's repo): he or she for every character, judged from the prose and the character bible (Ben, 2026-11-02: every one he or she; Oren in understory is "he" by Ben's choice, though the bible and prose have them as nonbinary). The judgement calls are in `docs/plans/2026-11-02-pronoun-calls.md`. Found on the way: thornwall's `courtyard-after` gives Lieutenant Marren "his report" (she everywhere else); shared-dark's `diner-on-grand` has Judge Alderman as "she" once and "he" once.
- **The drafting prompt gives the pronouns even when the ledger is empty** (a book whose ledger isn't built yet got none: `_established_facts_block` returned before reading characters.csv).
- **`validate` checks them, and the prompt the same way** (`schema.pronoun_key`): a value that isn't he, she, they or it, or a slash form of that pronoun's own forms (she/her; not she/him), blocks in validate (and so in elaborate's and extract's validation) and is left out of the prompt with a WARNING; no column, or a character with none, is advisory (and a drafting WARNING). The shared CSV readers now drop a byte-order mark, which had turned the id column into `\ufeffid` (the 5-agent review: validate reported clean, the prompt dropped every pronoun). The new-book template has the column.
- Not done: extract and elaborate don't write `pronouns` yet (their prompts would change, and the E3/elaborate recordings with them), so a new book's author fills the column (the template has it empty; validate's advisory names the allowed values). No prompt change for the eval books (no column at their pinned commits): every suite replays.

### The books' readiness for a rewrite (2026-11-02, #494)

Checked overnight, read-only (`docs/plans/2026-11-02-book-readiness.md`): every book needs `cleanup` to move its acts out of `part` (validate blocks), slipform, thornwall and understory have scenes sharing a seq, understory's `kavi-recipe` has no intent or brief row, and six books' ledgers hold registry facts only (no phase 4). **shared-dark's briefs still carry the ac569274 corruption: about 100 names the book never mentions, in 43 scenes across all five parts** (many from *Chicago P.D.*), so a rewrite would write them in. `hone --diagnose` (and an outcomes-only or strict hone run) needed an API key though it calls no model; a dry run without one crashed with a traceback (fixed in v1.130.1).

**Next, in order:** merge #491 (Ben checks it); pilot a rewrite on **thornwall or meridian-line** (clean briefs), not shared-dark; repair shared-dark's briefs (re-extract from the prose) before rewriting it; decide the shared seqs and add `kavi-recipe`'s rows; then each book: cleanup, extract phase 4, rewrite. The re-check over many scenes, the low-confidence halt and #351 can wait (see below).

## The live re-check, and `check --accept` (2026-11-02, #492)

**v1.129.0.** The live `write --force` test, on a scratch clone of shared-dark after its extract phase 4 (shared-dark #89: 1,249 commitments over 102 scenes, $10.46; its ledger migration was already on main, #88). `write pasta-and-wine --force` (scene 50 of 102), priced from the run's response logs (the cost ledger had only the draft: the gate's calls skip it, F-151, fixed in #491):

| | cost |
|---|---|
| the rewrite (887 words, Opus) | $0.83 |
| the gate on it (extraction, persistence, two readings; cache cold, 142k tokens written) | $0.93 |
| the re-check of `condiments` (cache warm from the gate: 483k read, 19k written) | **$0.30** (forecast $0.95) |
| the same re-check later from `check --pending` (cache cold) | $0.75 |

**What it showed:**
- **The re-check set is most of the rest of the book.** The rewrite changed 10 facts; `ledger.dependents`' subject overlap lists every later scene sharing a subject, and a main character is in almost all of them: **51 of the 52 later scenes**, forecast $48.45. Every mid-book scene measured lists 40–60 (worst case, all its facts changed). Over-including is by design (#473: a missed scene is a silent hole), so a rewrite of a mid-book scene costs about $15–50 in re-checks if all of them run, at $0.30 warm to $0.75 cold each.
- **It stopped at the first scene on an error already in the book:** `condiments` (day 44) remembers the Grand Avenue diner the calendar puts on day 68. A re-check gates with no baseline (#480's review), so nothing in it is inherited. **Ben's decision (2026-11-02): keep it so. A stop is the author's to fix or accept.** With E8's ~10 inherited errors per run, most re-checks of an existing book will stop on such an error.
- **There was no way to accept one,** so the book was stuck until the prose or the calendar changed.

**What changed: `storyforge check --accept SCENES`** (no model call). Every failing gate run records its verified contradictions in `working/gate-blocked.csv` (a commit clears them); `--accept` moves them to `working/gate-reported.csv` as `accepted`, so later gate runs report them instead of stopping, and puts a `recheck-failed` scene back to `recheck`; `check --pending` carries on. Accepted rows survive the per-scene replacement (the checker's findings vary by run) and go when their quote leaves the prose. Only contradictions can be accepted. Stop messages and the forge skill name it. No prompt change; every suite replays.

**Not measured yet:** the re-check over many scenes (the loop that accepts and re-runs was stopped to merge this first). `RECHECK_COST_PER_SCENE` stays $0.95: one warm re-check at $0.30 and one cold at $0.75 don't move it.

- **Spend:** $13.21 (phase 4 on shared-dark $10.46, the scratch phase 4 started there by mistake $0.93, the write test $2.06, the cold re-check $0.75), plus the E8 re-record for #486's revision calendar already counted there.

**Next, in order:** the re-check over the 51 scenes on scratch with `--accept` (its cost per scene, cold and warm, and how many stop on errors already in the book); then the low-confidence halt; `characters.csv` `pronouns`. #351 (the timeline solver) matters more now that the writer, revise and the checker all take `timeline_day` as fact.

## Every eval suite replays green (2026-11-02, #488)

**v1.128.0.** Seven of twelve suites failed or errored on main. None was a regression the work caused; each now passes for a recorded reason:

- **E9** (two L5 floor failures on *Carol*): a scene with `time_mode=frame` needs no `time_of_day`, `duration` or on-stage POV (its narrator has no body or clock); `location` and `timeline_day` are still required. The five other scenes missing `time_of_day` were not an extraction gap: Dickens gives none (the two school visits, Belle's parting, the shrouded corpse, the gravestone). `time_of_day` gains **`unstated`**, "checked: the text gives none", which L5 accepts and a blank (not filled in) doesn't. The calendar lines, the timeline description and assignment prompt, and story-power's scene map show it as none (`schema.stated_time`), so no recorded suite's prompt changed; a prompt that pastes scenes.csv rows whole shows the word. Extract phase 1, enrich and elaborate's gap-fill offer `unstated` (phase 1 in place of `unknown`); no suite runs them, so unmeasured. validate's completeness check exempts a frame scene as L5 does (`elaborate.CLOCKLESS_MODES`), so gap-fill never invents its time, and `enrich --force` keeps `unstated` rather than replace it with a keyword guess. #488's related finding (the Present Ghost's lines given to Yet to Come) was already fixed by #440's speech sampler (v1.126.1): `on_stage` is right (the Phantom appears in the scene's last sentence) and today's sampler gives no ghost a line.
- **recheck-set** errored on a missing recording: it selects 32 cases now against the 27 it was recorded with. `--mode auto` recorded the 23 missing calls ($0.81): recall 0.93, end to end 0.875.
- **The four E2 suites** gated on the plan's targets (recall 0.9 per code, precision 0.8), which no detector has met, so they failed every run. As E7 in v1.123.0, each gated value must now **equal** its replayed value (`e2.FLOORS`): a loss fails, and a gain fails until the floor is raised in the same commit; the targets are notes. Each suite also gates its distinct flag count, so a detector that goes silent fails (e2-carol's recall and precision floors are all 0: the drift check finds none of Carol's cases). A code with no cases (REL in the corpus suites) is not gated, and one whose cases vanish fails. **A checker prompt change now re-records e2-carol-checker and moves its floors in the same commit.**
- **E8**: `MAX_UNFLAGGED` 2 → 3, the v1.127.0 recording Ben accepted (2026-11-02).

- **The 5-agent review** found the frame exemption and `unstated` known only to L5 and extraction (validate, gap-fill and enrich disagreed), an invisible exemption, gates on codes with no cases and a suite that couldn't fail. All fixed before merge.

**Spend:** $0.81.

## The calendar in the drafting and revision prompts (2026-11-01/02)

**v1.127.0.** The first of the smaller items. Since #478 the checker sees each scene's `timeline_day` / `time_of_day` and stops on an elapsed time that breaks them; the writer didn't, so it guessed spans the gate then had to catch (E4: 5 TIM contradictions in the drafts). #478's motivating case, thornwall-020's "ten days", came from a `revision-plan` pass, so revise's prose passes get it too (Ben, 2026-11-02).

**What changed:** `build_scene_prompt_from_briefs` (write, revise's redrafts, E4, E5, E8) has a "The Calendar" section after the Established Facts, at every coaching level: every live scene with a day or a time of day, `{id}: {when}` in reading order, earlier and later, this scene marked, and the scenes with no day named. The lines are `prompts.calendar_lines` (over `live_order`, `scene_when`, `is_dated`), which `checker.Book` now uses too, so the writer and the checker read the same lines. A `timeline_day` that isn't a whole number, an unknown `time_mode`, or a scene whose row isn't found under its id is logged as a WARNING. Elapsed times must fit it; where the brief doesn't need a span, none is named (a vaguer phrase beats a number that breaks the calendar). Left out when no scene has a `timeline_day`, as the checker's note is.

**Revise's prose passes** (`revision.build_revision_prompt`: every plan, polish and naturalness pass goes through `revision build-prompt`) carry the same lines with the pass's scenes marked `<- in this pass` (`prompts.revision_calendar_block`), after the intent beats: a span is added or changed only where the pass needs to, and made to fit. build-prompt's stdout is the prompt, so the calendar's WARNINGs go to stderr and `cmd_revise._log_prompt_warnings` logs them. Graphic-novel revision (`prompts_gn`) has its own prompt and no calendar.

| | main (v1.125.0) | the calendar |
|---|---|---|
| E4 TIM contradictions the judge found, every drafted scene | 5 | **2** (one is `plan`'s brief-scripted "Saturday night", a plan conflict in both) |
| E4 contradictions / CP10k, every drafted scene | 7 / 3.09 | **4 / 1.75** (E6 range on one-reading code: 3.62–4.00) |
| E4 CP10k in the gate's passed scenes | 1.72 | 1.63 (E6 range on one-reading code: 1.70–4.13) |
| E4 gate caught / missed / false alarm | 3 / 3 / 2 | 1 / 3 / 3 (fewer errors to catch) |
| E5 mismatches per scene | 1.2 | 1.2 |
| E8 reintroduced (TIM) | 3 (0) | 3 (0) |
| E8 passed by the gate (`reintroduced_unflagged`, ≤ 2) | 1 | **3: gate fails** |
| E8 errors per 10k words | 0.84 | 0.83 |
| E8 with the revision calendar too: reintroduced / passed by the gate / errors per 10k | | 3 / 3 / 0.82 (the same three, replayed; `revision-plan` 0 of 7, thornwall-020 consistent) |
| E8 clean replays the gate failed | 5 | 6, then 8 with the revision calendar |

**How to read it:** the calendar does what it was for. E4's day-arithmetic errors fell from 5 to 2 before the gate, and every-drafted-scene CP10k, E4's steadier number (range 0.38), is below every earlier run. **E8's gate fails** (3 > 2), on errors that aren't time: governor-016 (WLD, stone-cutters on Block Fourteen; reintroduced in all three E6 runs and a known checker inference miss since #478), thornwall-025 (TRT, the Holds' names; 2 of 3 E6 runs), and lantern-folk-020 (TRT, old Tallow at the south root; consistent in all three E6 runs, so new here). All three are `redraft-from-brief`, so they were redrafted with the new prompt, but none is a calendar fact; this reads as which-cases-reintroduce noise (the unflagged count's spread is unmeasured), not something the calendar caused. **Ben accepted it (2026-11-02)** and merged; the unflagged count's spread is still unmeasured. The revision calendar's re-record changed none of it: its 7 `revision-plan` replays reintroduced nothing, as before (thornwall-020 has been consistent since #478 gave the checker the calendar), so it shows no measured gain on E8, only the same instruction where the writer revises.

- **The 5-agent review** found the scene being drafted, with a time of day and no day, told "this scene is evening" where the checker says it has no day; the calendar filter copied rather than shared; a one-way parity test; and unreadable calendar data passed silently. All fixed. The fixes change prompts only for books with undated scenes, so E4, E5 and E8 replay without re-recording. The header said "Each dated scene's day" although time-only scenes are listed too. **Done in v1.156.0 (#513's PR):** the drafting, revision and checker calendars now say each scene with a day or a time of day, riding #513's re-record.
- **Spend:** $78.33 (`--mode auto`: E4 $19.98, E5 $3.23, E8 $44.65, then E8 $10.47 for the revision calendar).

**#351 matters more now.** The writer, revise and the checker all take `timeline_day` as fact. For a book whose author planned the days that's right; for an extracted book the days come from the timeline pass, which #351 shows counts badly (a prom in January, 40–150 days of drift), and a wrong calendar now pulls the prose toward it. #351 (the model labels time, code solves the days) stays a separate rethink item; the days are read in one place (`scene_when` / `calendar_lines`), so it needs no change here when it lands. Weigh this when choosing it.

**Next, in order:** a live `write --force` on a mid-book scene of a shared-dark copy for the re-check's real cost (two readings); the low-confidence halt; `characters.csv` `pronouns`.

## E4 over three runs, and two checker readings (2026-11-01)

**v1.125.0.** Ben's next two items: E4 over 2–3 runs, and the checker's run-to-run variance.

**E4's spread.** E6's E4 runs 2 and 3 are re-recorded on #482's gate (d3536986, one checker reading; $28.71), beside run 1, #482's own recording. `evals/consistency.py --suite e4-generation` replays them and merges E4 into `evals/e6/spread.json` (`git_sha` is now per suite). Across the three runs:

| E4, same code | run 1 | run 2 | run 3 | range |
|---|---|---|---|---|
| CP10k in the gate's passed scenes | 2.17 | 1.70 | 4.13 | 2.44 |
| CP10k, every drafted scene | 3.62 | 4.00 | 4.00 | 0.38 |
| gate caught / missed / false alarm | 2 / 4 / 2 | 4 / 3 / 1 | 1 / 6 / 2 | 3 / 3 / 1 |
| fixed / still failing after the fixes | 10 / 4 | 8 / 5 | 8 / 3 | 2 / 2 |
| scenes to the first gate failure | 9 | 9 | 11 | 2 |

**Every E4 claim from #480 and #482 is within noise** (the claims are in `consistency.CLAIMS`; the older one, CP10k 18.2 → 16.1 at v1.84.2, is retired: E4's spread is now of different code, on a different scale): CP10k in passed scenes 3.42 → 2.09 (#480) and 2.09 → 2.17 (#482) against a range of 2.44; gate missed, fixed and still failing by 1 against ranges of 2–3. A single E4 run can show only a change of more than about 2.4 in CP10k in passed scenes; CP10k over every drafted scene is steadier (0.38).

**The checker's variance is mostly missed recall.** Of the findings still blocking scenes after the fixes in E8, 6 of 14 (one fix) and 4 of 7 (two fixes) quoted prose the first check had already read and passed: the re-check found something the first check missed, and the fix could no longer reach it. A probe ($13.86, scratch) read each of E8's 28 gated scenes a second time: 33 of the first reading's 41 findings recurred in the second, which made 48 (the second missed about a fifth of the first's, the first about a third of the second's; matched on the scene's words), and the two agreed on pass or fail in 26 of 28. The second alone found real errors: Sarel Davan made a woman (governor-023), the dead girl's shoes made a boy's (governor-025), the old woman renamed Devra Erdel (governor-026), and shared-dark-040's "eleven nights", the error the gate had passed in #480 and #482. No false alarm stood out among what one reading found and the other didn't.

**What changed:** the gate reads each scene twice (`checker.GATE_READINGS`, `check_scene(readings=)`) and blocks on the union (`merge_readings`: findings are compared only across readings; one both made, same code and source with both quotes overlapping by 4+ words, is kept once, with the longer scene quote; a dispute either reports is a finding; each finding names its reading, and the report tags one past the first). The readings run one after the other, so the second reads the bibles and story so far from the first's cache. A reading that fails fails the check. Everything through the gate takes two (write, revise, `check`, re-checks, whose forecast `RECHECK_COST_PER_SCENE` is now $0.95); only E2-carol-checker, which calls the checker directly, takes one. The 5-agent review found the first merge lost problems (two in one sentence collapsed, even within one reading; a dispute a reading ruled on came out cleared; an empty promised item matched any); fixed before merge. The stricter merge keeps findings the first one dropped, so the fix prompts changed and E4 and E8 were re-recorded; the table is that final recording, the first two-reading recording in brackets.

| | one reading (#482) | two readings, final [first recording] |
|---|---|---|
| E8 reintroduced / passed by the gate | 5 / 2 | 3 / 1 [3 / 0] (shared-dark-040 and thornwall-025, the two #482 passed, came out consistent, so not the gate's doing; thornwall-026 now converges after two fixes and passes, and its case error, "Greenhollow's Warden had shaken her hand", was never raised by any reading) |
| E8 errors per 10k words | 1.39 | 0.84 [0.84] (E6 range on older code: 1.22) |
| E8 gated scenes: passed first time / after the fixes / still failing (of 28) | 8 / 13 / 7 | 6 / 15 / 7 [6 / 14 / 8] |
| E8 clean replays the gate failed | 4 | 5 [5] |
| E8 findings still blocking that the first check had passed (findings quoting a scene line; plan conflicts and promises not counted) | 4 | 3 [3] |
| E4 CP10k in the gate's passed scenes | 2.17 / 1.70 / 4.13 | 1.72 [0.58] |
| E4 gate caught / missed / false alarm | 2–4 / 3–6 / 1–2 | 3 / 3 / 2 [3 / 1 / 2] |
| E4 fixed / still failing | 8–10 / 3–5 | 9 / 5 [10 / 5] |
| E4 CP10k, every drafted scene | 3.62 / 4.00 / 4.00 | 3.09 [2.25] |

**How to read it:** two readings make the gate stricter, not more convergent, and **no gain in errors committed is measured.** The gate fails more scenes the first time, leaves about as many stopped after the fixes, and a re-check still finds things neither first reading did (3 in E8). The two E4 recordings with two readings read 0.58 and 1.72 on CP10k in passed scenes, against 1.70–4.13 with one: the 0.58 was noise (its drafts were cleaner before the gate too, CP10k over every drafted scene 2.25 against 3.62–4.00), and the 1.72 sits at the bottom of the one-reading range. What the probe shows is per finding: a second reading catches real errors a first passes. Whether that moves E4's numbers needs E4 with two readings over 2–3 runs (about $30); until then the second reading is a cost (below) for recall that E8 and E4 can't yet see.

- **Cost:** a second reading was about $0.35 a check in E8 (56 for $19.69), most of it cache writes ($14.62): reading 1 mostly replayed from the recordings, so the cache was cold. Live, the second reading reads the prefix reading 1 wrote, so it should cost less; a live `write` will measure it. Roughly +$0.35 per gated scene that passes first time and +$0.70 for one fixed once, at most. Spend: $104.35 (E4 runs 2–3 $28.71, the probe $13.86, E8 $25.59, E4 $15.49, and after the review E4 $18.19, E8 $2.50), plus a few calls of a first E4 start stopped after seconds when a `git stash` restored the old run-2/3 recordings under it.

**Merged as #483. Next, in order (Ben, 2026-11-01):** E4 with two readings over more runs was considered and dropped: a gain of about one caught error per run is inside E4's noise, so it wouldn't decide anything. The second reading stays on for the per-finding recall the probe showed (`GATE_READINGS = 1` turns it off if live cost or strictness argues otherwise). If it needs measuring, E2-carol-checker with two readings (labeled cases, about $6) would show the recall directly. Then: the calendar in the drafting prompt; a live `write --force` on a mid-book scene of a shared-dark copy for the re-check's real cost (now with two readings); the low-confidence halt; `characters.csv` `pronouns`.

## A second fix round (2026-11-01)

**v1.124.0.** #480 left 8 E8 clean replays the gate failed, each ending with new errors after the gate's one fix. A free replay of E8 recording each gated scene's first and last verdicts showed why: of 28 gated scenes, 8 passed first time, 10 after the fix, and 10 still failed (the 8, plus 2 reintroductions the gate flagged). Most of the 10 had a fix that half-addressed its finding: He → She with "him" left (thornwall-026), "eight days" → "five", still off the calendar (governor-016), "four winters" → "two", still wrong (thornwall-029).

**What changed** (details: `gate`'s row in `docs/agent-reference.md`):
- `gate.gate_and_fix` fixes and re-gates while the scene fails, at most `FIX_ROUNDS` (2) times. The second fix is sent the first's problems and its edits (`FixRound`, `build_fix_prompt(earlier=)`): keep what an earlier edit fixed; where it put in a value that is still wrong, take the book's value or remove the detail instead of guessing again; where it changed only part of something, change the rest.
- **A later round never leaves things worse** (the review): its fix is discarded, keeping the round before it, when it fails (`GateError`), puts back words an earlier fix removed (checked before its gate run, since a lucky pass would commit the first error), or leaves more blocking problems. Each discard is in `GatedScene.notes`, which write logs and names in the pending reason.
- write logs each round (problems sent, edits), and its pending reason says "after 2 fixes", or that what's left is plan conflicts (the author's).

| | before (#480, one fix) | two fixes |
|---|---|---|
| E8 clean replays the gate failed | 8 | **4** |
| E8 gated scenes failing after the fixes (of 28) | 10 | 7 (one, governor-026, kept its first fix: the second left 2 problems, not 1) |
| E8 reintroduced / passed by the gate (≤ 2) | 4 / 2 | 5 / 2 (the same two: shared-dark-040, thornwall-025) |
| E8 errors per 10k words | 1.11 | 1.39 |
| E4 scenes to the first gate failure | 9 | 9 |
| E4 scenes still failing after the fixes (of 23) | 3 (9 fixed) | 4 (10 fixed) |
| E4 gate caught / missed / false alarm | 2 / 4 / 1 | 2 / 4 / 2 |
| E4 CP10k passed scenes | 2.09 | 2.17 |

One run each. **What it bought is E8's clean-but-failed count, 8 → 4:** fewer scenes the author has to fix by hand after a clean revision. E8's error density rose (1.11 → 1.39, with one more reintroduction) and E4 is unchanged within its spread (two recordings of one code path read 4.36 and 2.09), so this does not show fewer errors in the book, only fewer scenes left stopped. In E8 the second round passed 3 scenes (governor-013, -018, -024) and finished what the first half-did in others (thornwall-026's remaining pronouns; thornwall-029's "two winters" made "a few winters"; governor-016's other counts). **The 6 still failing after two fixes are mostly stopped by a different finding elsewhere in the scene** that the earlier runs didn't raise (thornwall-029's journal handwriting; thornwall-026's saddlebag): the checker surfaces different things each run, so more rounds chase a moving target. One oscillated (thornwall-024: the second fix put back words near what the first removed, which the calendar contradicts). Hence the cap of 2.

- **Cost:** a second round is one fix and one gate run, only for a scene still failing after the first (10 of 28 in E8). Spend: $18.97 (`--mode auto`: E8 $6.07, E4 $9.70, then E4 $3.20 after the review's fallbacks). The first two commits' messages compared E8's errors per 10k words and E4's scenes to the first failure with the old `evals/baseline.json` (2.05 and 2); against #480's run they are 1.11 → 1.39 and 9 → 9, as above.

**Next, in order (Ben, 2026-11-01):** E4 over 2–3 runs (its spread swamps every gate change so far); the checker's run-to-run variance (a different finding each run is what now limits the fix); the calendar in the drafting prompt; a live `write --force` on a mid-book scene of a shared-dark copy for the re-check's real cost; the low-confidence halt; `characters.csv` `pronouns`.

## Phase 5, shrunk (2026-11-01)

**v1.123.0.** Phase 5 as Ben shrank it: the export boundary and E7 in CI. The Storygild move stays deferred.

- **E7 in CI.** E7's gate was "zero noise", and the classics have 105 noise flags, so it failed every run and a failure said nothing. Its gates are now the plan's criterion, "E7 false-positive rate stable across releases":
  - noise equals `NOISE_CEILING` (105: 96 false positives, 2 deliberate, 7 extraction errors), both ways, so a change that removes flags lowers the ceiling in the same commit and leaves no slack for new noise; a test pins its highest value, so raising it is a second visible edit;
  - every labeled flag is still raised, exactly once (`missing_labels`, `duplicate_flags`), so flags that vanish (a renamed category, a lost snapshot) fail rather than pass as less noise, and a stale label can't match a later regression;
  - no unreviewed flag, unchanged.

  E7 makes no API calls and needs only the standard library (a test replays it under `python -I -S`), so `.github/workflows/e7-classics.yml` replays it on every pull request and push to main (Python 3.10 and 3.13). It runs with `evals/run.py --notes`, new, which prints each suite's notes, so a failing run names the flag. A new flag from a validator change fails CI as unreviewed until Ben gives it a verdict in `evals/fixtures/e7/<book>/flags.csv`.
- **Bookshelf reads the bundle's dashboard.** Of the bundle, Bookshelf reads only `dashboard_data`, which it already pins at that section's own `schema_version` (Bookshelf's `src/lib/dashboard/schema.ts`, `SUPPORTED_SCHEMA_VERSIONS = [1]`, refused with a 400 otherwise). The bundle's own `schema_version` (1, since #422's `export`) covers the tables, which Bookshelf never receives; a dashboard version bump doesn't bump it. Publish built the dashboard separately from the bundle; it now sends the bundle's (`export.build_bundle(..., strict_dashboard=True)`), so the dashboard Bookshelf reads is the one `storyforge export` writes. The rest of what publish sends (title, author, metadata, the chapter map, prose and images) is still built into the publish manifest from the project's files, so the plan's "Bookshelf reads only the bundle" holds for the book's structured data, not the manuscript. No Bookshelf change was needed: the manifest is unchanged.
- **A silent failure fixed on the way (the review).** An unreadable or non-UTF-8 CSV the dashboard reads gave an empty section (no briefs, and a clean brief-quality report), and publish sent it. It now raises `visualize.DashboardDataError`: the bundle's `dashboard_data` is null with a warning, publish stops, and `storyforge visualize` exits 1. Brief quality that can't be checked does the same in the bundle and in publish (visualize still warns). A ledger error in publish now reads as itself (run `storyforge migrate`), not "fix the CSV".
- **`CLAUDE.md`** is 30 lines (the bug history moved to `docs/history.md` earlier), so the plan's "length down materially" is met.

**Next, in order (Ben, 2026-11-01):** the smaller items: whether the fix should get a second round (8 E8 scenes still end with new errors after one; done in v1.124.0); E4 over 2–3 runs; the calendar in the drafting prompt; a live `write --force` on a mid-book scene of a shared-dark copy for the re-check's real cost; the low-confidence halt; `characters.csv` `pronouns`. The Storygild move waits until the production code slows core changes or someone wants it separately.

## What the gate stops on (2026-11-01, #480)

**v1.122.0.** #478 left "14 clean replays the gate failed" in E8, read as false alarms. They weren't: E8's judge looks only for the case's own error, so a scene the gate failed for anything else counted as clean. Reading the gate's 26 final findings on those 14 (free replays, the pre-pass prose beside them):

- **20 were new, real errors the replay wrote** (the dead child turned from a girl to a boy; Sarel Davan, a male engineer, made a mother; a 73-year-old victim given a living secretary's name; a Duluth gun-drawing moved to Baltimore); 3 more arguable but defensible; none clearly wrong.
- **6 were already in the scene before the pass**, word for word ("Day 12" against the calendar's day 10). In 2 scenes they were the only findings: revise stopped on an error the pass didn't make.
- **The one fix didn't converge** in any of the 14: it cleared the first findings and made new ones (Tam's age seven → nine, Sera Holdt renamed Wenna Marsh, a scripted line changed). In 3, the brief's own scripted line contradicted the book, which no prose edit can fix.

**What changed (Ben, 2026-11-01: items 1–4; the details are `gate`'s row in `docs/agent-reference.md`):**

1. **E8 reports what the gate found** on its gated replays (`e8.gate_counts`): `clean_gate_failed`, `gate_new` (what the fix is sent), `gate_plan_conflicts`, `gate_extraction`, `gate_inherited`, `gate_counts_missing`, and a `[gate: ...]` note per case.
2. **Errors already in the book don't block.** write, revise's redrafts and its prose passes take `gate.snapshot` once per run, before writing, and pass it as `before=`. A verified contradiction is `inherited` when its quote (4+ words, each ellipsis part 3+, in order) was in the scene's snapshot and its established side is unchanged since (that scene's file, or the reference file's bytes; never the ledger), or when `working/gate-reported.csv` already has it. It is reported (`ALREADY IN THE SCENE`), not sent to the fix, and kept in `gate-reported.csv`; the commitments stating it are held back from the ledger. A scene waiting on the gate is no baseline, so a retry can't pass the gate's own error as inherited.
3. **Plan conflicts go to the author:** a contradiction in the brief's own words (quoted spans of the promise fields, unquoted `key_dialogue` items whole; the quote inside a scripted phrase, or a phrase at least half the quote) blocks as `PLAN CONFLICT`, isn't sent to the fix, and a first run with nothing else for the fix isn't fixed or re-gated. Verbatim only: a paraphrased action ("finds the boy's shoes" against a dead girl) isn't one.
4. **The fix prompt:** take the book's value, or drop the detail; never invent a specific; don't rename people or move events; the brief lines the scene has are listed as words to keep.

The 5-agent review found the first version too loose (a retry laundered the gate's own error; short quotes matched; the established side wasn't checked; the contradicted fact was committed; inherited findings were only in the log; a re-check would then fail on them and blame another scene); all fixed before merge, and re-recorded.

| | #478 | 2–3 (E8 auto) | 4 | final, after the review |
|---|---|---|---|---|
| E8 reintroduced | 3 | 3 | 4 | **4** (thornwall-025 back: #478's long-context miss) |
| E8 passed by the gate (≤ 2) | 2 | 2 | 2 | **2** (shared-dark-040; thornwall-025). governor-016 now failed by the gate |
| E8 clean replays the gate failed | 14 | 10 | 8 | **8** |
| E8 gate's last run: new / plan conflict / already in the book | — | 16 / 0 / 8 | 13 / 2 / 8 | 13 / 1 / 8 |
| E4 gate caught / missed / false alarms | 3 / 5 / 2 | — | 3 / 7 / 1 | 2 / 4 / 1 |
| E4 CP10k passed scenes | 3.42 | — | 4.36 | 2.09 |

One run each. E8's clean-but-failed count fell 14 → 8: 14 → 10 from not blocking on inherited errors and not fixing plan conflicts, 10 → 8 from the fix prompt (variance not separated out). The 8 left are real new errors the replay wrote, not false alarms. E4's two recordings of the same code path read 4.36 and 2.09: its run-to-run spread is wider than any change here, so measure it over 2–3 runs before reading it.
- **Spend:** $38.51, all `--mode auto`: E8 $1.71, $7.30 and $1.71; E4 $13.80 and $13.99.

**Next, in order (Ben, 2026-11-01):** Phase 5, shrunk (done in v1.123.0, see Latest: publish sends the bundle's `dashboard_data`, which Bookshelf pins at that section's `schema_version`; E7 in CI with a noise ceiling). The Storygild move is deferred (the plan's Phase 5 says why). Then the smaller items: whether the fix should get a second round (8 E8 scenes still end with new errors after one); E4 over 2–3 runs; the calendar in the drafting prompt; a live `write --force` on a mid-book scene of a shared-dark copy for the re-check's real cost; the low-confidence halt; `characters.csv` `pronouns`.

## The checker's calendar, and E8's gate redefined (2026-11-01, #478)

**v1.121.0.** What was left of E8 after #476 (4 reintroduced, all passed by the gate) was the checker's recall, read case by case from free replays:

| case | what the checker missed | why |
|---|---|---|
| thornwall-020 (TIM) | "Ten days" from Day 5 to the scene's Day 19 | it was never given the calendar (`timeline_day` reached no part of its prompt) |
| thornwall-026 (TRT) | the Greenhollow Warden "shook her hand", against two **later** scenes | later scenes reach it only by search; its re-check searched another Warden's name |
| thornwall-025 (TRT) | the four closed Holds named differently from an earlier scene | missed in the story so far, which it had whole |
| governor-016 (WLD) | stone-cutters on Block Fourteen, where Fifteen is the active site | an inference miss, both facts in front of it |

In all four, E8's pre-pass trees have no phase 4 commitments, so the checker's `query_ledger` found registry facts only (a book written with today's `write` would have the scene facts too).
- **What changed (`checker.py`):** each scene's `timeline_day` and `time_of_day` (`Book.when`) go in the scene list, the checked scene's header and each story-so-far scene's `when` attribute, and the prompt says to check every elapsed time against them; a finding against the calendar names `scenes.csv` and quotes one calendar line (`Book.calendar`, verified). And a "Later scenes too" instruction: one search per name the scene says something specific about, the name alone. The writer's prompt still carries no calendar (a follow-up; it would re-record E4, E5 and E8's drafting).
- **E8's gate, redefined (Ben chose options 1, 2 and 4):** `reintroduced_unflagged ≤ 2` (`MAX_UNFLAGGED`, a judgement set before the re-record's result: E6's three runs reintroduced 6, 10 and 11, 6 cases moving in or out, but they predate the gate, so the unflagged count's own spread is unmeasured). A scene counts as flagged only when the gate checked it and failed it; one the gate couldn't finish counts as unflagged, and a new gate holds `gate_unfinished` at zero; `reintroduced` is reported, no longer gated. A reintroduction the gate fails is listed for the author and revise stops there.

Recorded twice: once as first written, and again after the review's fixes (calendar quotes as the scene list shows them, `time_mode`, the example line, E8's stricter "flagged"). The committed recordings are the second.

| | before (#476) | first version | final (committed) |
|---|---|---|---|
| E8 reintroduced | 4 | 3 | **3** |
| E8 passed by the gate (`reintroduced_unflagged`, ≤ 2) | 4 | 1 | **2** (governor-016; shared-dark-040, "eleven nights") |
| E8 replays the gate failed that the judge found clean (not false alarms: see the section above) | 9 | 14 | 14 |
| E2-carol-checker precision / code-match recall | 0.81 / 0.70 | 0.91 / 0.78 | **0.77 / 0.65**; a second run 0.83 / 0.68 |
| E4 gate caught / missed / false alarms | 1 / 6 / 2 | 3 / 4 / 4 | 3 / 5 / 2 |
| E4 CP10k passed scenes | 3.06 | 3.71 | 3.42 (the drafts are new each run) |

  How to read it: thornwall-020 is consistent in both recordings; thornwall-026 was passed in the first and failed by the gate in the final; which cases reintroduce moves between runs (shared-dark-040 is new). E2-carol-checker's two runs on the final prompt sit at main's level, so the first version's 0.91 / 0.78 was most likely noise; the calendar adds no measured recall on Carol (whose errors are mostly not day arithmetic). The real cost is false alarms: E8's gate fails 14 replays the judge found clean (9 before), each of which stops a revise for the author.
- **Spend:** $86.45: the first version $40.27 (E2-carol-checker $5.71, E4 $14.49, E8 $20.07), the final $40.18 (E2-carol-checker $5.98, E4 $13.62, E8 $20.58), a second E2-carol-checker run $6.00 (not committed). `--mode auto`, so recorded calls replayed. The unused recordings in those cassette folders were left, as earlier re-records left them.

**Next, in order (Ben, 2026-11-01):** the gate's "false alarms" (E8 14; done in #480: mostly real errors, not false alarms). Then Phase 5, shrunk (done in v1.123.0): pin the export bundle's `schema_version` and make Bookshelf read it, and E7 in CI (fix its noise gate first). The Storygild move is deferred until the production code slows core changes or someone wants it separately (the plan's Phase 5 says why). Then the smaller items: the calendar in the drafting prompt; a live `write --force` on a mid-book scene of a shared-dark copy for the re-check's real cost; the low-confidence halt; `characters.csv` `pronouns`; E4 over 2–3 runs.


## Rewrite-from-ledger (2026-10-31 late night, Phase 4 PR 5, #476)

**v1.120.0.** Plan §3.4: rewrites draft from the plan and the binding ledger, the old prose a voice reference only.
- **What changed:** at `full` coaching with briefs, any prose already on disk makes a draft a rewrite (`write` over prose: `--force`, a scene named alone, or a stub of 200 words or fewer; revise's `_redraft_from_briefs` and `_redraft_scenes`): the prose, illustration markers stripped, goes in a "Current Draft (voice reference only)" block: take its voice, nothing else; the brief and the Established Facts (when the ledger has any for the scene) win. The scene's own facts, already in the prompt, read "Already established in this scene ... they hold even though the current draft below is a voice reference only" in a rewrite. A fresh draft's prompt is byte-identical (E4 replays).
- **Fixed on the way:** `_redraft_scenes` (the redraft after revise's upstream brief fix) used the old prompt: no fact columns from the fixed brief, no ledger, and only the previous scene's prose rather than the `prior_prose` set. It now builds the prompt `_redraft_from_briefs` builds (as a rewrite, the earlier prose in the system prompt), and refuses coach/strict coaching (its reply, a guide, was written over the scene) and a project without briefs up front. A scene either redraft loop can't redraft now stops the run, as `write` does; revise checks `drafting.prior_prose` before any brief fix is paid for.
- **E5:** the headline is now the rewrite; the old measure (plan and ledger alone) is `ledger_only.*`. Gates: the rewrite at Phase 2's level (≤ 2.3, the plan's criterion; not like-for-like, since the rewrite sees the original as its voice reference), and `ledger_only` not past 3.7 (its level here), so the voice reference can't hide a ledger that got worse.

| | ledger only (the old E5) | rewrite |
|---|---|---|
| mismatches (per scene) | 37 (3.7), gate ≤ 3.7 | **12 (1.2)**, gate ≤ 2.3 |
| PHY | 32 | 8 |
| sentences verbatim from the original | 3.4% | 3.3% |

  The rewrite keeps facts, it doesn't copy. The verbatim share is a one-off measure, not part of the suite: each redraft replayed from the recordings, split into sentences of 6+ words, the share found word for word in the original. The first recording (before the review's prompt wording) gave 13 mismatches, 4.9% verbatim.
- **E8** (redraft families re-recorded twice: $28.96 for the first version, $26.82 after the review's prompt wording): reintroduced **4** (6 after #475; the first recording here had 6 too), **all 4 passed by the gate** (`reintroduced_unflagged` 4). By family: `redraft-from-brief` 3, `revision-plan` 1, `naturalness-upstream` 0. One run each: within E8's run-to-run spread (E6), so read 6 → 4 as a likely improvement, not a measured one.
  - The 4: governor-016 (WLD, Block Fourteen), thornwall-025 (TRT, the supply records), thornwall-026 (TRT, the Greenhollow Warden), all `redraft-from-brief`; thornwall-020 (TIM, "a week" against Day 5 → Day 19, `revision-plan`). governor-018/-024/-026 (Tam Erdel's age) are no longer reintroduced in this recording.
- **Spend re-recording** (calls already recorded replay free; a full live run of E5 is about $4.1, of E8 about $41): E5 $1.94 + $1.64 after the review, E8 $28.96 + $26.82 after the review.

**Next, in order (Ben, 2026-10-31: E8 first, then plan the Storygild split):** **E8 to zero**, Phase 4's open criterion: read the 4 cases' gate logs (does the checker search the established scene; would phase 4 commitments on the pre-pass tree catch them), then decide what to change (the checker, or E8's trees getting commitments). Then a design note for Phase 5's Storygild split (plan only). Then the smaller items: a live `write --force` on a mid-book scene of a shared-dark copy for the re-check's real cost; the low-confidence halt; `characters.csv` `pronouns`; E4 over 2–3 runs.


## Every prose pass through the gate (2026-10-31 late night, Phase 4 PR 4)

**v1.119.0.** Until now only redraft-from-brief was gated (#456); a polish, craft or naturalness pass wrote its scenes and committed them unchecked.
- **`revise`:** every prose pass (the main pass loop, API or interactive, and the polish loop's pass; prose written at any coaching level) lists the scenes it rewrote pending ("not gated yet") and commits them, then gates them in reading order (`_gate_pass_scenes`: `write`'s `_gate_drafted_scene`, command `revise`, fix once, re-check), re-checking after each the later scenes it listed. The session stops (exit 1, the pass's scenes and completed status committed) at the first scene the gate doesn't pass or that waits behind a pending scene (a re-check that failed mid-pass), and after a re-check that failed or wasn't run: that scene is listed with the gate's reasons, the pass's later scenes as "revised by pass X but not gated", and scenes awaiting the session's deferred redraft are named. A pass won't start (or spend) behind a pending scene before its first target, or a non-re-check one between its targets. Illustration markers the gate's fix drops are restored (shared with the redraft path). The polish loop's prompt now carries its coaching level (it asked for prose at every level).
- **E8:** `revision-plan` replays through the gate too (recorded `--mode auto`, $5.66). Every gated replay lists what the gate didn't pass, as write/revise do (`e8.gate_as_revise`). New metric `reintroduced_unflagged`: a reintroduction the gate passed (one it didn't pass is listed for the author, and revise stops there). Besides the one flagged reintroduction, the gate failed 7 replays the judge found clean (they would stop a revise for the author).

| | before | after |
|---|---|---|
| reintroduced (gate 0) | 7 | **6** |
| `revision-plan` reintroduced | 2 of 7 | 1 of 7 (thornwall-030 now consistent) |
| reintroduced the gate passed (`reintroduced_unflagged`) | — | 5 |
| errors per 10k words | 2.05 | 1.76 |

- **The 6 left:** shared-dark-040 (`naturalness-upstream`, TIM) is flagged: the gate didn't pass it. The 5 unflagged are the checker's recall:
  - `redraft-from-brief`, gated since #456: governor-016 (WLD, Block Fourteen vs Fifteen), governor-018 and -024 (TRT, ages and names in a casualty list, established in `haddons-reckoning`), thornwall-026 (TRT, the Greenhollow Warden);
  - `revision-plan`: thornwall-020 (TIM, "a week" against Day 5 → Day 19 arithmetic).
  - The pre-pass books have no phase 4 commitments, so the checker has only the prose and the bibles; E4's judge also finds day/hour arithmetic the checker misses (Phase 3 notes).

**Next, in order:** **PR 5**, rewrite-from-ledger (E5). Then the E8 misses: read the 5 unflagged cases' gate logs (does the checker search the established scene; would phase 4 commitments on the pre-pass tree catch them), then the smaller items: a live `write --force` on a mid-book scene of a shared-dark copy for the re-check's real cost; the low-confidence halt; `characters.csv` `pronouns`; E4 over 2–3 runs.

## The graph widened, the re-check-set gate passes (2026-10-31 night, storyforge-df)

**#474 (v1.118.0), Phase 4 PR 3c.** Ben accepted the cost of a wider set (2026-10-31).
- **What changed in `ledger.dependents`:** a later fact depends on fact F also when
  - it has F's subject, in any type;
  - its statement names F's subject, or F's statement names its subject. Matching is by id or by a registry name or alias (`ledger.subject_names`: characters, locations; case folded, hyphens as spaces, whole words; at least 3 characters; a leading "the" dropped). A missing registry or one with no id column is reported, and the gate reads names and the pending list before its model calls;
  - F has no subject and it is of F's type. F stays in `unrelated`, so `audit` still warns.
- **The gate:** after the revision of a rejected fact, the gate also lists the scenes whose brief names it, as `audit --mark rejected` says it will (the gap #473's review found in #470).
- **`recheck-set`** (replayed, no new recording):

| | before (#473) | after |
|---|---|---|
| recall (gate 0.9) | 0.72 | **0.92** (23/25) |
| set size; share of later scenes | 2.96; 0.19 | 8.72; 0.35 |
| control inclusion | 0.40 | 0.89 |

- **Each half of the mention match catches one case of its own:** either half alone gives 0.88; neither gives 0.84.
- **The remaining 2 misses are outside any graph:**
  - shared-dark-035: the later scene's extraction doesn't record Rook's whereabouts.
  - lantern-folk-027: a dropped promise.
- **Cost:** the share is a floor (only the subset has commitments). On a book with phase 4 run everywhere, expect a mid-book rejection or redraft to re-check a third or more of the later scenes, at about $0.40–0.60 each. The forecast and threshold guard each run.
- **Every eval suite replays with no miss.** E8 is unchanged (7 reintroduced, as on main).

**Next, in order:** **PR 4**, every prose pass through the gate, then the re-check (E8 to zero); **PR 5**, rewrite-from-ledger (E5). Smaller: a live `write --force` on a mid-book scene of a shared-dark copy for the re-check's real cost (now the wider set); the low-confidence halt; `characters.csv` `pronouns`; E4 over 2–3 runs.

## The re-check-set eval (2026-10-31 night, storyforge-df)

**#473 (eval-only), suite `recheck-set` (`evals/recheck`):**
- **What it measures:** for each E1 prose case whose established side is earlier than its contradicting side, in a tree with `scenes.csv` (27 cases, 18 trees), rejecting the established fact must get the contradicting scene re-checked. 38 cases in 18 trees pass `select`; 27 cases in 14 trees are measured.
- **How:**
  - Extract phase 4 runs once per tree over a subset: each case's establishing and contradicting scenes, plus up to 2 controls between the establishing scene and the first contradicting one (the scenes next to each side).
  - An Opus judge picks the ledger rows recording the fact.
  - `cmd_audit._reject_recheck` gives what is re-checked: the scenes listed now, or the dependents the revision lists. Scenes listed only because a brief names the fact are left out: after a revision the gate lists dependents only. This was a gap in #470's flow, closed in #474; `audit` shows them as "listed once it passes".
- **Cost:** $6.61 spent recording ($6.92 at list price), 2.3 MB of recordings.
- **Excluded:** 11 cases whose "established" side reads *after* the contradiction (the author kept the later version; a re-check runs forward). The others: 40 trees predate scenes.csv, 25 holdout, 24 contradicted only in the establishing scene, 3 no prose established span.

| Metric | Value |
|---|---|
| captured / partial / missing (judge) | 25 / 2 / 0 |
| **recall** (captured cases whose set holds the contradicting scene) | **0.72** (18/25; gate 0.9) |
| set size mean; share of the book's later scenes | 2.96; 0.19 (a floor: only the subset has commitments) |
| control inclusion (controls in the set) | 0.40 (an upper bound: the controls sit next to the two sides) |
| cases with an `unrelated` fact | 4 |

**The 7 misses, read off a replay:**
- **Same subject, different type** (governor-027): a Tessa `timeline` fact; the later scene has Tessa `physical`/`knowledge` rows.
- **The same thing filed under different subjects:**
  - lantern-folk-011: Wick's `physical` state vs Nora's `knowledge` that she sat with Wick yesterday.
  - lantern-folk-006: a `world` rule under `the-great-lamp` vs its contradiction under `keeper` and `the-lantern-folk`.
- **Blank-subject `world` facts** (thornwall-026, -030): `unrelated`. The extraction gives world rules no subject; -030's later row has subject `ivra`.
- **No graph can catch these:**
  - shared-dark-035: the later scene's extraction doesn't record Rook's whereabouts.
  - lantern-folk-027: a dropped promise; the later scene never mentions Tallow.

**Matching rules, replayed on the same recording (free; the simulation patched `ledger.dependents`):**

| Rule | Recall | Set share | Controls included |
|---|---|---|---|
| #473's rule: same subject and type, or a link (knowledge facts: any type, and `known_by`) | 0.72 | 0.19 | 0.40 |
| same subject, any type | 0.76 | 0.21 | 0.49 |
| + a blank-subject fact → every later scene with a fact of its type | 0.84 | 0.25 | 0.64 |

The two cross-subject misses need a mention match: a later row whose statement names the fact's subject, or whose subject the fact's statement names, by registry name or alias. If it catches both, recall would reach 23/25 = 0.92 (it did: #474). The other two are extraction gaps or absences, outside any graph.

**Next, in order:**
1. **PR 3c, widen `ledger.dependents`:**
   - same subject, any type;
   - a blank subject falls back to every later scene with a fact of its type, and stays reported as unrelated;
   - a mention match through registry names and aliases.
   - Re-run `recheck-set` (no new recording needed: the graph has no model calls), and check set size against the cost forecast.
   - This is within decision 1 (derived, over-include). It may need Ben on the cost of a wider set: today's set is 19% of the later scenes, 25% with the first two rules.
2. Then, unchanged: **PR 4**, every prose pass through the gate (E8 to zero); **PR 5**, rewrite-from-ledger (E5).
3. **Smaller:** a live `write --force` on a mid-book scene of a shared-dark copy for the re-check's real cost; the low-confidence halt; `characters.csv` `pronouns`; E4 over 2–3 runs.

## Phase 3 finished, Phase 4 started (2026-10-31, storyforge-c4)

| PR | Version | What |
|---|---|---|
| #460, #464 | — (test-only) | tests that passed or failed by whether `ANTHROPIC_API_KEY` was set; the GN pipeline test's import-order live request (1 run in 4) |
| #461 | 1.112.0 | **the checker gets the story so far**: earlier scenes whole in its system prompt after the bibles (`prompts.prior_scenes(…, 'full')`); cut/merged scenes left out of everything it sees |
| #462 | 1.113.0 | **parallel vs sequential**: `STORYFORGE_E4_PARALLEL=1` drafts E4 as `--batch` did; CP10k 13.7 vs 1.8–5.3 sequential, so `write --batch` refuses prose (coach/strict briefs only) |
| #463 | 1.114.0 | **broken promises in words**: the drafting task lists `physical_state_out` as a must-show checklist |
| #465 | — (docs) | the Phase 4 design, Ben's three decisions |
| #466 | 1.115.0 | Phase 4 PR 1: `ledger.dependents` (→ `Dependents`: scenes, unrelated), `changed_facts`, `ended_by`; a redraft that would drop a later scene's end was refused |
| #470 | 1.117.0 | **Phase 4 PR 3a, the reject flow**: `audit --mark rejected` lists the fact's scene `revise-rejected` (its revision, once it passes, lists the dependents) or, with no prose to revise, the dependents for a re-check now; the gate keeps rejected commitments and won't pass prose restating one; drafting drops non-binding facts from the brief's fact columns; validate reports briefs naming them |
| #468 | 1.116.0 | **Phase 4 PR 2, the re-check**: no redraft refusal; on commit a restated fact keeps its id; the later scenes (with prose) depending on what was dropped/changed are listed `recheck` and `gate.recheck_pending` re-gates them (report and stop; `recheck-failed` not re-run; cost forecast against the threshold across a run); write/revise/check run it; `check --pending` |

**E4** (shared-dark Act 1, gated, `full` prose; targets CP10k ≤ 7.1, broken promises ≤ 3):

| Run | Code | CP10k all | Contradictions all | Broken promises all | Gate fixed / failing | Cost |
|---|---|---|---|---|---|---|
| 8 | #458 | 5.3 | 12 | 9 | 6 / 3 | $12.87 |
| 9 | #461 checker | 4.1 | 9 | 8 | 4 / 0 | $12.45 |
| 10 | #463 checklist | **3.1** | 7 | **3** | 8 / 3 | $12.50 |
| parallel | #463 prompt, no prose, no gate | 13.7 | 30 | 1 | — | $5.22 |

- **Both Phase 3 targets are met on every scene** (run 10). The headline (where `write` stops) is 2 scenes in run 10: `harmons-hands` failed on a real broken key-dialogue promise the fix didn't repair (the judge lists the same line). That is the gate doing its job, but it means `write` would stop at scene 2 for the author.
- **Checker recall** (#461): E2-carol-checker 0.83/0.81 → 0.81/**0.86** precision/recall. On E4 the judge still finds about one contradiction in each of 6–9 passed scenes, finer than before (which way a door swings, hour arithmetic, who spoke after a door shut). The per-scene catch rate (`gate_catch_rate`) ignores scenes the gate fixed, so read it with `gate_fixed`.
- **E5** 3.4 → 3.7 mismatches per scene (PHY 27 → 32) with the checklist; **E8** reintroduced 7 → 6 → 7. One run each: within noise so far.

**Spend this session:** about $105 (E4 ×3 $30.17, E8 ×3 $58.61, E2-carol-checker $4.69, E5 $2.49, parallel E4 $5.22, E8 thornwall top-up included).

**Found:**
- `depends_on` is never written by anything: Phase 4's graph is derived from the ledger instead (Ben).
- A redraft dropped a later scene's end of the scene's states (`resolves` on the replaced row): fixed in #466 (the redraft is refused until the re-check exists).
- The E8 replay miss after #461's review fix was real, not the flake: a thornwall tree has cut scenes, which the checker no longer sees; that case was re-recorded ($1.74).

**Next, in order** (the design note's "PRs, in order"):
1. **PR 3b, an eval of the re-check set on E1 cases** (plan Phase 4 success criterion): each case's established fact, rejected or changed, must yield a re-check set containing the scene where the error was introduced. **No eval exercises the re-check yet** (E8 had no case the old refusal stopped; E4 drafts fresh scenes). The books have no commitments until phase 4 runs on them, and knowledge registry facts have no subject (so `dependents` can't trace them: `unrelated`), so the eval likely needs phase 4 commitments for the case scenes (E3 already extracts them) and may show the subject/type graph is too coarse or too broad; report precision (set size) as well as recall. A live end-to-end run of `write --force` on a mid-book scene of a copy of shared-dark would also show cost.
2. **PR 4**, every prose pass (polish, naturalness, continuity-audit) through the gate, then the re-check (E8 to zero); **PR 5**, rewrite-from-ledger (E5).
4. **Smaller:** the low-confidence halt; fill `characters.csv` `pronouns`; measure E4 over 2–3 runs before reading small moves (run 9 vs 10 are one each).

## The overnight run (2026-10-31, storyforge-b2)

Ben's instruction: "look for the handoff note and keep going all through the night; do not stop to ask." Done overnight, all merged:

| PR | Version | What |
|---|---|---|
| #450 | 1.106.0 | finished: merged main, re-recorded E4/E5/E8 (main hadn't replayed them since #444's `motif_details` guardrail), baseline |
| #453 | — (eval-only) | E4 measured the way `write` runs: headline to the first refusal or gate failure; `*_all`; `cp10k_passed`; the gate's catch rate against the judge |
| #454 | 1.107.0 | the checker reads the character/world/systems bibles (cached system block; template copies left out, F-130) |
| #455 | 1.108.0 | **the persistence check** (`storyforge/persistence.py`): phase 4 and the gate ask of each extracted fact "does it last beyond the scene?" and don't record one that doesn't; evals told (their nine books were waiting on it) |
| #456 | 1.109.0 | revise's redraft-from-brief (both paths) goes in reading order through `write`'s gate and stops where `write` stops |
| #457 | 1.110.0 | drafting sends earlier prose (decision 4): `--prior-prose window|full|none`, `drafting.prior_prose` |
| #458 | 1.111.0 | the checker's search shows up to 40 hits, nearest first; **`full` prior prose is the default** |

Each PR had one general reviewer and every finding was fixed (listed in the PR comments). Tests can no longer reach the API (an autouse fixture raises a `BaseException` from `api.urlopen`).

**E4 runs** (shared-dark Act 1, gated `write`; target CP10k ≤ 7.1, broken promises ≤ 3). "Headline" stops where `write` stops (#453); "all" is every scene, the old headline.

| Run | Code | CP10k headline | CP10k all | CP10k gate-passed | Broken promises (all) | Catch rate | Cost |
|---|---|---|---|---|---|---|---|
| 1–4 | #443–#450 | — | 6.0 / 6.8 / 9.7 / 12.1 | — | 11 / 6 / 4 / 5 | — | ~$13.5 each |
| 5 | #450 merged | 6.7 | 11.5 | 10.6 | 9 | 1 of 15 | $13.37 |
| 6 | + bibles, persistence, gated redrafts, window prose (#457) | 5.9 | 8.5 | 6.7 | 7 | 3 of 14 | $20.93 (one recording failed) |
| 7 | as 6 but `full` prose | 1.8 | 1.8 | 1.8 | 8 | 0 of 3 | $12.53 |
| 8 | + #458 (search, `full` default) | 5.3 | 5.3 | 4.0 | 9 | 2 of 9 | $12.87 |

**What the numbers say:**
- **Earlier prose is the biggest lever found so far.**
  - With the whole manuscript so far, the drafts barely contradict themselves (4 contradictions in 23 scenes), and the gate has little left to catch.
  - The CP10k target is met with room to spare in run 7. The broken-promises target is not (7–9): mostly `physical_state_out` items written in words (sleep, exhaustion) that the drafts don't show.
- **The checker's recall is still the weak part of the gate.**
  - Run 5 caught 1 of 15 scenes the judge found contradictions in, run 6 caught 3 of 14.
  - The misses are mostly against earlier drafted prose (a thumb scar, three nights vs four, a car left at the diner), not bible facts.
  - Run 5's `dark-road` check searched "scar thumb", got 42 hits and saw only the first 12; that led to #458, which shows up to 40 hits nearest first. It had no measurable effect: E2-carol-checker 0.87/0.84 → 0.83/0.81 precision/recall, catch rate 0.21 → 0.22.
- **One run each.** The five pre-prose runs ranged 6.0–12.1 CP10k (all scenes). The two `full` runs (1.8, 5.3; mean ~3.5) are below every earlier run, so `full` is the default since #458 (the plan's rule: equal or better, ties to more context).

**Spend overnight:** about $137 (E4 $59.7 over five recordings; E8 $51.1 over three; E5 $8.2; E3 $4.57; E2-carol-checker $7.88; Carol phase 4 and the persistence check $5.3).

**Found overnight, for Ben:**
- **Phase 4 on a book blocks mid-book redrafts.** Once phase 4 has run, later facts lean on earlier scenes' commitments (`depends_on`), and `write` / revise refuse to redraft such a scene until Phase 4's re-check exists. E5 hit this (its redraft is now ungated). This matters before phase 4 runs on Ben's seven books.
- **E8's cost tripled** ($7 → $20): its redraft families now go through the gate, as revise does. Reintroduced 6 → 10 (#450's re-record) → 8 (gated, window prose).
- **An unexplained flake:** run 6's first recording errored in E4's judge with the temp tree's reference files gone, and its requests didn't replay. Replays are deterministic under two hash seeds, so it isn't set ordering. Watch for it.
- **Persistence check on *Carol*** (`evals/fixtures/carol-phase4/README.md`):
  - kept precision 58% → ~78% (estimated), rows per 1,000 words 16.0 → ~14.6, ledger recall ~79 of 80;
  - one model reply skipped facts, so the check now retries once with what was wrong.

**Next, in order:**
1. **Checker recall** (#458's search didn't move it): read the missed scenes' check logs, and consider a second, targeted pass (one question per earlier scene the draft leans on) or a stronger search (scene-scoped, entity-indexed).
2. **Broken promises in words**: the drafter doesn't show states like "no sleep 36h". Try the brief's `physical_state_out` in words as an explicit "must show" list in the drafting prompt; measure on E4.
3. **Parallel vs sequential on E4** (decides `--batch`). Batch is refused under a cassette, so this needs a parallel-waves mode that can be recorded, or a live comparison.
4. **Phase 4 proper** (safe revision): dependency graph and re-check set. This unblocks redrafting a scene later facts lean on, which phase 4 on the books will otherwise block. Also the reject-fact flow, and every revision pass through the gate.
5. **Smaller:** the low-confidence halt (a `confidence` field on phase 4's schema; re-records E3/E5); fill `characters.csv` `pronouns`; measure E4 over 2–3 runs at `full` before reading small moves.

**Budget note:** an E4 recording is now $12–14 (`full` costs no more than the window, thanks to the cache). E8 is ~$20 because of the gate.

## E4 runs 1–4 (2026-10-30 night, #443–#450)

Run 4's 26 contradictions: 12 in scenes the gate failed, 14 in scenes it passed, 20 after the first failure. That mix led to #453's measure. Run costs: $13.23, $13.99, $14.00, $12.88.

## Start here

**Where the rethink is:**
- **Phase 0 (evals and baseline): done**, E6 included.
- **Phase 1 (cheap fixes): done** (E2 recall didn't improve; that waits on the Phase 3 checker).
- **Phase 2 (ledger and export): done** (v1.97.0).
  - **Done:** `reference/commitments.csv` (`storyforge/ledger.py`) replaces `knowledge.csv` and `physical-states.csv`, and every consumer uses it (#416, #417). All seven books are migrated and merged on their `main`. Derived per-character state exists (`ledger.active_states`). The rubric-driven extraction is extract **phase 4** (#424). The audit log and `storyforge audit` exist (#423). `storyforge export` writes the versioned bundle with `dashboard_data` folded in (#422).
  - **Success criteria (plan §5):** E3 recall ≥ 0.85: **met, 0.898** (was 0.286). Export round-trips: **met** (`evals/export_check.py`: 7 of 7 books byte-identical). E5 mismatches below baseline: **met, 64 → 23** (6.4 → 2.3 per scene; v1.97.0). E4 did not get worse (CP10k 16.1 → 14.2, contradictions 35 → 31, 23/23 drafted). E8 unchanged (reintroduced 6, per 10k words 1.74 → 1.69).
  - **Drafting reads the ledger** (v1.97.0): `build_scene_prompt_from_briefs` (write and revise's redraft-from-brief) has an "Established Facts" section from `ledger.drafting_slice`: for the POV, on-stage characters and location, `pronouns` from characters.csv, `fixed` facts before the scene, states entering it (at most `prompts.MAX_STATES_PER_SUBJECT` = 25 each, the rest named), and the scene's own facts ("the brief wins where they differ"). E5 now runs extract phase 4 over its sample first (10 Sonnet calls), so the redraft sees the prose's commitments. **Not like-for-like with the old E5 number:** part of the fall is the redraft being shown facts read off the prose it is judged against, which is the design (a pinned fact should survive a redraft). The character bible is still sent whole: slimming it to fixed facts + voice is author data, left for Ben.
- **Phase 3 (the gate and sequential loop): done** (v1.114.0; see **Latest**): E4 CP10k 3.1 and 3 broken promises (targets ≤ 7.1, ≤ 3), E2 checker precision 0.81 (≥ 0.8); sequential kept, `--batch` refuses prose.
- **Phase 4 (safe revision): done** (v1.121.0). Design and Ben's decisions: `docs/plans/2026-10-31-phase4-safe-revision-design.md`; its "PRs, in order" is the plan. Done: PR 1 (#466), PR 2 (#468), PR 3a (#470), PR 3b (#473, the eval), PR 3c (#474, the wider graph: recall 0.92), PR 4 (#475, every prose pass through the gate: E8 7 → 6), PR 5 (#476, rewrite-from-ledger: E5 rewritten 1.2 per scene), then the checker's calendar and later-scene search with E8's gate redefined (at most 2 passed by the gate; 3 reintroduced, 2 passed). The gate's stops were reworked next (v1.122.0), then Phase 5, shrunk (v1.123.0: the bundle contract, E7 in CI; the Storygild move deferred).

**What exists now, for orientation** (contracts in `docs/agent-reference.md`):
- **Ledger:** `ledger.load`/`save(…, command=)` (every save appends to `working/audit-log.csv`); typed views `knowledge_view`/`physical_view` (registry rows only, which briefs reference by id); `active_states`, `established_before`, `scene_order`, `drafting_slice` (a scene's share, for the drafting prompt); `LedgerError` / `NotMigratedError`.
- **Extraction for the gate:** `extract.build_commitments_prompt` / `COMMITMENTS_SCHEMA` / `parse_commitments_response` (the rubric; offered facts in force and the scene's registry facts, `ends`), and `extract.known_for_scene` (what a scene is offered). Phase 4 today is a whole-book batch pass in `cmd_extract._run_phase_4`; the gate needs the same per scene.
- **Two kinds of fact rows:**
  - **Registry facts** (extract 3b/3c, hone; `introduced_by` extract/hone/migration) are what briefs' `knowledge_in/out` and `physical_state_in/out` name.
  - **Commitments** (extract phase 4, `introduced_by=commitments`, `ledger.COMMITMENTS_PASS`) cover all seven types, each with a quote. They're outside the views and untouched by view writes.
  - **Phase 3's gate is where the two meet.**
- **`storyforge audit`:** a per-act digest of unreviewed binding facts, tiered as decision 2 says. `--mark seen|rejected`. Hand edits are caught through `working/.audit-snapshot.csv`. `audit.halting_conditions` is the immediate tier, for the gate to call.
- **`storyforge export`:** `working/export/bundle.json`, `schema_version` 1, tables stored losslessly.

| Plan chunk | State | PRs |
|---|---|---|
| 0–4 Survey, harness, E1, E2/E7/E8, E3/E5 | done | #337–#346, #383 |
| — E4, E6 | done | #361, #363, #397, #399 |
| 5 Phase 1 | done | #359–#405 |
| 6 Phase 2 | done | #401, #416, #417, #420–#424, #430, #432 |
| 7 Phase 3 | done | #436, #437, #439, #443, #450, #453–#458, #461–#463 |
| 8 Phase 4 | done (E8 redefined 2026-11-01) | #465, #466, #468, #470, #473, #474, #475, #476, #478 |

## Next steps, in order (handoff for a new session)

**What to do next is in Latest (top of this file).** This section keeps the setup notes (**Before starting**, still current) and the record of how Phase 3 and #440 were done; item 1 below is history.

**Before starting:**
- **Environment:** use `~/.venvs/storyforge` (Python 3.12, has pytest). Put it first on `PATH` for the suite, because three `test_illustrate_cmd.py` tests shell out to `python3`, which is 3.9 here. The book repos under `~/Developer` are read-only unless Ben says otherwise: work on copies.
- **Checks:** `PATH=~/.venvs/storyforge/bin:$PATH python -m pytest tests/` (5 to 10 minutes; 7,854 tests at v1.102.0; where the venv is missing, `python3 -m pytest tests/ --no-cov -p no:cacheprovider` runs in about a minute). Gitignored files in a fixture (such as a stale `working/dashboard.html`) no longer reach a test's project copy (#296), so a checkout's leftovers don't need moving aside. Then `python evals/run.py` (6 to 10 minutes, replay, no key). Main replays every suite with no errors. The gates that fail are E2 (all four; E2-carol-checker on PHY, TIM, REL, TRT recall and precision in the committed run, as it failed TIM, REL and TRT on main) and E9's full-floor and ladder gates (Carol's L5 scene layer, a finding for evals); E4, E5 and E9's phase-5 gates pass (E3: see the open follow-up below).
- **Coordination:** other sessions open Storyforge PRs and claim versions; on 2026-10-30 that was evals-b5 and evals-9a (the F-numbers are storyforge-evals' `FINDINGS.md`, which is in `~/Developer/evals`). Find live ones with ListAgents, agree a version by SendMessage before merging, and say when you touch `cmd_extract.py`, `ledger.py` or `cmd_validate.py`. Eval-only and test-only PRs bump nothing. Never touch `~/Developer/evals` or other sessions' worktrees.
- **Process:** one PR per step, on branch `storyforge/{name}-{timestamp}`. Work in a scratchpad worktree when a suite is running in the main checkout: switching branches under a running suite breaks it. Get one to three general reviewers covering correctness, silent failures, tests and comments. Fix every verified finding before merging (Ben's standing instruction this session), and list them in a PR comment.
- **Spending:** re-records don't need asking (Ben, 2026-10-30: "just do it"); estimate from the `if live` figures or `evals/e8/cli.py plan` and report what was spent.

**Done in v1.98.0: F-127 and F-128** (phase 4; Ben approved).
- **F-127, the rubric:** "locations at scene end" became locations that carry past the scene; it now names what to leave out (staging, set dressing, asides, figurative language read literally, a time the text neither states nor shows), and keeps what a vision or ghost shows as a commitment.
- **F-128, linking:** phase 4 is offered the registry facts in force and those recorded for the scene (`extract.known_for_scene`), each marked state/fixed and registry; past `MAX_KNOWN_COMMITMENTS` the scene's people and place come first, fixed before states. A commitment's `ends` sets `resolves` on this pass's own earlier states. Reported for the author, never applied: prose that disagrees with a registry fact recorded for the same scene, a registry state the prose ends where its `resolves` says otherwise, facts tied to no scene in the run, and the cap.
- **Evals:** E3 recall 0.898 → 0.857 (still ≥ 0.85). E5 23 → 29: the new mismatches are nearly all staging and set dressing (which hand trembles, pen vs pencil), what F-127 stops recording.
- **Carol re-score** (v1.98.0 vs v1.96.1; files in `evals/fixtures/carol-phase4/`, scored by a fresh-context agent the way evals-9a scored v1.96.1, not by Ben):

| | v1.96.1 | v1.98.0 |
|---|---|---|
| phase-4 rows (40 scenes, 28k words) | 548 (19.3 per 1,000 words) | **455 (16.0)**; physical 163 → 98 |
| cost | $2.84 | $2.82 |
| precision (every 7th row) | 52% commitment, 44% incidental, 4% wrong (n=80) | **58%, 42%, 0%** (n=65) |
| restates a migrated row of its scene | 18 of 80 | **10 of 65** |
| recall, phase-4 rows alone | 0.98 | 0.86 (0.91 with partial) |
| recall, ledger (phase 4 + migrated) | 0.98 | **0.975** (78 of 80) |

  - **Reading it:** the linking works (fewer restatements; the two facts phase 4 no longer finds, C50 and C52, are migrated rows it was told not to restate). Wrong rows are gone. **Precision moved little:** 42% is still incidental, mostly description inside visions (the moor, the throne of food, Belle's tableau), momentary staging the rubric names but the model keeps, and narrator asides. A prompt alone doesn't get it much further; the gate (below) is the place for a second check ("does this persist past the scene?"), or a stronger model (the plan says strongest; phase 4 runs on Sonnet).
  - **The 200-fact cap binds early:** 23 of Carol's 40 scenes were offered only 200 of the facts in force (up to 94 left out). On a full novel it binds nearly everywhere. The gate's checker is meant to query the ledger by tool rather than get a bundle (plan §3.2); phase 4's offer should move to that too.
  - **One real disagreement found:** Carol's migrated `fan-died-leaving-nephew-fred` says Fan "died young"; the prose says "She died a woman". The report path worked (phase 4 flagged it, unlinked). The other two flags were the same fact worded differently: noise to cut in the gate.
- **Still open from Phase 2:** `characters.csv` `pronouns`: filled by hand in every book (v1.130.0); extract and elaborate still don't write it for new books (phase 4 output or a hone gap). Ben wants phase 4 run on the seven books (and the classics, about $75) now that F-127/F-128 landed; **his call when**, given the precision above.

**1. (Done, history) Phase 3: the gate and sequential loop** (plan §3.2–3.3, §5 Phase 3, decisions 2 and 4; chunk 7). Success: **E4 CP10k and BPS halve** against the last pre-gate numbers at the 5e9bdf39 pin (v1.98.0 baseline: CP10k 14.2, BPS 0.26 = 6 broken promises in 23 scenes; so ≤ 7.1 and ≤ 3 promises), and **E2 precision ≥ 0.8** (today 0 / 0.40 / 0.03 for Carol / drift / validate). Then parallel waves vs sequential on E4; keep parallel only if equal.

Suggested order, one PR each (each with a reviewer, evals re-recorded without asking):
1. **Done: the merge of registry facts and commitments** (`docs/plans/2026-10-30-gate-ledger-design.md`; Ben decided 2026-10-30). Two roles in one ledger: registry rows are the plan's vocabulary (what briefs name), commitments are what the prose said. The gate checks prose against every binding fact in force (both kinds) and the brief's promises (an unestablished `knowledge_out` / `physical_state_out` is a broken promise), halts on a contradiction with a registry fact, writes only commitments (`introduced_by` = the drafting command, so `ledger.is_commitment` replaces the `== COMMITMENTS_PASS` tests), and fills a confirmed registry fact's blank `quote`.
2. **Done (v1.99.0 #437, v1.100.0 #439): the gate as a library.** `api.converse` (tool loop), `ledger.is_commitment` / `fill_quote` (#437); `storyforge/checker.py` and `storyforge/gate.py`, phase 4's per-scene logic shared through `extract.known_for_scene` / `commitment_rows`. **E2 on the checker** (`e2-carol-checker`): precision **0.83** (Phase 3's E2 criterion ≥ 0.8 met; drift check 0), located recall 0.78, code-matched 0.65, no flag on controls or benign edits (after #439's review fixes, $3.92; the first recording, $3.88, had 0.84 / 0.86 / 0.73: one run each, so the gap is partly variance; measure over three runs before tuning). Recall gates (≥ 0.9 per code) still fail; PRM fell to 2 of 5. The gate blocks on unverified findings and unresolved extraction problems; the low-confidence halt isn't wired (phase 4's schema has no confidence; adding it re-records E3 and E5). Not yet measured on the corpus cases (e2-corpus-*), which need the book repos. **Steps 3–4 done (v1.101.0, #443):** `gate.gate_and_fix` (fix once, re-check), `storyforge check` (advisor mode), `write` sequential and gated by default (`--batch` opt-in, every scene listed in `working/gate-pending.csv`; revise's redrafts listed too; its prose passes are still ungated, Phase 4). **E4 through the gated loop** ($13.23): **CP10k 14.2 → 6.0** (target ≤ 7.1 met); **broken promises 6 → 11** (target ≤ 3 missed): 8 are `physical_state_out` items shared-dark's briefs write in words ("no sleep 36h") that no ledger fact names, which the checker listed but never checked. Gate fixed 10 scenes; 3 still failing after the fix (missing-persons: a real REL contradiction, Marie as Claire's mother vs the registry's sister). One run: measure variance before reading small moves. **Next:** brief items in words become promises the checker enforces (in progress), re-record E4; then gate revise's redraft-from-brief, then step 5 (context size). **Ben's decisions for steps 3–4 (2026-10-30):** advisor mode is a new `storyforge check` command (reports, never edits; commits the scene's facts only when clean); when the gate still fails after one fix in `write`, the run stops (prose kept, ledger untouched, exit 1); `write` is sequential and gated by default, batch an explicit `--batch` opt-in with a WARNING that it isn't gated, until the E4 parallel-vs-sequential comparison. Original note: The gate as a library (`storyforge/gate.py`): for one scene, extract (phase 4's prompt per scene, with `_phase4_known`), `audit.halting_conditions` on the proposal, check, then commit the facts through `ledger.save(…, command=)`. **Check** is the new part: a tool-using model call (tools: search the manuscript, query the ledger by subject/scene/type) that returns contradictions with binding facts and broken brief promises, by code. Fail loud: any step that fails halts (no warn-and-continue). Add the plan-contradiction halt that `halting_conditions` can't see. Measure the checker on **E2** (Carol's 37 injected errors, the drift and validate cases) before wiring it in: that is where E2 precision ≥ 0.8 is earned.
3. **Fix**: targeted edits for each flagged contradiction or broken promise, re-check once; advisor mode reports instead of editing (`--advisor` or coaching level; decide).
4. **Wire it into `write`** (`_run_direct_mode`, `_verify_and_commit_scene`): sequential drafting is the default; each scene drafted from its brief, the ledger slice (already in the prompt since v1.97.0) and prior prose per decision 4 (the preceding scene in full and the latest scene of each active thread), then gated, then committed. Batch mode can't gate between scenes; decide whether it stays (plan: delete the open-loop wave scheduler if evals say so). Then revise's redraft-from-brief.
5. **The context-size experiment** (decision 4): that window vs the full manuscript so far with caching, on E4 and cost per scene; the default is whichever is equal or better, a tie going to more context.

E4 (`evals/e4`) drafts with `cmd_write._build_prompt` in direct mode today; it must follow the gated loop once it ships (it is the success measure). Budget: E4 live is $5.29; a gated E4 adds extract + check (+ fix) per scene, likely 2–3×.

**2. #440 / F-130: extraction writes the upper reference layers** (a separate track from Phase 3; plan `docs/plans/2026-10-30-extract-upper-layers.md`, which has the design, the step table, the PR order, the costs and Ben's five decisions). The goal is to go from a finished book to every file a Storyforge project has, describing the book as written, so the classics can validate the scorers. New code goes in `storyforge/extract_describe.py` as extract **phase 5**, with only a thin dispatcher (`_run_phase_5`) in `cmd_extract.py`.
- **Done (v1.101.1 #442, v1.102.0 #444, v1.103.0 #446, v1.104.0 #447, v1.105.0 #448):**
  - The write gate: `write_described`, provenance in `working/extraction-provenance.csv`, and the cell record in `working/extraction-cells.csv`. A file or cell is replaced only while it still holds what phase 5 wrote.
  - **5a** writes `spine.csv` and `architecture.csv`, plus blank scene summaries, `architecture_scene` and a placeholder genre.
  - **5b** writes `themes.csv` and `motif-taxonomy.csv`, plus `theme_threads`. Brief `motifs` become ids, and every description moves to the new free-text brief column `motif_details` (Ben: ids in the brief, nothing lost).
  - **5c** (`run_pitch`) writes `story-summary.md` and `story-architecture.md` from one call. The summary is in `parse_story_summary`'s shape and is checked against the L0–L2 floors with the scorer's own counters (one retry). The architecture's lengths, act shares, POV counts, theme and motif names come from the CSVs; its acts are the book's own (`scenes.csv:act`), while the summary's Act-shape is always three movements (the L2 floor). Live on *Carol* (a clean copy of the E7 run1 reference set, no phase 0 profile): 5a–5c $0.44, 5c $0.15, L0–L4 pass; one bug found and fixed (the model repeated the "Closing image:" label).
  - **5d/5e/5f** (`run_characters`, `run_world`, `run_voice`), one after another: `character-bible.md` (up to 16 characters ranked POV, role, scenes; the ledger's fixed facts with quotes; lines with a speech tag naming the character, via `prose_analysis.dialogue_spans`), `world-bible.md` and `systems-bible.md` (a stub saying why when the book has no formal system), `voice-guide.md` (described from sampled prose with code-measured sentence length, dialogue share and contractions; imperative list items are sent back) and `voice-profile.csv` (elaborate's shape, `banned_words` empty). An unmigrated ledger is described without facts, and said. Live on the E2 *Carol* book (with prose, ledger migrated): 5a–5f $0.99, every step wrote; two bugs fixed (a `supporting` Tiny Tim was ranked below minor characters; `;`-separated location cells were read as one name). The migrated ledger has only `state` rows, so facts in the bibles were tested, not seen live; a phase 4 run first would show them.
  - **5g** (`run_timeline`, no model): `timeline.md` (days, earlier time, frames and visions from the scene CSVs; skipped and said when no scene has a `timeline_day`) and `chapter-map.csv` when the project has none (from `#` headings at the top of chapters' first scenes; `heading=none` with the heading text as `title`, since the heading stays in the prose; a heading equal to the scene's own title isn't a chapter's).
  - **E9** (`evals/suites/e9_reference.py`, recorded $0.82, 7 calls, replays): phase 5 on the E2 *Carol* book (40 scenes with prose, registries migrated). **Passes:** phase 5 wrote, no unfilled reference file (decision 1's exemptions aside), everything it changed is in what it commits, L0–L4 floors (phase 5's own) clean, no schema problem, and a rerun calls no model, writes nothing and changes nothing. **Fails, as findings for storyforge-evals:** two L5 floor checks on Carol's scene layer (phases 1–3; phase 5 only marks status and fills blank summaries): the frame narrator's scene has its POV off stage, and 6 scenes lack `time_of_day` (the frame narrator's also lacks `duration`). So the scene-map rung isn't solid and `status` stops at `scene-map`. Whether L5 should exempt frame narration is a rubric question (the issue's reason for using classics).
  - Fixes on the way:
    - template headers now match `elaborate._FILE_MAP` (and cleanup, migrate-medium, `scenes.py` and the init skill derive from it);
    - phase 3b keeps its scene summaries;
    - extracted scenes get `status=drafted`;
    - `update_scene` keeps unknown columns.
  - #442–#447 had the 5-agent review, with every finding fixed (see their PR comments).
- **Live on *Carol*** (the E7 fixture copy, migrated; $0.79 in all):
  - an 8-event spine, 20 anchors, 6 themes and 26 motifs;
  - the L3/L4 floors pass;
  - no motif or `architecture_scene` validate errors.
- **Next, one PR each** (plan "PRs, in order"):
  1. ~~**5d/5e/5f:**~~ done in #447; ~~**5g** and E9~~ in #448 (notes kept for the record): character bible, world bible (a systems-bible stub when the book has no formal system), voice guide plus `voice-profile.csv`.
     - Describe, never prescribe: elaborate's voice prompt is prescriptive, so don't reuse it.
     - Dialogue samples need a new helper (`prose_analysis.extract_dialogue` joins every line).
     - Books with an unmigrated ledger need a stated fallback.
  2. **Hand-off to storyforge-evals:** gold reference notes per book and a re-score of *Carol* and *Gatsby*. **Posted** on #440 (https://github.com/benjaminsnorris/storyforge/issues/440#issuecomment-6536796072), with E9's L5 findings and the three-act coverage question; #440 stays open until evals reports back.
- **Each step reuses:** `Run`, `_ask` (one retry with the parser's problems), `_gate` (a step writes all its files or none), `_write_all`, `_set_cells` and `_csv_text` (unquoted; model text never goes through a quoting writer). Each step returns `written` / `skipped` / `partial`. Add each new path to `WRITTEN_PATHS`; a test checks every changed file is committed.
- ~~**Deferred:** tell 3b's prompt its summary is kept (≤35 words).~~ Done in v1.156.0 (#513's PR), riding its E3 re-record.

**Open follow-ups, not scheduled:**
- **The gate's persistence check (Ben, 2026-10-30, via evals-b6):** phase 4 is not run on the seven books until the gate has a second check on extracted facts: "does this fact last beyond the scene?" (the Carol re-score's 42% incidental rows). Then run it once. When that check is on main, tell evals (their NEXT step 2, F-127).
- **E3 fails its gate on main since #443:** recall 0.841 < 0.85, with 49 → 44 facts. Replaying on a clean worktree of main gives the same result, so it isn't #442 or #444. Check with whoever owns #443's re-baseline.
- **F-130 (evals-8b; Ben approved): extraction never fills the reference docs.** *Next steps 2 (#440): phase 5 is done (5a–5g, E9); the hand-off to storyforge-evals remains.* *v1.127.1: 5d's speech sampler now reads lowercase and accented names, a name word unique on stage ("said the Ghost"), first-person "I", epic colon lead-ins ("And Nestor lamented:") and long speeches (by their opening); it never gives a line to the one spoken to ("told Tom", "spake unto Agamemnon"), a possessive ("Achilles' son") or a title before another name ("said Captain Harville"), and a tag after a quote stops at a blank line. On copies of the evals books, characters with no sampled line fell from 9 to 6 of 16 on Carol (the Ghosts of Christmas Past and Present and Marley now have lines; Yet to Come never speaks), 8 to 5 on Gatsby (Nick, Tom, George Wilson) and 15 to 12 on Quintus, and old mis-attributions went (Iris's line given to Neptune, Nestor's to Diomed, Ulysses's to Minerva). 5d now notes every character left with no line, and a profile mode that rules out "I". E9 re-recorded (the 5d call).* On all eight classics `story-architecture.md`, `world-bible.md`, `voice-guide.md`, `character-bible.md`, `story-summary.md` (and `spine.csv`, `themes.csv`, `motif-taxonomy.csv`) are untouched templates, yet score's character and narrative passes and `scoring_bible.py` read them. evals-8b is adding the guard (a file identical to its template counts as absent; `cmd_score.py`, `scoring_bible.py`, about v1.98.1). **The real fix is ours:** an extract phase that writes those docs from the Phase 0 profile (`working/extraction-profile.json`: narrative_mode, act_structure, major_threads, central_conflict, protagonist_arc, tone, key_locations) and the CSVs. It fits the plan's "bible = fixed facts + voice" (the bible could be generated from the ledger's `fixed` facts). Also check `build_shared_context`, which sends `character-bible.md` and `world-bible.md` to every drafting call: a template there is noise in E4, E5 and E8.
- **The summary's three acts vs a book's own acts:** 5c's `story-summary.md` Act-shape is always `### Act 1–3` (the L2 floor), and `scoring_coverage._coverage_acts_to_spine` wants a spine row with `act` 1, 2 and 3. That holds on *Carol*, but a book whose `scenes.csv:act` values aren't 1–3 (five staves numbered 1–5, `Part One`) fails coverage although L0–L4 pass. Whether L2 should follow the book's own division is a rubric question, not a 5c fix.
- **The books' validate findings** are the author's. Thornwall's Garren (16 states) and governor's `governor` (9) have no `characters.csv` entry. Briefs name physical states the ledger doesn't hold, in the hundreds for shared-dark, governor and meridian-line. Understory has 16 cells with parenthetical text that `migrate` step 5 left for hand edits.
- **Rejected facts are still used** by consumers, because the views don't filter on `status`. This is Phase 4's reject flow.
- **F-123 limitation:** a hand-added fact that no brief's `knowledge_out` lists isn't offered to later 3b scenes.
- **Export bundle size:** governor's is 46 MB, mostly its score rationale CSV, which `dashboard_data` repeats.
- **Phase 4 model:** it runs on the `evaluation` tier (Sonnet). The plan says "strongest model", but Sonnet passes the gate; switch only on evidence.
- **From before today, still open:** other writers of briefs and intent don't use `brief_names`' check (#393); `scoring_story_power` hasn't been reviewed for warn-and-continue; measure E8 over three runs before Phase 4 gates on it; replaying the 10 YAML-era E8 trees is Ben's call.

## 2026-10-30 late (storyforge-25)

Ben: "pick up and carry on"; re-records approved without asking. Two PRs: drafting from the ledger (#430, v1.97.0, Phase 2's last criterion) and F-127/F-128 (v1.98.0). #430's reviewer: 3 high, 5 medium, 1 low, all fixed except phase 4's missing `resolves` (done in F-127 as `ends`). F-127/F-128's reviewer: 3 high, 3 medium, 2 low, all fixed. Spend: $11.52 for #430 (E5 $2.61 with phase 4, E4 $5.29, E8 $3.62), about $5.5 for F-127/F-128 (E3 $2.34, E5 $2.24, a stopped recording), $2.82 for the Carol phase 4 re-run. evals-9a merged 1.96.1–1.96.3 (F-125, F-119, F-126) in the same window.

## 2026-10-30 afternoon and evening (storyforge-59)

**Ben's instructions this session:** go through Next steps; re-recording and migrating his books were approved; merge the book PRs; fix migrate step 5 and migrate understory; finish Phase 2. Review findings were fixed directly, without waiting for his go-ahead.

**PRs, evening** (after the afternoon table below):

| PR | Version | What |
|---|---|---|
| #420 | 1.93.1 | `migrate` step 5 leaves a cell whose normalizing would drop parenthetical text (and lists it); the MICE normalizer keeps a `[note]` after a thread name |
| #421 | 1.93.2 | `commit_and_push` pushes a branch with no upstream with `-u`, and warns when a push fails (migrate's branch had stayed local) |
| #422 | 1.94.0 | `storyforge export` (bundle contract in agent-reference); `evals/export_check.py` |
| #423 | 1.95.0 | audit log, `storyforge audit`, `audit.halting_conditions` |
| #424 | 1.96.0 | extract phase 4 (the decision-5 rubric) and evals-b5's F-123 fix (forced 3b offers what this run showed; declared facts placed in `knowledge_out`; live P&P forced 3b: 32 knowledge flags on 1.93.0, 2 with the offer fix alone, 0 with both commits). E3 0.286 → 0.898 ($3.12 recorded) |

**Books:** all seven ledger PRs were merged (shared-dark#88, thornwall#71, lantern-folk#15, governor#82, meridian-line#86, understory#36, slipform#24). Understory then got the full `migrate` (#37), which normalized 15 cells and left 16 for hand edits.

**Spend this session:** $3.80 (E3 and E8 after #417), $3.12 (E3 for phase 4 and F-123).

**Afternoon PRs** — Ben's five decisions and both ledger PRs. Each PR had one to three general reviewers; every verified finding was fixed before merging (the PR comments list them).

| PR | Version | What |
|---|---|---|
| #409 | 1.90.9 | score leaves `latest` on the last complete cycle; an incomplete cycle gets `cycle-N/incomplete.txt`, which `project.latest_scores`' fallback skips; revise's lightweight re-score doesn't repoint `latest` past failed scenes |
| #412 | 1.90.10 | a configured cover that's missing fails: `assembly.configured_cover_path` raises; publish exits 1; assemble names epub and web as not generated (exit 1), makes no placeholder, and the web book uses the configured cover |
| #414 | 1.90.12 | enrich's timeline step message and `--skip-timeline` removed |
| #415 | 1.91.0 | `owed` column in `revision-plan.csv`: a prose pass's unwritten scenes (all unwritten targets when the reply was cut off), saved in the commit with the written ones; a re-run revises only those. GN briefs skip scenes whose brief has goal, page_layout and panel_breakdown |
| #416 | 1.92.0 | `storyforge/ledger.py` and the migration; `evals/ledger_check.py`. The round trip is cell by cell (4,243 single-cell mutations over the seven books, all caught) |
| #417 | 1.93.0 | every registry reader and writer on `reference/commitments.csv`; `storyforge migrate` step 4; F-123 (extract 3b offers only earlier facts). E3 and E8 re-recorded ($3.80) |

evals-b5 merged #410, #411, #413 and #418 (1.90.11, 1.92.1–1.92.3) in the same window; versions were agreed by message.

**What #417 changed for authors:**
- Writes keep untouched rows byte-identical; a malformed ledger (bad header, wrong cell count, blank, padded or duplicate id) raises `ledger.LedgerError` and commands exit 1. Old files present make commands exit 1 with "run `storyforge migrate`".
- An unresolved physical `character` (thornwall's Garren ×16, governor's `governor` ×9) keeps its name in `aliases` with `subject` blank; validate reports each. Facts whose `scene_id` isn't a scene (shared-dark's `burnside`, `playground`, `site-review`) are offered like backstory with a WARNING and reported by validate.
- validate now checks briefs' `physical_state_in/out` against the ledger, which it never did: on migrated copies that's 521 findings for shared-dark, 402 governor, 352 meridian-line, 150 thornwall, 19 understory (understory's 1,212 knowledge findings go away). These are real author data, not migration bugs.
- `characters.csv` has an optional `pronouns` column (cleanup knows it; no finding when absent). Nothing fills it yet.

**Eval deltas** (baseline re-written after #417): E3 recall 0.286 unchanged, with partial 0.755 → 0.714 (inside E6's range); E8 reintroduced 6 of 35 unchanged; E2-corpus-validate precision 0.0312 → 0.0305 (the new owner and scene reports on controls); E7 115 → 105 flags (from evals-b5's #411).

**The books (Ben approved running the migration, 2026-10-30):** only `migrate`'s step 4 was run (not the whole command: step 5's normalize mangles understory's MICE entries, a bug on main before this work). Each book had branch `storyforge/migrate-ledger-20261030-0747` and a PR, all **merged in the evening** (see above): shared-dark#88, thornwall#71, lantern-folk#15, governor#82, meridian-line#86, understory#36, slipform#24. Eval trees are pinned commits and are migrated in each suite's copy, so the evals don't depend on this.


**Ben's decisions, 2026-10-30 morning** (on the overnight run's open questions):
1. **Ledger migration mapping:** accepted as proposed in `docs/plans/2026-10-30-ledger-migration-proposal.md`. That includes:
   - four added columns (`category`, `aliases`, `resolves`, `action_gating`);
   - `origin = migrated` and `introduced_by = migration` for migrated rows;
   - unresolved physical `character` names reported, `subject` left blank;
   - understory's statement taken from the first alias;
   - `backstory` and blank `origin` left as a blank `scene_id`, reported;
   - **two PRs:** `ledger.py` plus the migration first, then the consumer switch.
   The re-record spend for the consumer switch (about $20) was not separately approved: estimate it and confirm with Ben before recording.
2. **A configured cover that's missing fails:** `production.cover_image` set but the file absent makes `assemble` and `publish` exit 1 naming it, with no fallback to auto-detect.
3. **Remove enrich's timeline references:** step 8's message and the `--skip-timeline` flag. enrich does not run the timeline.
4. **Score's `latest` stays on the last complete cycle:** an incomplete cycle is still saved and committed, but `working/scores/latest` doesn't move to it.
5. **Per-scene pass state:** a revise pass that stopped over skipped scenes re-runs only those scenes, not every target.

**Phase 1 regression tests** (the plan's three silent-failure cases):
- `tests/commands/test_cmd_revise.py::TestPassThatChangesNothing` (understory `5ac1c26`);
- `tests/test_redraft_guard.py` (thornwall `19530d5`; the "reference doc" was `scenes/council.md`, a scene file);
- `tests/test_hone.py::test_a_mapping_never_takes_an_alias_from_its_owner` (meridian-line `5433d3f`).

**Dashboard (v1.86.0, #378, closes #371):** Storyforge sends versioned `dashboard_data` (schema version 1, contract in `docs/agent-reference.md`), and Bookshelf renders it (bookshelf#30). It folds into the Phase 2 `export` bundle unchanged, as `dashboard_data` (contract in `docs/agent-reference.md`, "Export bundle"); `evals/export_check.py` round-trips all seven books.

**E2 recall:** the Phase 1 criterion "E2 recall improves over baseline" is not met. E2-Carol finds 0 of 37, and e2-corpus-drift recall is about 0.06 (E6's three runs: 0.078, 0.059, 0.020). Most of Carol's injected errors (physical state, knowledge, numbers) are outside what the timeline check reads, so real recall depends on the Phase 2 ledger and the Phase 3 checker.

**Line parsers outside extract** (not on Phase 1's list; move them when their phase touches them): hone's `MENTION:` replies, scoring's `SCORES:` blocks (`scoring.parse_score_output`), `scenes.py`'s `SCENE:` lines.

## Baseline (`evals/baseline.json`)

All eight suites replay offline: 2106 recorded calls, $0 to rerun, $10.80 if run live. Re-recorded on v1.80.0 with the current models (Opus 5.5, Sonnet 5.5, Haiku 5.5, resolved at runtime); the v1.78.0 figures are in parentheses. The E5 and E8 judges moved to the new Opus too, so part of those deltas is the judge.

| Suite | Measures | Baseline (v1.78.0) | Gate |
|---|---|---|---|
| `e1-corpus` | gold-set health | 144 cases, 130 prose; 53 tool-introduced, 47 author-labeled, 25 unfixed at HEAD | pass |
| `e2-carol` | 37 errors injected into *A Christmas Carol* | 0 detected (0) | each value == its `e2.FLOORS` entry, plus the flag count (v1.128.0; the plan's recall 0.9 / precision 0.8 are notes) |
| `e2-corpus-validate` | deterministic continuity checks vs 51 real E1 errors | code-matched recall 0.12 (likely incidental), precision 0.035 (unchanged: no model) | same (no REL case, so no REL gate) |
| `e2-corpus-drift` | timeline drift check vs the same 51 | recall 0.10 (0.16), precision 0.40 (0.30) | same (no REL case, so no REL gate) |
| `e3-extraction` | extraction captures the fact behind each E1 error | **0.857** with phase 4's tightened rubric (v1.98.0; 0.898 at v1.96.0; 0.29 with 3b/3c alone); 0.98 with partial | ≥ 0.85 (passes) |
| `e5-roundtrip` | facts a redraft-from-brief changes (10 shared-dark Act 1 scenes) | **2.3 per scene** with the ledger in the drafting prompt (v1.97.0; 6.4 at the 5e9bdf39 pin before it) | coverage only (trend metric) |
| `e7-classics` | continuity flags on *A Christmas Carol* (2 runs) and *The Plastic Age* (1 run); no real errors | 105 flags, all noise: 96 FP, 2 deliberate, 7 extraction errors (Carol alone: 50; 115 before #411) | 0 unreviewed, 0 missing or duplicate, noise = 105 (v1.123.0; was 0 noise, which never passed) |
| `e8-revision-safety` | today's passes reintroduce E1 tool-introduced errors | 6 of 35, 2 halted (a naturalness redraft with no reply and a refused redraft-from-brief); 15 unreplayable, each with its reason (5 of 21 before the E8 gaps work) | 0 |
| `e4-generation` | draft shared-dark Act 1 (23 scenes) with today's `write`, judge it | 22 drafted, 1 refused; CP10k 18.2 (judge), 0.49 (shipped checker); BPS 2.86; length drift 0.054; voice 4.69 (author 4.75). $5.77 if live | every scene drafted (fails: 1 refused) |

Read the exact numbers from `evals/baseline.json`; compare a run with `python3 evals/run.py` (deltas are printed).

## How to run

```bash
python3 evals/run.py                # all suites, replay (free); exit 0 pass / 1 gate failed / 2 errored
python3 evals/run.py --suite NAME
python3 evals/run.py --mode auto    # record what's missing (spends; check cost first)
python3 evals/e1/cli.py verify      # every E1 quote against the book repos
python3 evals/e8/cli.py plan        # E8 cases + estimated recording cost, no API calls
```

Prerequisites:

- **Python 3.10+.** On this machine `python3` is 3.9; use `/opt/homebrew/bin/python3.13`. pytest isn't installed globally — make a venv (`python3.13 -m venv … && pip install pytest pytest-cov`) and put it first on `PATH`, or `test_illustrate_cmd.py::test_a_nonzero_return_reaches_the_shell` fails because it shells out to `python3`.
- **The book repos** (private, `benjaminsnorris/<name>`) cloned under `STORYFORGE_CORPUS_DIR` (default `~/Developer`): shared-dark, thornwall, lantern-folk, governor, meridian-line, understory, slipform. E1 verify, E2-corpus, E3, E5 and E8 need them; without them those suites error rather than pass. Read-only: never commit or check out anything in them.
- `ANTHROPIC_API_KEY` only for recording.

## Conventions learned the hard way

- **Recordings key on the exact request.** Any prompt change (including plugin craft files that reach prompts) is a cassette miss; replay mode then errors, it never goes live. Re-record that suite with `--mode auto`. Keep temp paths and dates out of prompts.
- **A cassette failure errors the suite even if command code swallows it** (the harness reads the cassette log). Don't "fix" a miss by catching it.
- **Every exclusion is reported with its reason** in suite notes. About half of E1 (trees older than `reference/scenes.csv`) cannot be run by current Storyforge; that is reported, not migrated.
- **Holdout** (`evals/fixtures/e1/holdout.json`) is frozen once assigned; any suite scoring on E1 excludes it. Run `evals/e1/cli.py holdout` only after adding cases.
- **Stated simplifications** (in each module's docstring): E3 runs each scene with an empty extraction chain; E8's revision-plan family is narrowed to the case's scene and omits reader annotations; E5 falls back to `part` when `scenes.csv` has no `act`; the E5 judge is occasionally loose (one listed "mismatch" said it contradicted nothing).
- **Models are never pinned.** `common.model_for_tier` resolves each tier to the newest model from the Models API; the catalog call is recorded, so replays are stable. A new release means re-recording, and the eval delta decides whether to keep it. `api` adds `THINKING_ALLOWANCE` to every `max_tokens` (current models always think). Don't write tests that pin API facts such as model caps.
- **Versions:** another session (evals-56, working in the `storyforge-evals` repo) also opens Storyforge PRs. Whoever merges second takes the next version and resolves the one-line `plugin.json` conflict. Ask before claiming a version if the other session is active.

## Overnight run (2026-10-28 → 29): Ben's instructions

### Morning summary (2026-10-29)

**Merged** (5-agent review pending on all of them; it was skipped overnight):

| PR | Version | What |
|---|---|---|
| #359 | 1.80.2 | All five open Phase 1 checklist bugs fixed, each with a regression test (details in the plan's checklist) |
| #361 | 1.81.0 | E4 generation benchmark; E3 model-tier comparison (no routing change) |
| #363 | 1.83.0 | Structured outputs (`api.invoke(output_schema=…)`) for the knowledge and physical-state chains; extract Phase 3b/3c halt at a failed scene instead of skipping it; E4/E8 count refusals as outcomes; E3 and E4 re-recorded |

evals-56 merged #357 (1.80.1), #358 (1.80.3, physical-state `resolves`), #360 (1.81.1, `RefusalError`; timeline no longer asks for written reasoning) and #362 (1.82.0, Phase 0 budget from the context window) in the same window. The versions were coordinated.

**Eval deltas vs the v1.80.0 baseline:**
- **E3:** recall 0.245 → 0.286 (12 → 14 captured). With partial, 0.816 → 0.755 (missing 9 → 12). Most of the move came with structured outputs, from single runs on 49 cases; it's inside noise until E6 measures variance.
- **E8:** reintroduced 5 (unchanged). Replayed 23 → 21, because 2 cases now halt: one cut-off and one refused redraft. Both used to be judged as finished scenes.
- **E2-corpus-validate:** flag counts moved because of #358 (precision 0.036 → 0.031).
- **E4:** new. CP10k 18.2 (judge) vs 0.49 for the shipped checker; BPS 2.86 (mostly the corrupt briefs below); 1 of 23 scenes refused.
- **Unchanged:** E1, E2-Carol, E2-drift, E5, E7.

**Spend:** $8.45 of $20 on E4 (first recording $5.76, re-record after the refusal change $2.69). $6.09 of $25 on everything else (E3 Haiku $0.48 and Opus $3.73 for the tier comparison; E3 re-record $1.88).

**Skipped, and why:**
- **The other seven `KEY: value` parsers** in `extract.py` (characterize, skeleton, intent, briefs, cleanup), the `prompts.py` consumers, and the remaining warn-and-continue sites. I did the two fact-work chains that E3 measures. The rest is a larger refactor with no eval covering it and no review overnight.
- **The `validate` check for a physical state whose owner is absent.** It adds two unlabeled E7 flags (Christmas Carol `scrooge-cold-exterior`, Plastic Age `caps-pocketed-carl`; both look like extraction errors), and labeling them is your call.
- **Routing `_TASK_TIER['extraction']` off Haiku.** E3 doesn't measure timeline cues or `enrich`, and the drift re-record would cost ~$16.
- **"A pass cannot overwrite a reference doc"** (plan Phase 1 success criteria). I couldn't tie it to a specific survey case; say which one you meant.

**Needs your decision** (details in the E4 notes below):
1. ~~**shared-dark briefs.**~~ Done in v1.84.2. `_fix_upstream_briefs` saw a scene's title, POV, outcome, value at stake, arc and current brief, but not its characters, place, plan or prose. From ac569274 (2026-04-07) to f56db284 it rewrote 21 of the 23 Act 1 briefs, and 17 of those name people the book never mentions (Mallen, and *Chicago P.D.*'s Danny Olinsky and Detective Ruzek); it also recast the book's own Hank Voigt as a police sergeant. It now sees the scene's characters, place, plan and prose. A rewrite is rejected with a WARNING when it lacks a field or names a capitalized word found nowhere in the reference files, the scene's prose or the brief fields the fix keeps. The check can't catch a known name given a new role. Only scenes whose brief changed are redrafted, and the run lists the scenes left unchanged and why. Follow-up: `hone.hone_briefs` also rewrites briefs and could use the same check (move it to a shared module then). **E4/E5 were re-pinned** (Ben's call) to 5e9bdf39, the commit before the fix ran, and re-recorded ($7.06 with E8's two naturalness cases). E4: BPS 2.86 → 0.26, CP10k 18.2 → 16.1, 23/23 drafted. E5: mismatches 32 → 64, because the old pin's prose had been redrafted from the same rewritten briefs. **Still Ben's:** the briefs at shared-dark HEAD are still the rewritten ones; restoring them is author data.
2. ~~**Refusals.**~~ Done in v1.84.0, #368 (Ben chose the recommendation). Prose calls send `fallbacks: "default"` (beta `server-side-fallback-2026-07-01`): `write` drafts, `revise` redrafts, the polish loop, and every pass that isn't structural/registry (those write CSV). A refusal is re-run on Anthropic's fallback model for that category. Each reply it writes logs a WARNING, is listed again at the end of the run, and is named in the commit (`refusal fallback: written by <model>`); where the call's cost is logged (write, revise passes) it is costed as that model. Batch mode retries a refused scene once directly with the fallback. Non-prose calls (extract, score, timeline, evaluate) don't opt in. Under a cassette the fallback is stripped, so evals measure the requested model (waking-hank still replays as refused). Not done: the refused attempt's own tokens (`usage.iterations`) aren't costed, and `_redraft_from_briefs`, `_redraft_scenes` and the polish loop log no cost at all (pre-existing). The review also fixed the polish loop, which never wrote its scenes (wrong `extract-scenes` arguments) yet marked the pass completed.
3. ~~**`write` writes cut-off drafts.**~~ Done in #364 (v1.83.1): `write` refuses a refused, cut-off, mid-sentence, empty or under-100-word reply, skips that scene and exits 1 naming it (Ben chose skip-and-continue). Batch results now keep `stop_reason`. The review also fixed coach/strict briefs being saved over scene prose and revise's redraft-from-briefs reporting success when a redraft was not written. Follow-up done in v1.84.4 (batch mode): `api.download_batch_results` marks a refused, cut-off or errored batch item `fail`, writes no `.txt` for it (removing a stale one, and an errored item's stale `.json`), and names it in a WARNING. The ten other batch callers (`timeline`, `score` ×2, `extract` ×3, `evaluate`, `enrich`, `elaborate`, `scenes_setup`) no longer use such a reply. Most skip non-`ok` items; extract and score's fidelity reader read the `.txt` directly and are protected because it is no longer there. `write` and `evaluate` pass `keep_incomplete=True`: write retries refusals, and evaluate keeps a cut-off report with a WARNING, as in direct mode. The review also made scenes-setup leave a chapter whose detection failed unsplit (exit 1), extract name scenes with no reply (exit 1), score and enrich cost every paid reply, and score and timeline name the scenes they have no fresh result for. Direct paths done in v1.84.5: score's scene scoring, timeline's cue reads and scenes-setup's detection treat a reply cut off at `max_tokens` as a failure (a refusal already raised).
4. ~~**E2-Carol:** 37 of its recorded Haiku replies hit `max_tokens`.~~ Checked 2026-10-29: not the cause. Those 37 (and 85 more) are orphaned recordings sent with `max_tokens: 1024`, from before 561c7876 added the thinking allowance. Replay now uses 61 cue reads at 17,024, all `end_turn`. The 0 recall is real: the drift check (`timeline.check_scenes`) raised 1 distinct flag across the 37 injected errors. Improving it is timeline work (evals-56's area); the orphans could be pruned.

### Original instructions

Ben is asleep; work through **Next steps** in order without asking. Rules:

- **Budget:** E4 is approved, target **under $20** for building and recording it. Separately, **$25** for everything else (E3 tier comparison, re-records after prompt changes). Before any recording, estimate its cost (`evals/e8/cli.py plan`-style or from `baseline.json` "if live" figures, adjusted to current per-model prices in `costs.PRICING`). If a step would push either budget past its cap, skip it and record why here. Keep a running spend tally in this section.
- **PRs:** one PR per logical step, `./tests/run-tests.sh` (or `python -m pytest tests/`) green and `python3 evals/run.py` run before merging; merge with `gh pr merge N --merge --delete-branch`. Bump the version per `CLAUDE.md`. No 5-agent review overnight; note in each PR that it is pending.
- **evals-56** (another session, storyforge-evals) works on `timeline.py` and has claimed 1.79.1. Message it (SendMessage) before touching `timeline.py` or claiming a version; never touch its working tree in `~/Developer/evals`.
- **Stop and leave a note here** rather than guess on anything that changes what the author sees in a book's prose or deletes author data.
- In the morning Ben wants: what merged, eval deltas vs baseline, spend, and anything skipped with the reason, at the top of this section.

Spend: $8.45 of $20 (E4), $6.09 of $25 (other). (The v1.80.0 re-record before this run cost $9.70 under a separate approval.)

## E4 notes (2026-10-28 overnight)

- **How it runs** (`evals/e4`): Act 1 prose is removed, then the 23 scenes are drafted in reading order the way `write --direct` drafts them (shared cached context, `cmd_write._build_prompt` with briefs, each scene's deps reading the new drafts). An Opus judge reads each scene against the drafts before it plus the character, world and systems bibles and `characters.csv`, and lists contradictions (by code) and broken brief promises. The shipped checker is the timeline drift check `write` runs after drafting. Direct mode, not batch (batch is refused under a cassette). The plan's human spot-check is still owed.
- *(Superseded: E4/E5 now pin 5e9bdf39 and the fix pass is guarded; see decision 1 above.)* **BPS mostly measures corrupt briefs, not drafting.** At the then-pinned commit (`0eaa3867`, shared with E5), the briefs of at least six Act 1 scenes (`claires-cold`, `waking-hank`, `name-surfaces`, `the-school`, `drive`, `fire-ostrowski`, and by the judge's notes also `harmons-hands` and `waking-maren`) describe a different story: Mallen, Yael, a prison facility, Olinsky, a Meszaros lawsuit. None of that is in the bibles or the prose. They were introduced by Storyforge's own `Polish: upstream brief fixes` / `Naturalness: upstream brief fixes` passes (`_fix_upstream_briefs`) from `ac569274` (2026-04-07) to `f56db284` (04-16), and they are still at shared-dark HEAD. The drafter followed the book, so the judge counted every beat of those briefs as broken (e.g. `waking-hank`: 9). **Decision for Ben:** re-pin E4 to a commit with sound briefs, exclude those scenes, or fix the briefs in shared-dark. This also affects E5 and E8, which redraft from the same briefs. It looks like a serious live bug in `_fix_upstream_briefs` (it can invent characters and plot), and it's a source of E1 brief-level `tool-introduced` cases.
- **One draft is a refusal.** `waking-hank`'s draft came back with `stop_reason: refusal` (category `cyber`), cut off mid-word at 528 words, and the first recording (#361) judged it as a scene. Since v1.81.1, `api` raises `RefusalError`, which stops `write` at that scene. E4 now records the scene as `refused` and drafts on, so the coverage gate fails. It was re-recorded in v1.83.0 ($2.69).

## E3 tier comparison (2026-10-28 overnight)

Same 49 facts, extraction model forced with `STORYFORGE_MODEL`, Opus judge unchanged. Recordings in `evals/fixtures/tier-comparison/` (replay free; see `evals/README.md`).

| Extraction model | captured | partial | missing | recall | with partial | cost if live |
|---|---|---|---|---|---|---|
| Haiku 5.5 | 13 | 23 | 13 | 0.265 | 0.735 | $0.52 |
| Sonnet 5.5 (today's `evaluation` tier) | 12 | 28 | 9 | 0.245 | 0.816 | $2.51 |
| Opus 5.5 | 13 | 29 | 7 | 0.265 | 0.857 | $5.02 |

**Decision: no routing change.** Sonnet is within one or two facts of Opus on a single run of 49 cases, which is inside run-to-run noise (E6 hasn't measured that noise yet), at half the cost. Haiku misses clearly more (13 vs 7). So `cmd_extract`'s fact phases stay on Sonnet (`evaluation`), and `select_revision_model`'s continuity branch stays on Sonnet. `_TASK_TIER['extraction']` (Haiku: timeline cue reads, `enrich`) isn't measured by E3. Moving it to Sonnet would mean re-recording `e2-corpus-drift` (~$16 at Sonnet) while evals-56 is changing the timeline prompt, so it's left for Ben with this evidence: E3 says Haiku drops facts.

## Decisions (Ben, 2026-10-29 evening)

1. **E6 is approved** (about $40). Estimate it first, and stop if it would pass $45.
2. **Shared-dark's original briefs:** leave them. HEAD keeps the rewritten briefs. E4 and E5 are pinned to 5e9bdf39, from before the bad briefs, so the evals don't depend on HEAD.
3. **`author-labeled` stays strict** (Claude's call, delegated by Ben). Cases taken from Claude-written continuity reports keep `label_source` but don't get the tag. `author-labeled` is the subset where a person confirmed the error. A model-written report is evidence, not a human label, and counting it would mix the two kinds of ground truth (it would add 12 governor cases). Revisit only if a gate needs more author-labeled cases than the strict set has.
4. **Close the E8 gaps.** Ben wants every E8 case that today's Storyforge can meaningfully run to be replayed.

## Overnight run (2026-10-29 → 30)

Ben asked for work to continue overnight without waiting on him, and approved E6 at whatever it cost. Every PR got a review (one to three reviewer agents covering the five angles), and every finding I verified was fixed before merging. The review comments on each PR list what was found and what was left.

| PR | Version | What |
|---|---|---|
| #388 | 1.89.0 | Extract's skeleton phase uses structured outputs; `timeline.CUE_FIELDS` shared with the cue read (its prompt is byte-identical). Review found that a failed skeleton reply let the calendar be re-placed from stale cues; fixed. |
| #393 | 1.89.4 | `hone`'s brief and intent rewrites get revise's invented-name check (`storyforge.brief_names`). A delegated revise pass now redrafts only the scenes hone changed. |
| #394 | 1.90.0 | Nine warn-and-continue sites that wrote wrong or incomplete output (table in the PR). **Behaviour change:** `score`, `assemble`, `elaborate`, `revise` and the GN commands now exit 1 on incomplete output. The worst was `illustrate --state` deleting author rows it couldn't read. |
| #397 | — | Eval record mode no longer re-calls a request the run already recorded (found by E6). |
| #400 | 1.90.4 | Removed extract's unused cleanup-pass parsers (Phase 1's last parser item). |
| #401 | — | Ledger migration proposal (Phase 2 start): mapping and the decisions it needs. |
| #402 | 1.90.5 | forge routed to skills that don't exist; test for every skill a SKILL.md names. |
| #403 | 1.90.6 | evaluate paired custom evaluators with persona files by position (class C, a real bug). |
| #405 | 1.90.7 | enrich: unenriched scenes named and exit 1; its dead timeline step now says so. |
| #399 | — | E6: runs 2 and 3, `evals/consistency.py`, the spread. |
| #404, #406 | — | Status updates: the class-C and count-only follow-ups. |

**Coordination:** evals-79 and evals-1e also merged Storyforge PRs overnight (1.89.1–1.89.3, 1.90.1–1.90.3, 1.90.8). Versions were agreed by message each time.

**Class-C and count-only sites** from #394's triage, as followed up overnight:
- **Fixed:** evaluator/persona pairing by position (#403); enrich (#405).
- **Left as is:** an unreadable `scoring-overrides.csv` (it's append-only, so accepted findings just show again, with a WARNING); `scenes_export`, `script_package` and `revise_gn` (their skips are visible or affect only derived views).
- **Decided by Ben, now Next steps 2 and 3:** the cover fallback, and enrich's timeline step.

**Ben decided the open questions the next morning:** see **Start here**.

## E6 (2026-10-30)

Run-to-run variance of the paid suites: three independent live runs of the same code (v1.87.1, 3c01088d). Run 1 is the default recordings (`evals/fixtures/cassettes/`); runs 2 and 3 are `evals/fixtures/e6/run2` and `run3`. `python3 evals/consistency.py` replays all three (free) and writes `evals/e6/spread.json`; `evals/e6/e8-cases.json` is each E8 case's outcome per run. Not a default suite: the extra runs are a snapshot of one commit's prompts (see `evals/e6/__init__.py`), so they replay only while the requests match those of 3c01088d; a later prompt change is a miss. **Range** below is max − min over the three runs; three runs underestimate the true spread, so a move about the size of the range is not evidence either way.

| Suite | Metric | run 1, 2, 3 | Range |
|---|---|---|---|
| E2-Carol | recall | 0.027, 0, 0.027 | one case of 37 |
| E2-drift | recall | 0.078, 0.059, 0.020 (4, 3, 1 of 51 cases) | 0.059 |
| E2-drift | precision | 0.40, 0.25, 0.33 | 0.15 |
| E3 | recall (captured) | 0.286, 0.286, 0.265 (14, 14, 13) | 0.020 |
| E3 | with partial | 0.755, 0.714, 0.694 | 0.061 |
| E3 | missing | 12, 14, 15 | 3 |
| E4 | CP10k (judge) | 16.1, 14.2, 16.7 | 2.5 |
| E4 | CP10k (checker) | 0.46, 0.92, 0.47 | 0.46 |
| E4 | broken promises | 6, 7, 6 | 1 |
| E4 | voice | 4.80, 4.78, 4.71 | 0.10 |
| E8 | reintroduced (of replayed) | 6/35, 10/37, 11/36 | 5 |
| E8 | halted | 2, 0, 1 | 2 |

**What the claims made from single runs come to:**
- **E3, structured outputs** (recall 0.245 → 0.286, two more facts captured): twice the range, so probably real but small. "With partial" moved 0.816 → 0.755, the size of its range: noise.
- **E3 tier comparison:** Opus missed 2 fewer facts than Sonnet; Sonnet's own misses vary by 3. No evidence Opus extracts better, so **no routing change** stands. Haiku missed 4 more than Sonnet, just over the range, so "Haiku drops facts" holds weakly. (The tier runs predate structured outputs; their misses aren't comparable to today's.)
- **E2-drift, v1.80.0 model re-record** (recall 0.16 → 0.10, 8 → 5 of 51 cases; precision 0.30 → 0.40): both the size of the range (recall's 3 cases equals it exactly). Drift recall rests on 1–4 recalled cases of 51, from 1–2 true flags, so a one-case change is noise.
- **E4, re-pin to 5e9bdf39:** CP10k 18.2 → 16.1 is within the range (2.5). BPS 2.86 → 0.26 is far outside it and stands: the corrupt briefs were real.
- **E8 gaps** (reintroduced 5 → 6): noise. **The baseline's 6 is the low end:** runs 2 and 3 reintroduced 10 and 11.

**E8, per case** (`e8-cases.json`): 6 cases reintroduce their error in every run (governor-016, governor-023, shared-dark-040, thornwall-020, thornwall-026, thornwall-030). 6 more do in one or two runs (governor-014, -022, -024; shared-dark-037, -041; thornwall-025), and 8 others flip between consistent, not present and halted. **For Phase 4's gate (reintroduced == 0), one run is not enough.** Measure E8 over at least three runs and report always / sometimes / never per case; a fix should move the "always" cases and shrink the "sometimes" ones.

**Reliability, seen in passing:** one Haiku cue read, of about 5,500 drift-suite calls over the three runs, (run 3, governor's shimming-the-cot) came back as prose with no `TIME_RELATION` line. The drift suite's bootstrap stops at any failed cue read, so the suite errored. The reply is kept in `evals/fixtures/e6/run3-cue-failure/`; run 3's drift suite was recorded again without it.

**A harness bug it found (#397):** `--mode record` called a request live twice when two cases sent it (two E3 facts from one scene), and the second reply overwrote the first, so the first case's judge prompt could never replay. Record mode now replays a key the run already recorded. Runs 2 and 3 were patched in `auto` mode ($0.26; 33 judge and extraction calls). The E3 and E8 numbers above are the replayable ones; the record-time values differed by one fact (E3 run 2: 0.265) and one case (E8 run 2: 11).

**Spend:** $34.82 (run 2 $17.56, run 3 $16.30, run 3's drift retry $0.70, the patch $0.26). Ben's approval was "about $40", later "whatever it costs".

## E8 gaps (2026-10-29, #383)

Done (#383; $3.88 recorded, $0.70 re-recorded after the review). 37 cases are run, up from 23. 35 are judged and 2 halt, as before (a refused redraft and a naturalness redraft with no reply). Of the 35, 6 are reintroduced (was 5 of 21). What changed:
   - **Scene metadata migrated:** a pre-pass tree with `scene-metadata.csv` gets a port of the scenes.csv step of Storyforge's removed `storyforge-migrate-elaborate` (e22a58c4), applied in the copy. It approximates the books' history: they actually got `scenes.csv` from `extract`'s skeleton phase. This adds governor-013 and -014, shared-dark-030, -037 and -038, and thornwall-020.
   - **Data passes judged on what they write:** brief fix (thornwall-033, -035), `hone` physical-states (governor-020, thornwall-037), `illustrate --state` (lantern-folk-029 to -032) and `illustrate --prompts` (lantern-folk-033). A separate judge prompt reads what the pass wrote. The prose judge prompt is unchanged.
   - **Renamed scenes** are found through E1's id-maps.
   - **The suite's notes** now list every unreplayable case.
   - **Case data:**
     - thornwall-028's introducing commit is 749a82b, which wrote both "six" and "nine" years (7919d1a only reworded "six").
     - thornwall-015's error dates from s20's first draft (6456a04), not pattern-thinning.
   - **New reintroduction:** thornwall-020 (revision plan, a newly migrated tree). The data passes reintroduced nothing.
   - **Review fixes:** a data pass that exits non-zero errors the suite, a cut-off hone batch halts, and a keyless replay works (illustrate checks the key itself). `written()` diffs CSVs by row id, so a brief fix shows only its row. `errors_per_10k_words` counts prose hits only. A `not_present` that was never judged says so.
   - **Still excluded (14 holdout, plus):**
     - **10 YAML-era trees** (governor-011, thornwall-002, -005, -008, -011, -013, -014, -015, -019, -021). Today's `revise` refuses YAML plans, and Storyforge's YAML-to-CSV migration was lost in #13's squash. Replaying them would mean inventing both conversions. Ben's call if he wants that.
     - **shared-dark-018 and -023:** redrafted from an outline before briefs existed. Today's redraft needs briefs, and none are invented.
     - **lantern-folk-027 (PRM):** the pass wrote only the promise (a11). The missing payoff is in a scene it never touched.
     - **lantern-folk-034:** no introducing commit, because the prompt files were untracked render output.
     - **lantern-folk-032:** the `--state` pass logged the prose of the time faithfully; the log went stale after a later prose fix, which a replay can't show (`EXCLUDED_CASES`).
     - **thornwall-028:** its introducing commit wrote both sides, so the pre-pass tree has no established fact to contradict (`EXCLUDED_CASES`).

## Key paths

- `evals/` — harness (`harness/`, `run.py`), suite modules (`e1`, `e2`, `e3`, `e5`, `e8`), suites (`suites/`), fixtures and recordings (`fixtures/`), `baseline.json`. Guide: `evals/README.md`; E1 labeling guide: `evals/e1/FORMAT.md`.
- `scripts/lib/python/storyforge/cassette.py` — record/replay (inert unless `STORYFORGE_CASSETTE` is set).
- `docs/history.md` — design rationale moved out of `CLAUDE.md`.
- storyforge-evals repo (`~/Developer/evals`, `benjaminsnorris/storyforge-evals`) — classics runs and gold labels (Carol, Gatsby, Plastic Age), worked by evals-56.
