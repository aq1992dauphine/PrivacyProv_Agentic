import copy
import json
import tempfile
import unittest
from pathlib import Path

from privacyprov.core.graph import ProvenanceGraph
from privacyprov.privacy.models import PrivacyConfig
from privacyprov.privacy.operation_policy import OperationPolicyConfig
from privacyprov.privacy.propagation_engine import PrivacyFacets, PrivacyPropagationEngine
from privacyprov_agentic.algebra import EffectiveAnnotationAlgebra
from privacyprov_agentic.audits import AuditIndex, QUERY_SUITE, expected_query
from privacyprov_agentic.common import ContractError, EvidenceError, canonical
from privacyprov_agentic.controllers import SCENARIOS, execute_scenario
from privacyprov_agentic.fixtures import load_policy, make_sources
from privacyprov_agentic.gold import manual_gold
from privacyprov_agentic.reconstruct import materialize, reconstruct
from privacyprov_agentic.reference import evaluate_reference
from privacyprov_agentic.runtime import BoundedRuntime


class SemanticsTests(unittest.TestCase):
    def setUp(self):
        self.p=load_policy();self.s=make_sources(4,7,self.p)

    def run_case(self,case='E4',sources=None,policy=None):
        p=policy or self.p;s=sources or self.s
        r=BoundedRuntime(s,p,run_id='unit_'+case)
        execute_scenario(r,case)
        return r,reconstruct(r.bundle(),minting=SCENARIOS[case]['minting'])

    def test_all_scenarios_and_manual_gold(self):
        for case in SCENARIOS:
            with self.subTest(case=case):
                r,a=self.run_case(case)
                ref=evaluate_reference(self.s,self.p,r.events)
                self.assertEqual(a['contributors'],ref['contributors'])
                self.assertEqual(a['final_cell_roots'],ref['final_cell_roots'])
                self.assertEqual(canonical(r.tables[r.final_id].rows),canonical(ref['rows']))
                for f in ('C','U','R','A'):
                    self.assertEqual(set(ref['final'][f]),set(manual_gold(case)[f]))
                    expected=ref['inherited'] if case=='E5' else ref['final']
                    self.assertEqual(set(a['final'][f]),set(expected[f]))

    def test_multiple_sizes_seeds_and_shuffled_right_rows(self):
        for n in (1,4,9):
            for seed in (2,7,31):
                for case in ('E1','E2','E7'):
                    with self.subTest(n=n,seed=seed,case=case):
                        s=make_sources(n,seed,self.p);r,a=self.run_case(case,sources=s)
                        ref=evaluate_reference(s,self.p,r.events)
                        self.assertEqual(a['contributors'],ref['contributors'])
                        self.assertEqual(a['final_cell_roots'],ref['final_cell_roots'])
                        self.assertEqual(a['final'],ref['final'])

    def test_read_is_not_contribution(self):
        _,a=self.run_case('E6')
        self.assertEqual(a['accessed_sources'],['D','N'])
        self.assertEqual(a['contributing_sources'],['D'])
        self.assertEqual(a['read_but_not_contributing'],['N'])
        self.assertEqual(a['final']['R'],['r_D'])

    def test_discarded_join_does_not_contaminate_output(self):
        r,a=self.run_case('E8')
        self.assertTrue(any(e['op']=='Join' for e in r.events))
        self.assertEqual(a['minting_witnesses'],[])
        self.assertNotIn('N',a['contributing_sources'])

    def test_risk_survives_projection_when_association_retained(self):
        r,a=self.run_case('E4')
        self.assertIn('reidentification_risk',a['final']['C'])
        self.assertEqual(a['final']['A'],['DPO'])
        self.assertEqual(len(a['minting_witnesses'][0]['retained_associations']),4)
        self.assertNotIn('sid',r.tables[r.final_id].columns)

    def test_association_scoped_policy_not_global_branch_taint(self):
        r=BoundedRuntime(self.s,self.p,run_id='drop_clinical')
        d=r.execute({'op':'Read','source':'D'})['handle'];n=r.execute({'op':'Read','source':'N'})['handle']
        j=r.execute({'op':'Join','left':d,'right':n,'on':['k']})['handle']
        y=r.execute({'op':'Project','input':j,'columns':self.p['base_columns']})['handle']
        r.execute({'op':'Save','input':y,'filename':'final.csv'})
        a=reconstruct(r.bundle());ref=evaluate_reference(self.s,self.p,r.events)
        self.assertEqual(a['final'],ref['final'])
        self.assertEqual(a['final']['R'],['r_D'])
        self.assertEqual(a['minted_categories'],[])

    def test_non_qi_join_does_not_trigger_this_specific_policy(self):
        _,a=self.run_case('E7')
        self.assertEqual(a['contributing_sources'],['D','N'])
        self.assertEqual(a['final']['R'],['r_D','r_N'])
        self.assertNotIn('reidentification_risk',a['final']['C'])
        self.assertEqual(a['final']['A'],['DPO','DataScientist'])

    def test_same_data_different_operations_can_have_different_annotations(self):
        r,a=self.run_case('E2');s,b=self.run_case('E7')
        self.assertEqual(r.tables[r.final_id].rows,s.tables[s.final_id].rows)
        self.assertNotEqual(a['final'],b['final'])

    def test_configured_and_scripted_execution_equivalence(self):
        for left,right in [('E1','E3'),('E2','E4')]:
            _,a=self.run_case(left);_,b=self.run_case(right)
            self.assertEqual(a['final'],b['final'])
            self.assertEqual(a['contributors'],b['contributors'])

    def test_all_candidate_and_original_only_ablations_differ(self):
        r,a=self.run_case('E3')
        bad=reconstruct(r.bundle(),contributor_mode='all_candidates')
        self.assertNotEqual(a['final']['R'],bad['final']['R'])
        r,a=self.run_case('E4')
        bad=reconstruct(r.bundle(),contributor_mode='original_only')
        self.assertNotEqual(a['final']['R'],bad['final']['R'])

    def test_no_minting_ablation_keeps_original_restrictions(self):
        _,a=self.run_case('E5')
        self.assertEqual(a['final']['U'],['research'])
        self.assertEqual(a['final']['R'],['r_D','r_N'])
        self.assertNotIn('reidentification_risk',a['final']['C'])
        self.assertEqual(len(a['suppressed_minting_witnesses']),1)

    def test_category_closure(self):
        _,a=self.run_case('E4')
        self.assertIn('privacy_risk',a['final']['C'])
        self.assertNotIn('privacy_risk',a['final']['C_explicit'])
        self.assertIn('sensitive_personal_data',a['final']['C'])

    def test_explicit_empty_permissions_remain_empty(self):
        alg=EffectiveAnnotationAlgebra(self.p)
        x={'C':[],'U':[],'R':[],'A':[]};y={'C':['health'],'U':['research'],'R':['r_N'],'A':['DPO']}
        z=alg.combine([x,y])
        self.assertEqual(z['U'],[]);self.assertEqual(z['A'],[])
        self.assertEqual(alg.mint(z,['reidentification_risk'],['DPO'])['A'],[])

    def test_missing_effective_facet_is_not_empty_permission(self):
        alg=EffectiveAnnotationAlgebra(self.p)
        with self.assertRaises(ValueError):alg.parse({'C':[],'R':[],'A':[]})
        with self.assertRaises(ValueError):alg.combine([])

    def test_original_engine_empty_intersection_defect_is_not_reused(self):
        original=PrivacyPropagationEngine(ProvenanceGraph(),PrivacyConfig(),OperationPolicyConfig())
        bad=original._combine_facets([PrivacyFacets(U=[],A=[]),PrivacyFacets(U=['research'],A=['DPO'])])
        self.assertEqual(bad.U,['research'])  # Regression characterization of supplied source.
        strict=EffectiveAnnotationAlgebra(self.p)
        good=strict._combine_facets([PrivacyFacets(U=[],A=[]),PrivacyFacets(U=['research'],A=['DPO'])])
        self.assertEqual(good.U,[]);self.assertEqual(good.A,[])

    def test_original_placeholder_does_not_determine_new_minting(self):
        original=PrivacyPropagationEngine(ProvenanceGraph(),PrivacyConfig(),OperationPolicyConfig())
        self.assertTrue(original._evaluate_minting_condition('join_on_identifier_or_quasi_identifier',[]))
        _,a=self.run_case('E7');self.assertEqual(a['minting_witnesses'],[])

    def test_reannotation_replaces_permissions_not_unions(self):
        alg=EffectiveAnnotationAlgebra(self.p)
        n=alg.graph.get_or_create_node('DatasetArtifact','x')
        alg.annotate(n,{'C':[],'U':['research','QA'],'R':[],'A':['DataScientist','DPO']},origin='first')
        alg.annotate(n,{'C':[],'U':[],'R':[],'A':[]},origin='second')
        self.assertEqual(n.props['privacy_roles'],[])
        self.assertEqual(n.props['privacy_usages'],[])

    def test_conflicting_permissions_deny_all(self):
        p=copy.deepcopy(self.p)
        p['source_governance']['D']['U']=['QA'];p['source_governance']['N']['U']=['research']
        p['source_governance']['D']['A']=['DataScientist'];p['source_governance']['N']['A']=['DPO']
        s=make_sources(4,7,p);_,a=self.run_case('E4',sources=s,policy=p)
        self.assertEqual(a['final']['U'],[]);self.assertEqual(a['final']['A'],[])

    def test_queries_read_exported_graph_not_gold(self):
        for case in ('E1','E4','E6','E7','E8'):
            r,a=self.run_case(case);materialize(r,a)
            graph=AuditIndex(json.loads(json.dumps(r.graph.to_json_dict())))
            ref=evaluate_reference(self.s,self.p,r.events)
            for qid,name,args in QUERY_SUITE:
                with self.subTest(case=case,qid=qid):
                    self.assertEqual(graph.query(name,r.final_id,**args),expected_query(name,ref,self.p,**args))

    def test_hidden_final_query_does_not_return_contributors(self):
        r,a=self.run_case('E4');materialize(r,a);idx=AuditIndex(r.graph.to_json_dict())
        self.assertEqual(idx.query('contributors',r.final_id,role='DataScientist'),{'status':'NOT_VISIBLE'})

    def test_graph_omits_raw_values_by_default(self):
        r,a=self.run_case();materialize(r,a)
        self.assertTrue(all('value' not in n.props for n in r.graph.nodes.values() if n.label=='DataCellArtifact'))

    def test_snapshots_require_explicit_export_opt_in(self):
        r,a=self.run_case()
        with tempfile.TemporaryDirectory() as d:
            r.export(Path(d),a)
            self.assertFalse((Path(d)/'sources.json').exists())
            self.assertTrue((Path(d)/'trace.json').exists())

    def test_source_versions_change_with_seed(self):
        s=make_sources(4,8,self.p)
        self.assertNotEqual(self.s['D'].version,s['D'].version)



class AdditionalEvidenceTests(unittest.TestCase):
    def test_join_key_policy_can_mint_without_retaining_key_as_value(self):
        p=load_policy();p['base_columns']=[c for c in p['base_columns'] if c!='k']
        s=make_sources(4,7,p);r=BoundedRuntime(s,p,run_id='no_final_key')
        execute_scenario(r,'E4');a=reconstruct(r.bundle());ref=evaluate_reference(s,p,r.events)
        self.assertEqual(a['final'],ref['final'])
        self.assertNotIn('quasi_identifier',a['inherited']['C'])
        self.assertIn('reidentification_risk',a['final']['C'])
    def test_final_exposure_does_not_claim_erasure_completion(self):
        p=load_policy();s=make_sources(4,7,p);r=BoundedRuntime(s,p,run_id='obligations')
        execute_scenario(r,'E4');a=reconstruct(r.bundle())
        self.assertIn('r_N',a['final']['R'])
        self.assertNotIn('deleted',a)
