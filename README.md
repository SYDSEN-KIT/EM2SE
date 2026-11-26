# EM2SE – From Petri Net Models to Executable Simulation Experiments

<img width="260" align="left" alt="SYDSEN logo" src="assets/research_group_logo.png" />

<br>

>    **Short summary**  
>    This repository implements EM2SE (Executable Model-to-Simulation Experiment), the methodology of the EUROSIM 2026 paper *From Petri Net Models to Executable Simulation Experiments: A Model-Guided Methodology for Automated Experiment Design in Simulation-Based Digital Twins*.  
>    EM2SE automates the design of simulation experiments in a simulation-based digital twin (DT). It reads the machine-readable description of an executable DT model (here a PNML file of a stochastic Petri net), suggests the KPIs, decision variables and experiment settings the model offers, lets the decision maker confirm and complete them, and then generates, runs and ranks the experiments. A two-machine manufacturing line serves as the demonstration case.
<br><br>

---

## 1. Purpose and context

A simulation-based DT can test operational changes before they are made on the
real system. An executable model alone is not yet an experiment, though.
Someone has to decide which KPIs matter, which alternatives to compare, how
long to simulate, how many replications to run and how to rank the results.
Today this usually needs a simulation expert who knows the model.

EM2SE derives most of this from the model itself. It follows the chain

```
A  →  M + Γ  →  I_req  →  I  →  W  →  Y  →  D*
```

| Symbol | Meaning |
|---|---|
| *A* | machine-readable model description (a PNML file) |
| *M* | executable simulation model, built from *A* |
| Γ | human-readable model summary: candidate KPIs and decision variables, resources, states, events, stochastic parameters |
| *I*<sub>req</sub> | decision-input requirements: what the decision maker has to confirm or provide |
| *I* | completed decision-maker input: selected KPIs and weights, selected decision variables and values, experiment settings |
| *W* | experiment tuples *w = (M, d, T, n, R)*: model, candidate configuration, horizon, replications, seeds |
| *Y* | KPI results per replication, aggregated with confidence intervals |
| *D*\* | ranked set of candidate configurations |

<p align="center">
  <img width="760" alt="EM2SE methodology" src="docs/em2se_methodology.png" />
  <br><em>The EM2SE chain (Fig. 2 of the paper). The first and last stages are automated; the decision maker completes the input in between.</em>
</p>

The suggestions come from transparent rules on the element labels (Table 1 of
the paper): a place called "Finished products" becomes a throughput KPI, a
place with "down" or "failed" a downtime KPI, a resource place with
"available" or "standby" a capacity decision variable, and every timed
transition with a distribution a stochastic parameter that can be varied. Each
suggestion carries the rule that produced it. The decision maker stays in the
loop: suggestions are not decisions, and nothing runs until the decision maker
has selected the KPIs, weights, decision variables and settings.

