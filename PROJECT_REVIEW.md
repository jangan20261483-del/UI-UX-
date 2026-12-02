# HumbleNutri project map and implementation notes

## Purpose and current shape

HumbleNutri is a Python and Streamlit demonstration for dietitians exploring culturally tailored meal bundles. The repository is a complete small web UI, not a REST API or multi-tenant clinical record system. The runtime app consumes precomputed candidate recipes, calculates patient-specific constraints with the repository's existing equations, selects meal bundles with PuLP, and exports a workbook for inspection.

The application forms six-part daily bundles: breakfast, lunch main, lunch vegetable side, dinner main, dinner whole-grain side, and dinner vegetable side. The weekly display places three cooking bundles across the week and labels the other days as leftovers. Recipe titles and source data are predominantly English and focus on Latin American cuisines.

## File and module map

| Path | Responsibility |
|---|---|
| `Home.py` | Streamlit entry point, patient-condition form, demo preference profile choice, nutrient constraint display, LP bundle generation, weekly schedule and Excel download. |
| `constraints.py` | BMI and ideal-body-weight helpers; energy, protein, carbohydrate, sugar, saturated-fat, sodium and fiber constraints based on sex, age, body measurements, activity and selected conditions. |
| `optimize_LP.py` | PuLP integer-linear optimizer. It selects one recipe for each of six meal roles, maximizes the recipe recommendation score, observes nutrient and preparation-time bounds, and iteratively excludes prior choices to produce more bundles. |
| `utils.py` | Unit conversion, user-to-demo-profile mapping, display labels and small formatting helpers. |
| `pages/1_Get_Meal_Plan_Info.py` | Reads an exported workbook, summarizes a bundle and shows nutrient totals against exported thresholds. |
| `pages/2_Get_Recipe_Info.py` | Reads an exported workbook and displays one recipe's ingredients, directions and nutrient comparison. |
| `pages/3_About.py` | Explains the research demonstration, its workflow, limits and source references. |
| `modules/utils.py` | Offline data preparation helpers: HUMMUS tags, train/test splits, interaction filtering, deduplication, recipe filtering and RDN keyword lists. |
| `modules/labeling.py` | Offline semi-supervised recipe labeling using a neural classifier and incremental pseudo-labeling for cuisine and meal categories. |
| `modules/recommenders.py` | Offline collaborative-filtering experiments with BPR, BiVAE and LightGCN and ranking metrics such as MAP, NDCG and Recall@K. |
| `modules/aligning.py` | Offline RDN-guided recipe alignment using TF-IDF similarity against healthy/unhealthy ingredients and preparation terms; writes aligned candidate pickle files. |
| `final_target_items/*.pkl` | Precomputed serving-time candidate lists used by the app. |
| `images/HN_model.png` | Original architecture illustration referenced by the project description. |
| `requirements.txt` | Runtime dependencies for the Streamlit service and workbook export/import. |
| `packages.txt` | CBC solver package name for hosts that install OS packages. |
| `LICENSE` | Apache License 2.0 for the repository code; it does not determine rights for every upstream dataset or linked resource. |

## Candidate data inventory

The repository has 100 precomputed pickle files totaling 11,597,061 bytes. They represent five preference-profile identifiers (`159`, `1738`, `3958`, `7933`, and `26472`) and five thresholds (`5`, `10`, `15`, `20`, and `25`). Each profile/threshold set contains breakfast, whole-grain side, vegetable side, and main-dish candidate files. The original Home page hard-coded profile `3958`; the updated form lets the dietitian choose one of the five demo profiles.

The original recipe, review and embedding inputs referenced by the offline training code (for example `pp_recipes.csv`, `pp_reviews.csv`, `recipes_labeled.csv`, and `hummus_RecipeFT_embedding.npy`) are not present in this project directory. The web UI therefore serves the included precomputed candidate data and does not retrain the labeling or recommendation models.

The serving-time loader rejects pickle globals/classes and checks the candidate row shape. A static inspection with Python's `pickletools` found no `GLOBAL`, `STACK_GLOBAL`, `REDUCE`, `BUILD`, object-construction or extension opcodes in the 100 included files. This inspection parsed pickle opcodes only; it did not deserialize or execute the files.

## Nutrition and optimization behavior observed in source

The current constraint function computes an RMR-like estimate from ideal or adjusted ideal body weight, height and age, then multiplies it by one of five activity factors. It derives protein bands from activity, with a separate higher range for older adults or post-surgery recovery. Pre-diabetes changes the carbohydrate and sugar ceilings, high cholesterol changes the saturated-fat ceiling, and hypertension changes the sodium ceiling. These are the original repository's demo rules; this implementation work leaves them unchanged.

The LP selects one candidate in each meal role. It constrains daily energy to 75–100% of its calculated target; applies upper carbohydrate, fat, saturated fat, sugar and sodium bounds and lower/upper protein plus lower fiber bounds; applies role-specific preparation-time caps; and prevents repeated main and vegetable-side dishes within a bundle. It maximizes summed recommendation scores. The service calls the optimizer for each of the five included thresholds and presents up to six selected bundles.

These equations and constraints are implementation facts from this repository, not an independent clinical validation. Actual patient use requires a qualified dietitian to confirm suitability, food data, portion assumptions, condition-specific needs and cultural preferences.

## Web workflow changes made

- Added `app_utils.py` to validate workbook sheets and columns, normalize numeric fields, parse recipe literals with `ast.literal_eval`, and compute nutrient comparisons consistently.
- Replaced fixed imperial inputs with metric inputs and made the existing five demo preference profiles selectable. The profile is for recommendation preference only; the patient-specific nutrition values still come from the form.
- Changed file loading to use paths relative to the application directory and cached the packaged candidate data. Candidate pickle loading now rejects class/global object resolution, enforces a size limit and checks the row structure.
- Added a visible research/demo warning and a limitations/privacy guide. Local SQLite now stores patient profiles and per-patient recommendation snapshots. Excel files remain user-managed.
- Reworked both workbook pages to stop cleanly when a file is absent or invalid, show actionable validation messages, and display thresholds as caps or minimums rather than calling them generic daily values.
- Removed `eval()` and untrusted HTML rendering from recipe display. Workbook recipe fields are treated as data, validated and rendered as text.
- Updated runtime dependencies and added local Windows startup instructions. Training/model research dependencies are intentionally not required to run the serving UI.

## Remaining boundaries

- Local patient persistence and domestic public API adapters are implemented. Provider authentication remains pending; production accounts, role management and deployment are outside this local demo.
- A public deployment could receive health information. Do not enter identifiable patient information into a publicly hosted instance; hosting/session/log retention must be assessed by the operator.
- Demo preference profiles are not a substitute for recording an individual patient's food preferences, allergies or cultural requirements.
- The source code's Apache license does not automatically grant reuse rights for third-party data, recipes, images or linked documents.
- Runtime behavior was not executed as part of this work. Source inspection and data-opcode inspection are the evidence for these notes; deployment and clinical workflows remain unverified.
