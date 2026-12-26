# Module 1 extraction: findings from the end-to-end run

Found while running three drawings end to end: the bush (2.jpeg), the locknut (5.jpeg) and the
mounting block (C2P_TEST_001). Each issue reached Module 2.5 through the verified data. The
Module 1 code has **not** been changed. Module 2.5 only checks or works around these issues,
and says so in its generation notes.

| # | Issue | Drawing (what it says → what Module 1 stored) | What Module 2.5 does with it |
|---|---|---|---|
| 1 | A one-sided tolerance read as symmetric | Bush, `Ø51+0.1` → plus_minus upper +0.1, **lower −0.1** (verification v2). The drawing gives only +0.1, so the lower deviation is 0. | Nothing to detect; it was fixed by hand in verification (v3: lower 0). |
| 2 | Deviations typed as limits | Bush, `Ø60 h7` with `0 / −0.030` → `tol_type: "limits"`, upper 0, lower −0.03. These are deviations, not sizes. | The confirm gate reports `TOLERANCE_TYPE_SUSPECT`. For the bounding box, values like these are read as deviations. |
| 3 | A slot depth labelled as a length | Mounting block, the slot's depth `6` was extracted as `dim_type: "length"`. In the run's verified snapshot it is `depth` (`d20`), i.e. corrected in verification. | With `depth`, the depth is filled from the fact (`fill_depth`). The prompt also says how a slot is dimensioned. |
| 4 | A diameter not extracted as a dimension | Mounting block, `Ø10 H7 x 20 DEEP`: the Ø10 is only in the feature text. There is no diameter dimension, so the hole's size was not traceable. | Added by hand in verification (the `d-6a247678` dimension in the run's snapshot). |
| 5 | A tap drill extracted as a hole of its own | Mounting block, `2X M6x1.0-6H x 12 DEEP DRILL Ø5 x 15 DEEP`: the Ø5 tap drill was extracted as a separate hole. | A HOLE in the same callout as a thread is merged into the threaded hole, with a note. |
| 6 | A thread class stored as a tolerance of the thread | Mounting block, `6H` was stored as a tolerance fact pointing at the thread. 6H is the thread's tolerance class (already in the thread's `tol_class`), not a size tolerance. | The feature's class comes from the thread (`thread_class`). A tolerance fact like this would be attached to the threaded hole as a tolerance with no limits. It has to be removed in verification. |
| 7 | A bore size that is not on the drawing | Locknut, `Ø2.766-2.770 [70.26-70.35]` → dimension `d3` with **value 3.0 in = 76.2 mm**. No Ø76.2 (or 3.000") is drawn. The tolerance `t2` correctly says 2.766-2.770. | Not detected: 76.2 is a verified number, so the ID_BORE carries it. It must be fixed in verification (value 2.766). |

Also seen in this run: the bush's `N8` roughness is stored as `value: 8, unit: "um"`. N8 is an
ISO 1302 grade (Ra 3.2 µm), not 8 µm. Module 2.5 now converts N grades with the ISO 1302
table and keeps the "N8" text, but the stored value is still wrong for any other user of the
verified data.

## Suggested Module 1 fixes (not done)
1. Tolerances: when only one sign is written (`+0.1`, `−0.1`), store the other deviation as 0.
   Never mirror it.
2. Tolerances: two numbers next to a nominal (`0 / −0.030`, `+0.2 / +0.1`) are deviations
   (`plus_minus`). `limits` only when both numbers are sizes (`8.54-8.56`).
3. Dimensions: a depth written in a callout (`x 6 DEEP`, `↧6`) or a depth dimension in a
   section → `dim_type: "depth"`.
4. Dimensions: every `Ø` value in a feature callout (`Ø10 H7 x 20 DEEP`) also becomes a
   diameter dimension, linked to the feature (`feature_ref`).
5. Features: a drill in the same callout as a thread (`M6 … DRILL Ø5 x 15 DEEP`) is the thread's
   tap drill. Keep it in that callout, not as a hole of its own.
6. Threads: the class (6H, 2B) goes in the thread's `tol_class` only, with no tolerance fact.
7. Dimensions: on a dual-unit drawing, the value must be one of the numbers written
   (2.766 or 70.26), never a rounded or invented one (3.0).
8. Surface finish: an N grade stays `parameter: "N_grade"`, with the grade number in a field
   of its own. It is not an Ra value in µm.
