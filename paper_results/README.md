# paper_results/ — the demonstration run of the paper

These files belong to the demonstration in Section 4 of the paper: the model
`examples/case_study_model.pnml`, 4 KPIs, 2 decision variables, 4 candidate
configurations × 30 replications, horizon 168 h, 95% confidence level.
`candidate_ranking.csv` contains the numbers of Table 2.

The files were written by this code on 25 November 2026 with the inputs
reported in the paper. The ranking, means, confidence intervals and weighted
scores are the same as in Table 2. The output of the original run was not
kept, so this run stands in for it.

| File | Step of the methodology | Content |
|---|---|---|
| `pnml_profile_validation.json` | check of *A* | result of the PNML-SPN profile check (12 places, 11 transitions, 29 arcs) |
| `model_metadata.json` | *A* → *M* | places, transitions, arcs, markings and distributions read from the PNML file |
| `model_interface.json` | *M* → Γ | the model summary: candidate KPIs, decision variables, resources, states, events |
| `decision_input_requirements.json` | Γ → *I*<sub>req</sub> | what the decision maker has to confirm or provide |
| `completed_decision_input.json` | *I* | the input chosen in the paper: KPIs with weights and directions, decision variables with values, experiment settings |
| `experiment_tuple_set_W.json` | *W* | one experiment tuple per candidate, with the seeds of all replications |
| `replication_results.csv` | *Y* | KPI values of every replication |
| `candidate_summary.csv` | *Y* | mean, median, standard deviation and 95% CI half-width per candidate and KPI |
| `candidate_ranking.csv` | *D*\* | normalised KPIs, weighted score and rank |

`python reproduce_paper.py` runs the experiment again from
`completed_decision_input.json` and compares the result with
`candidate_ranking.csv`.
