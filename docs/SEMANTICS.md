# Implemented semantics and scientific scope

## Alignment with the authoritative bounded-step manuscript

The implementation retains the finite registered source set, finite allowed tools,
known rights, versioned artifacts, complete operation capture, known tool
semantics and final-output focus. The controller does not define privacy labels,
policies, output data values, filesystem paths or arbitrary programs.

`T_r` is a sequence of successful observed Read/Project/Join/Save events. Failed
proposals are kept in a separate attempt log. Every generated dataset has a new
identity plus a content-derived version. Source values are not needed in the
normal reconstruction trace; operation mappings and source annotations are.

The final contributor set is computed by following explicit cell-level
`wasDerivedFrom` edges from final output cells to source cells. `used` relationships
are retained for execution evidence, but do not by themselves establish a value
contributor. Join predicate cells are recorded in operator metadata. They are not
silently treated as retained-value contributors.

## Specific bounded operators

Project retains all input records and an ordered, non-empty subset of columns.
Join is a total, one-to-one, inner match on a registered key, preserving left record
identity and appending the registered right clinical field. Duplicate/null/unmatched
keys and overlapping clinical columns are rejected. This restriction makes
membership/control-dependent contribution outside the current experiment.

Rows in N are shuffled in fixtures; mappings must be established through actual
key matches, not dataframe row-position coincidence.

Save persists an existing dataset at an allowlisted relative location. The save
does not mint a new data contributor. The final schema is explicitly constrained.

## Inherited annotations

Effective source-cell annotations have all four keys C/U/R/A. C and R use union;
U and A use intersection over **all** contributors. An explicitly empty U/A set
means no permitted usage/role and remains empty. Missing effective annotation
fields are errors, not permissions. Category implication closure uses the original
PrivacyOntology. There is no attenuation in this implementation.

Synthetic fixtures use source-wide U/R/A and per-column C. The original framework
supports more granular asserted configurations, but this experiment does not
claim evaluation of every inheritance/override combination.

The default fixture marks the behavioural target `chall_behav` as health-related,
matching the supplied implementation's treatment of that column. This differs
from the simplified manuscript table in which alpha contains only biometric and
quasi_identifier. The base output here contains health as well. Enrichment's
scientifically relevant effects still include a new retention obligation, a
narrower purpose set, and minted linkage risk/access restriction. Update the
illustrative paper table to match the actual policy used in your experiment, or
supply and justify an alternative synthetic-only policy; never alter real source
labels merely to obtain the desired example.

## Minting policy: precise instantiation

The default policy is fixed before a run. It mints `reidentification_risk` when:

1. A recorded Join actually used a key whose registered category implies
   quasi_identifier; and
2. The final result retains, in a common record, a physiological value and the
   clinical value from that join's matched pair.

The evidence object names the executed join, registered policy/version, relevant
key semantics, final target and surviving association. The final allowed roles
are intersected with {DPO}. The additional category also entails privacy_risk
through the illustrative ontology.

**The target is the retained association represented in the final dataset**, not
an unconditional label on every object ever produced after a read. If a separate
enriched branch is discarded, it does not label the final projection of D. If a
projection removes all clinical values, the particular association condition no
longer applies. This is not attenuation of a general or dataset-wide access policy:
those policies would require their own explicit targets and persistence semantics.
The ordinary configured replay uses this same declared association policy.

Source obligations remain attached to whatever source values are actually
retained. A non-QI-key join does not trigger THIS policy, but is not thereby proved
safe. The implementation is not a re-identification attack detector, anonymity
assessment or GDPR compliance certifier.

## Evidence assumptions and error handling

Source annotations, registered schema semantics and the tool wrappers are trusted.
The reconstruction checks source/version bindings, successful event order,
complete output cell maps, join-key semantics, total match coverage, policy
identity, and final-save identity. Missing records raise EvidenceError; no output
is silently declared compliant. These checks are not a general adversarial log
integrity proof. The captured hash identifies a snapshot, not the authority of
who supplied it.

A6 means that the paper evaluates the final artifact, not that no intermediate
operation evidence is collected. Intermediate artifact identity/mappings are needed
to establish contributors and applicability of minted effects.

## Reference evaluation

`reference.py` independently executes the actual operation list using pandas and
computes source symbols without reading production `cell_map`, root sets or
minting witnesses. It supplies both aggregate and per-output-cell lineage
references. It shares the declared policy/specification, as any correct reference
must. Literal manual expectations in `gold.py` provide a second check for the
small default cases.

Equivalent configured and agent-selected executions are expected to match. Equal
output bytes alone do not imply equal annotations: E2/E7 illustrate different
executed key configurations under the specified policy.

## W3C PROV and application-specific terms

Reused terms include used, wasGeneratedBy, wasDerivedFrom and the user's
containsDR/containsRC schema. hasSubStepRun, MintingEvidence, mintedBy, appliesTo
and supportedBy are explicit application extensions. A minted evidence record is
generated by the annotation-reconstruction activity and links to the original
join responsible for the effect. The package does not claim a new PROV relation
or full PROV-AGENT/Flowcept implementation.

Only source data visible to this controlled workflow are in scope. LLM internal
attribution, pretraining provenance, external disclosure, persistent memory,
multi-agent delegation, arbitrary code execution and downstream model privacy
are excluded.
