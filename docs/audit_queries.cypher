// Parameters: $root (run-scoped final dataset uid), $role, $purpose, $source.
// The driver performs the visibility check before each non-visibility query.

// visibility
MATCH (y:PPXNode {ppx_uid:$root}) RETURN $role IN coalesce(y.privacy_roles,[]) AS visible;

// contributors
MATCH (y:PPXNode {ppx_uid:$root}) WHERE $role IN coalesce(y.privacy_roles,[]) MATCH (y)-[:containsDR]->()-[:containsRC]->(c:DataCellArtifact) MATCH (c)-[:wasDerivedFrom*0..]->(s:DataCellArtifact) WHERE s.is_source=true AND $role IN coalesce(s.privacy_roles,[]) RETURN collect(DISTINCT s.source_id) AS sources;

// sensitivity
MATCH (y:PPXNode {ppx_uid:$root}) WHERE $role IN coalesce(y.privacy_roles,[]) RETURN y.privacy_categories AS categories;

// minting_origin
MATCH (y:PPXNode {ppx_uid:$root}) WHERE $role IN coalesce(y.privacy_roles,[]) MATCH (w:MintingEvidence)-[:appliesTo]->(y) MATCH (w)-[:mintedBy]->(e:StepRun) RETURN e.key AS event_id,w.rule_id AS rule_id,w.policy_version AS policy_version ORDER BY event_id;

// purpose
MATCH (y:PPXNode {ppx_uid:$root}) WHERE $role IN coalesce(y.privacy_roles,[]) RETURN $purpose IN coalesce(y.privacy_usages,[]) AS permitted;

// retention
MATCH (y:PPXNode {ppx_uid:$root}) WHERE $role IN coalesce(y.privacy_roles,[]) RETURN y.privacy_erasures AS obligations;

// erasure_impact
MATCH (y:PPXNode {ppx_uid:$root}) WHERE $role IN coalesce(y.privacy_roles,[]) MATCH (y)-[:containsDR]->()-[:containsRC]->(c:DataCellArtifact) MATCH (c)-[:wasDerivedFrom*0..]->(s:DataCellArtifact) WHERE s.is_source=true AND s.source_id=$source AND $role IN coalesce(s.privacy_roles,[]) RETURN count(s)>0 AS affects_final,collect(DISTINCT s.privacy_erasures) AS obligation_lists;
