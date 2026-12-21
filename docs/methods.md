# Methods

Terminology: [glossary](glossary.md). Scientific and operational choices: [assumptions](assumptions.md).

The analysis asks whether morphological profiles of unseen related-compound groups resemble training compounds with the same annotation within a prespecified panel. The checked-in [configuration](../config.json) fixes the selection and model choices. No test score was used to choose classes or features.

## Selection and support gate

We start from raw annotated Level-3 well medians (middle values of the single-cell measurements in each well) in LINCS Pilot1, A549 cells, 48-hour exposure, upstream dose category 6. The fixed panel contains eight mechanism labels with at least six distinct InChIKey14 groups in the annotation table. Multiple-label and unannotated treatments are excluded explicitly; the snapshot retains all DMSO controls from the inspected plates.

The 72 features are a fixed panel of nine shape measurements and three intensity summaries for each of five channels in each of three object compartments. This reduces download and inspection burden; it does not reproduce the source study's full feature analysis. The paper reports 1,790 extracted measurements before later processing, which is a different stage from this selected panel. Neither variance nor labels were used to select this input panel.

The extracted snapshot has 410 treatment wells and 3,264 controls. One annotated group is absent at the chosen dose; another lacks three distinct replicate plates. After these gates, proteasome inhibitors have only five groups and fail the prespecified minimum of six. Their source rows stay in the input and audit but do not enter scoring. The remaining seven classes contain 76 groups. [Annotation](../results/annotation_audit.csv), [compound](../results/compound_audit.csv), and [class support](../results/class_support.csv) tables show each decision.

Grouping by InChIKey14 (the first 14 characters of a chemical connectivity identifier) keeps matching identities together across names, doses and replicates. This does not fully group chemical families or normalize salt forms. Related but distinct structures can remain on opposite sides of a split.

## Normalization and compound profiles

For each plate and feature, subtract the DMSO median and divide by 1.4826 times its median absolute deviation (MAD), the median distance from the median. The factor 1.4826 puts MAD on a standard-deviation scale for a normal distribution; it does not imply these features are normally distributed. At least twelve controls are required. A missing or effectively zero scale leaves that plate-feature missing; treated wells never supply its replacement scale. This assumes negative controls on the measurement plate are available at analysis time. It is not a simulation of acquiring data without controls.

Each compound-group profile is the featurewise median across its selected replicate wells. A group needs at least three distinct plates and at most 5% missing normalized entries. The [control audit](../results/control_audit.csv) also describes plate shifts relative to pooled controls, strictly as a diagnostic; pooled-control statistics are not used to transform predictive inputs. DMSO normalization is not a guarantee that positional or batch effects disappear. The source study identified fixed-position artifacts and used additional corrections ([Way et al., 2022](https://doi.org/10.1016/j.cels.2022.10.001)).

## Split and model fitting

Within each retained class, sort group identifiers, permute with seed 27182, allocate the floored 20% to test, another floored 20% to validation, and the remainder to training; each held-out portion has at least one group. At least three training identities per class are required. The resulting counts are 48/14/14. All input rows for a group inherit its one assignment.

Only training compound profiles determine which features pass missingness and variance checks, the medians used to fill missing values, and the means and standard deviations used for standardization. Validation chooses logistic inverse regularization strength C from 0.01, 0.1, 1, 10 and forest maximum depth from 2, 4; ties select the first, more regularized candidate. The forest has 150 trees and a fixed seed.

Models remain fitted on training data; no refit uses validation or test labels. A prior-only classifier supplies a baseline. No neural network is fitted because class support is small.

### Layout-only diagnostic

The layout diagnostic joins the recorded group assignments to the compound audit. It encodes each observed plate map and well position as a separate indicator and fits a logistic regression with C = 1 on the 48 training groups. The [indicator vocabulary](https://scikit-learn.org/stable/modules/generated/sklearn.feature_extraction.DictVectorizer.html) comes from training rows only. Unseen categories add no indicator. The audit requires exactly one assignment for every eligible group, including the 14 validation groups that remain outside this fit. A missing group or a prediction outside the training labels stops the comparison. It scores the 14 test groups and checks that the frozen comparison models used those same groups and annotations. This measures the predictive value of the recorded layout categories on this split. [Scores and class counts](../examples/layout-baseline/scores.json) · [Comparison chart](../examples/layout-baseline/comparison.png)

## Retrieval and denominators

Each test group queries the training gallery. The analysis removes its own InChIKey14 and every reference sharing any of its plate maps. If no reference or no same-label reference remains, it marks the query ineligible and keeps the exclusions in place.

Cosine similarity, the cosine of the angle between feature vectors, ranks the remaining profiles. Average precision (AP) treats a reference as relevant when it has the same annotation and groups tied scores through scikit-learn’s threshold-based calculation. Deterministic identity ordering resolves top-1 score ties. The [scikit-learn 1.8 definition](https://scikit-learn.org/1.8/modules/generated/sklearn.metrics.average_precision_score.html) weights precision by changes in recall. The random-order reference below assumes a complete ordering, so it is not a tie-adjusted null distribution.

For a gallery of size $`n`$ with $`m`$ positives, the random top-1 match probability is $`m/n`$. Expected average precision for a uniformly random complete ranking is

```math
\mathbb{E}[\mathrm{AP}] = \frac{H_n}{n} + \frac{(m-1)(n-H_n)}{n(n-1)}, \qquad n>1,
```

where $`H_n = \sum_{k=1}^{n} 1/k`$ is the $`n`$th harmonic number. The $`n=1`$ case is handled separately. These are chance references, not biological null tests. Macro F1, the equal-weight mean of class-specific harmonic means of precision and recall, weights retained classes equally; accuracy weights test groups equally.

Descriptive 95% percentile intervals resample fixed test-group outcomes 2,000 times. They omit uncertainty from training, choosing this split, measurement, annotations and chemical dependence. One test group represents 1/14 of overall accuracy. Per-class denominators are reported because some classes have only one test group.

## Interpretation

The source publication treats MOA labels as incomplete, context-sensitive annotations ([Way et al., 2022](https://doi.org/10.1016/j.cels.2022.10.001)). A class match is not proof of a direct molecular interaction. The fixed feature panel and one dose intentionally limit scope. [Metadata distribution](../results/metadata_distribution.csv) exposes shared plate maps in model evaluation; this is compound-held-out analysis, not an independent-laboratory test. See [references](references.md) for the evidence and [practical use](practical-use.md) for operational boundaries.