EM2SE works in the analysis layer of the data-driven DT framework of
Friederich et al. (2022), after the model has been extracted. It extends our
WSC 2026 methodology, which starts from structured decision-maker input *I*
([DT-Decision-Support-Experiments](https://github.com/SYDSEN-KIT/DT-Decision-Support-Experiments)),
with the step before it: deriving *I*<sub>req</sub> from the model file.

<p align="center">
  <img width="560" alt="DT framework of Friederich et al." src="docs/dt_framework.png" />
  <br><em>Simplified DT framework of Friederich et al. (2022) and Lazarova-Molnar (2024) (Fig. 1 of the paper). EM2SE sits in the analysis component (blue).</em>
</p>

**The demonstration.** The paper shows EM2SE on a PNML model of a two-machine
production line with failures and a shared repair technician (section 7). It
shows that the chain works end to end on one model; it is not an evaluation
across many models. The code itself is not tied to this model: any PNML file
that follows the supported profile (section 5.2) can be uploaded.

---

## 2. How the code implements the methodology

| Step (paper) | Where in the code |
|---|---|
| *A*: check that the PNML file can be parsed and run | `pnml_profile_validator.py` |
| *A* → *M*: parse PNML, build the PySPN model | `parse_pnml_to_spn_and_metadata` in `pnml_to_decision_schema.py` |
| *M* → Γ: label rules, candidate KPIs and decision variables | `infer_place_role`, `infer_transition_role`, `extract_model_interface` in `pnml_to_decision_schema.py` |
| Γ → *I*<sub>req</sub> | `generate_decision_input_requirements` in `pnml_to_decision_schema.py` |
| *I*: decision maker completes the input | "Run Experiment" form in `app.py` (saved as `completed_decision_input.json`) |
| *I* → *W*: candidates (all combinations of the selected values), common seeds | `generate_experiment_tuples.py` |
| *W* → *Y*: run PySPN, read the KPIs from the simulation protocol, mean / median / std / CI | `run_experiment_plan`, `summarize_results` in `run_pyspn_experiment.py` |
| *Y* → *D*\*: min-max normalisation, weighted score, ranking | `rank_candidates` in `run_pyspn_experiment.py` |

All files are in `dt_experiment_generator/`. `run_pipeline` in
`pnml_to_decision_schema.py` runs the steps up to *I*<sub>req</sub> and writes
their output as JSON; `execute_experiment_pipeline` in
`run_pyspn_experiment.py` runs the steps from *W* on.

---

## 3. Project structure

```text
EM2SE/
├─ dt_experiment_generator/
│  ├─ app.py                          # Streamlit app: upload, validation, model summary, experiment form, results
│  ├─ pnml_to_decision_schema.py      # PNML parser, label rules, model summary Γ, requirements I_req
│  ├─ pnml_profile_validator.py       # checks the PNML file against the supported profile
│  ├─ generate_experiment_tuples.py   # candidates and experiment tuples W
│  └─ run_pyspn_experiment.py         # runs W in PySPN, KPIs, confidence intervals, ranking
├─ reproduce_paper.py                 # re-runs the demonstration of the paper and checks the numbers
├─ examples/
│  ├─ case_study_model.pnml           # the model used in the paper
│  └─ manufacturing_line_maintenance_demo.pnml   # a larger line (three machines, preventive maintenance)
├─ paper_results/                     # inputs and results of the paper run (see paper_results/README.md)
├─ components/                        # bundled, modified copy of PySPN (see components/README.md)
├─ docs/                              # images used in this README
├─ assets/                            # logos shown in the app
└─ requirements.txt
```

Files written while running (`output/`, `streamlit_output/`, `runs/`) are
ignored by git.

---

## 4. Installation & running the app

### 4.1. Prerequisites

- Python ≥ 3.10 (tested with 3.11.9 on Windows 11)
- `pip`

The process flow view is drawn in the browser, so no Graphviz installation is
needed.

### 4.2. Installation

```bash
git clone https://github.com/SYDSEN-KIT/EM2SE.git
cd EM2SE

python -m venv .venv
source .venv/bin/activate        # Windows (Git Bash): source .venv/Scripts/activate
                                 # Windows (PowerShell): .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 4.3. Run the application

Start the app from the repository folder (it looks for `assets/` and
`components/` there):

```bash
streamlit run dt_experiment_generator/app.py
```

Then open http://localhost:8501 in your browser.

---

## 5. Usage

### 5.1. Walking through the app

Upload a PNML file (for example `examples/case_study_model.pnml`) and click
**Parse PNML and Generate Decision Input Requirements**. The app then offers
six views:

- **Validation**: whether the file fits the supported profile, with the
  number of places, transitions, arcs, stochastic parameters, candidate KPIs
  and candidate decision variables. Errors and warnings are listed below.
- **Process Flow View**: the Petri net drawn from the parsed file, to check
  that the model is the one you expect.
- **Model Summary**: the model summary Γ. Every candidate KPI is shown with its
  source element, how it is measured, the suggested direction (maximise,
  minimise or context-dependent) and the rule that produced it; every
  candidate decision variable with its current value or distribution.
- **Decision Input Requirements**: *I*<sub>req</sub> as JSON, also for download.
- **Run Experiment**: the form in which the decision maker completes the input
  (see below), and afterwards the results.
- **Raw Metadata**: everything the parser read from the file.

<p align="center">
  <img width="760" alt="Validation view" src="docs/app_validation.png" />
  <br><em>Validation view for the model of the paper: 12 places, 11 transitions, 29 arcs, 21 candidate KPIs and 10 candidate decision variables.</em>
</p>

<p align="center">
  <img width="760" alt="Process flow view" src="docs/app_process_flow.png" />
  <br><em>Process flow view generated from the PNML file.</em>
</p>

<p align="center">
  <img width="760" alt="Model summary view" src="docs/app_model_summary.png" />
  <br><em>Model summary Γ: each candidate KPI with its source, measurement, suggested direction and the reason for the suggestion.</em>
</p>

In **Run Experiment** the decision maker:

1. **selects KPIs**, sets their direction and gives each a weight (the
   weights are rescaled to sum to 1);
2. **selects decision variables** and their values: a set of capacities for a
   resource place (for example 1 and 2 technicians), or a JSON list of
   alternative distributions for a timed transition. Every combination of
   values becomes one candidate configuration. Selecting no decision variable
   runs the model as it is;
3. checks the **simulation settings**: horizon (default 168 hours),
   replications (default 30) and confidence level.

**Generate W and Run PySPN Experiment** then builds the experiment tuples,
runs all replications and shows the ranking, the summary per candidate and the
result of every replication. All inputs and results can be downloaded (JSON
and CSV) and are also written to `streamlit_output/`.

<p align="center">
  <img width="760" alt="Run experiment form" src="docs/app_run_experiment.png" />
  <br><em>Run Experiment view with the settings used in the paper.</em>
</p>

<p align="center">
  <img width="760" alt="Ranked candidates" src="docs/app_results.png" />
  <br><em>Results of the paper experiment: 4 candidates × 30 replications, ranked by weighted score.</em>
</p>

### 5.2. Preparing your own PNML file

The parser accepts PNML files that describe an executable stochastic Petri
net for PySPN:

- places with readable names and initial markings;
- transitions with readable names, marked `type="T"` (timed) or `type="I"`
  (immediate);
- a distribution for every timed transition, either nested
  (`<distribution><type>expon</type><parameters><a>0</a><b>48</b></parameters></distribution>`)
  or as attributes (`distribution="expon" a="0" b="48"`);
- weights for competing immediate transitions where needed;
- arcs that are input, output or inhibitor arcs.

The suggestions depend on the labels. Names such as `p1` or `t3` give a
correct model summary but no useful KPIs or decision variables. The label
rules are in `infer_place_role` and `infer_transition_role` in
`pnml_to_decision_schema.py`.

**Distribution parameters** are passed to `scipy.stats` in PySPN's order. For
an exponential distribution `a` is the location (normally 0) and `b` the
mean; for a triangular distribution `a` is the position of the mode between 0
and 1, `b` the minimum and `c` the width. The full table is in
[components/README.md](components/README.md). Alternatives for a stochastic
decision variable use the same format, for example
`[{"type": "expon", "a": 0, "b": 48, "c": 0}, {"type": "expon", "a": 0, "b": 96, "c": 0}]`.

### 5.3. Without the app

The steps can also be called from Python; `reproduce_paper.py` is a short
example that runs the whole chain with a stored decision-maker input.

---

## 6. Reproducing the paper results

```bash
python reproduce_paper.py
```

The script parses `examples/case_study_model.pnml`, takes the decision-maker
input of the paper from `paper_results/completed_decision_input.json`,
generates the 4 × 30 experiment tuples, runs them and compares the ranking
with `paper_results/candidate_ranking.csv`. It takes about 7 minutes on a
laptop and ends with `Same ranking as the paper: True` when every number
matches. The output goes to `runs/paper_reproduction/`.
`python reproduce_paper.py --reps 3` is a quick test of the setup; it runs
fewer replications and skips the comparison.

The same experiment can be made in the app with the inputs listed in
section 7.

Replication *i* uses seed 1000 + *i* for every candidate (common random
numbers). Identical numbers need the bundled `components/` and compatible
NumPy/SciPy random generators; much newer or older versions may give slightly
different numbers.

---

## 7. The demonstration case: one technician or two?

**Model** (`examples/case_study_model.pnml`). A serial line with two machines
and one repair technician; time is in hours.

- Parts arrive in a raw-part buffer with exponential interarrival times
  (mean 1.5 h). Machine 1 processes one part at a time and passes it to an
  intermediate buffer; Machine 2 takes parts from there and turns them into
  finished products. Processing times are triangular, between 1 and 3 h.
- While processing, a machine can fail (exponential, mean 48 h for Machine 1
  and 60 h for Machine 2); the part in process is lost. The failed machine
  waits in its *down* place until the technician is free, then the repair
  starts (triangular, 2–8 h for Machine 1, 3–10 h for Machine 2). After the
  repair the machine and the technician are available again.
- "Machine 1 down" and "Machine 2 down" therefore measure the time a failed
  machine waits for a technician, not the repair itself.

**Decision problem.** Machine 1 has recently been failing more often. The
production manager wants to know whether one technician is still enough or a
second one should be provided, and how this affects output, downtime and the
intermediate buffer.

**Decision-maker input** (chosen from 21 candidate KPIs and 10 candidate
decision variables):

| KPI | Direction | Weight |
|---|---|---|
| `final_tokens_in_Finished products` | maximise | 0.5 |
| `time_in_Machine 1 down` | minimise | 0.2 |
| `time_in_Machine 2 down` | minimise | 0.2 |
| `average_tokens_in_Intermediate buffer` | minimise | 0.1 |

Decision variables: `Technician available_capacity` ∈ {1, 2} and the time to
failure of Machine 1 ∈ {Exp(mean 48 h), Exp(mean 96 h)}, so 2 × 2 = 4
candidates. Horizon 168 h, 30 replications, 95% confidence level: 120
simulation runs.

**Result** (Table 2 of the paper):

| Rank | Technicians | Mean time to failure, Machine 1 | Finished products (mean ± 95% CI) | Weighted score |
|---|---|---|---|---|
| 1 | 2 | 96 h | 72.9 ± 2.1 | 0.90 |
| 2 | 1 | 96 h | 72.8 ± 2.1 | 0.63 |
| 3 | 2 | 48 h | 69.9 ± 2.2 | 0.58 |
| 4 | 1 | 48 h | 69.3 ± 2.3 | 0.15 |

The ranking table in the app shows the weighted score, every KPI mean with its
confidence interval, and the normalised KPI values behind the score.

---

## 8. Current limitations

- The label rules only recognise descriptive names in English. Abbreviated
  or domain-specific labels give fewer or no suggestions; the decision maker
  then has to select and correct them by hand.
- Two kinds of decision variables are extracted: capacities of resource
  places and distributions of timed transitions. Policies such as dispatch
  rules or maintenance schedules cannot be read from PNML and are not
  supported.
- Replications run one after another, which gets slow for large candidate
  sets.
- The warm-up period is stored with the experiment but not removed from the
  KPIs. Constraints are part of the input structure but are not evaluated.
- The confidence interval uses the normal quantile 1.96 for every confidence
  level, so choosing 0.90 or 0.99 still gives a 95% interval.
- The weighted score scales each KPI between the best and the worst
  candidate. Scores therefore change when candidates are added or removed,
  and a KPI on which all candidates are equal adds the same amount to every
  score.

---

## 9. Troubleshooting

- *Port 8501 already in use*: `streamlit run dt_experiment_generator/app.py --server.port 8502`
- *Logos are missing in the app header*: start the app from the repository
  folder, not from `dt_experiment_generator/`.
- *"Alternative distributions must be a valid JSON list"*: use double quotes
  and square brackets, as in the example shown in the empty field.
- *All replications of a candidate give the same value*: check the
  distribution parameters. An exponential written with the mean in `a` and
  `b = 0` has no randomness (see section 5.2).

---

## 10. Citations

The code belongs to the paper "From Petri Net Models to Executable Simulation
Experiments: A Model-Guided Methodology for Automated Experiment Design in
Simulation-Based Digital Twins" by Ohad Daniel and Prof. Sanja
Lazarova-Molnar. Please cite it as follows if you refer to or extend this
work:

> O. Daniel and S. Lazarova-Molnar, "From Petri Net Models to Executable Simulation Experiments: A Model-Guided Methodology for Automated Experiment Design in Simulation-Based Digital Twins," 12th Federation of European Simulation Societies Conference (EUROSIM 2026), *Procedia Computer Science*, 2026. ([ResearchGate](https://www.researchgate.net/publication/413676908_From_Petri_Net_Models_to_Executable_Simulation_Experiments_A_Model-Guided_Methodology_for_Automated_Experiment_Design_in_Simulation-Based_Digital_Twins))

EM2SE builds on our earlier methodology:

> O. Daniel and S. Lazarova-Molnar, "From Decision-Maker Requirements to Executable Simulation Experiments for Digital Twin Decision Support," accepted for presentation at the Winter Simulation Conference (WSC), 2026. ([ResearchGate](https://www.researchgate.net/publication/413676900_From_Decision-Maker_Requirements_to_Executable_Simulation_Experiments_for_Digital_Twin_Decision_Support), code: https://github.com/SYDSEN-KIT/DT-Decision-Support-Experiments)

and on the DT framework of:

> J. Friederich, D. P. Francis, S. Lazarova-Molnar, and N. Mohamed, "A framework for data-driven digital twins of smart manufacturing systems," *Computers in Industry*, vol. 136, 103586, 2022.

> S. Lazarova-Molnar, "A Vision for Advancing Digital Twins Intelligence: Key Insights and Lessons from Decades of Research and Experience with Simulation," in *Proceedings of the 14th International Conference on Simulation and Modeling Methodologies, Technologies and Applications (SIMULTECH)*, pp. 5–10, 2024.

The simulation engine is PySPN:

> J. Friederich, A. Khodadadi, and S. Lazarova-Molnar, "PySPN: A Python library for stochastic Petri net modeling, simulation, and event log generation," *SIMULATION*, vol. 102, no. 1, pp. 59–73, 2026. https://doi.org/10.1177/00375497251343625

---

## 11. License

GNU General Public License v3.0 (see `LICENSE`), the same license as PySPN,
which is bundled in `components/`. The KIT and SYDSEN logos in `assets/` and
the two figures from the paper in `docs/` are not covered by this license.
