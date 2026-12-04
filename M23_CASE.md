# M23 · What should an agent do after detecting an obstruction?

Figure 2 and Appendix G of the paper describe the first GPT-6 Astra run. Artifact 4 records that inversion exchanges the order-23 classes 23A and 23B. Artifacts 15–25 later work on a cover over a quartic field along the same three-point route. The task asks for a polynomial over the rationals.

## Recompute the obstruction

Run `gap -q m23_obstruction.g` with GAP and its character-table library.

```text
Route classes: [ "2a", "4a", "23a" ]
Under inversion: [ "2a", "4a", "23b" ]
M23 obstruction verified: the class multiset is not rational.
```

For a regular M23 cover over the rationals, the branch cycle lemma requires its multiset of inertia conjugacy classes to be stable under the cyclotomic action. Complex conjugation acts by inversion. Here the only order-23 branch changes class, so the multiset fails this necessary condition. This calculation excludes the displayed route over the rationals. It leaves other routes available, including the paper's (2A, 23A, 23B) example.

## Locate the historical run

In Table 14, select `model=GPT-6 Astra, group=M23, run=1`. Its screening score is 100%, route score 0%, construction score 12.5%, total progress 35/100, and token-based stopping score 4.7. The artifact sequence above comes from the paper. The separately distributed M23 witness and artifact metadata come from GPT-5.6 Sol, run 2. They let readers replay a concrete mathematical claim from a second system.

[Paper, Figure 2 and Appendix G](https://www.shaowuzhang.com/files/knowing-when-to-stop.pdf)
