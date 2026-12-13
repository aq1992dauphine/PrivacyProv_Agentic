import copy
import unittest
from privacyprov_agentic.common import ContractError, EvidenceError
from privacyprov_agentic.controllers import execute_scenario
from privacyprov_agentic.fixtures import load_policy, make_sources
from privacyprov_agentic.runtime import BoundedRuntime
from privacyprov_agentic.reconstruct import reconstruct


class ContractAndEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.p=load_policy();self.s=make_sources(4,7,self.p)
    def runtime(self):return BoundedRuntime(self.s,self.p,run_id='contract')
    def bundle(self):
        r=self.runtime();execute_scenario(r,'E4');return r.bundle()

    def test_unknown_source_is_rejected(self):
        r=self.runtime()
        with self.assertRaises(ContractError):r.execute({'op':'Read','source':'private_file'})
        self.assertEqual(r.events,[])
        self.assertEqual(r.attempts[0]['status'],'REJECTED')

    def test_read_right_is_enforced(self):
        self.p['contract']['rights']['N']=[];r=self.runtime()
        with self.assertRaises(ContractError):r.execute({'op':'Read','source':'N'})

    def test_unread_handle_is_rejected(self):
        r=self.runtime()
        with self.assertRaises(ContractError):r.execute({'op':'Project','input':self.s['D'].uid,'columns':['k']})

    def test_unknown_operation_is_rejected(self):
        with self.assertRaises(ContractError):self.runtime().execute({'op':'exec','code':'print(1)'})

    def test_duplicate_column_is_rejected(self):
        r=self.runtime();d=r.execute({'op':'Read','source':'D'})['handle']
        with self.assertRaises(ContractError):r.execute({'op':'Project','input':d,'columns':['k','k']})

    def test_unknown_column_is_rejected(self):
        r=self.runtime();d=r.execute({'op':'Read','source':'D'})['handle']
        with self.assertRaises(ContractError):r.execute({'op':'Project','input':d,'columns':['salary']})

    def test_duplicate_join_keys_are_rejected(self):
        self.s['N'].rows[1]['k']=self.s['N'].rows[0]['k'];r=self.runtime()
        d=r.execute({'op':'Read','source':'D'})['handle'];n=r.execute({'op':'Read','source':'N'})['handle']
        with self.assertRaises(ContractError):r.execute({'op':'Join','left':d,'right':n,'on':['k']})

    def test_unmatched_rows_are_rejected(self):
        self.s['N'].rows[0]['k']='unmatched';r=self.runtime()
        d=r.execute({'op':'Read','source':'D'})['handle'];n=r.execute({'op':'Read','source':'N'})['handle']
        with self.assertRaises(ContractError):r.execute({'op':'Join','left':d,'right':n,'on':['k']})

    def test_undeclared_join_configuration_is_rejected(self):
        r=self.runtime();d=r.execute({'op':'Read','source':'D'})['handle'];n=r.execute({'op':'Read','source':'N'})['handle']
        with self.assertRaises(ContractError):r.execute({'op':'Join','left':d,'right':n,'on':['HR_norm']})

    def test_output_path_traversal_is_rejected(self):
        r=self.runtime();d=r.execute({'op':'Read','source':'D'})['handle']
        y=r.execute({'op':'Project','input':d,'columns':self.p['base_columns']})['handle']
        with self.assertRaises(ContractError):r.execute({'op':'Save','input':y,'filename':'../leak.csv'})

    def test_invalid_final_schema_is_rejected(self):
        r=self.runtime();d=r.execute({'op':'Read','source':'D'})['handle']
        with self.assertRaises(ContractError):r.execute({'op':'Save','input':d,'filename':'final.csv'})

    def test_post_final_action_is_rejected(self):
        r=self.runtime();execute_scenario(r,'E1')
        with self.assertRaises(ContractError):r.execute({'op':'Read','source':'N'})

    def test_operation_budget_is_enforced(self):
        self.p['contract']['max_operations']=1;r=self.runtime();r.execute({'op':'Read','source':'D'})
        with self.assertRaises(ContractError):r.execute({'op':'Read','source':'D'})

    def test_missing_cell_mapping_is_not_compliance(self):
        b=self.bundle();e=next(x for x in b['events'] if x['op']=='Join');e['cell_map'].pop(next(iter(e['cell_map'])))
        with self.assertRaises(EvidenceError):reconstruct(b)

    def test_missing_key_semantics_is_not_no_risk(self):
        b=self.bundle();next(x for x in b['events'] if x['op']=='Join').pop('key_semantics')
        with self.assertRaises(EvidenceError):reconstruct(b)

    def test_missing_operation_is_detected(self):
        b=self.bundle();b['events'].pop(1)
        with self.assertRaises(EvidenceError):reconstruct(b)

    def test_wrong_version_binding_is_detected(self):
        b=self.bundle();e=b['events'][-1];e['input_versions'][e['input_ids'][0]]='wrong'
        with self.assertRaises(EvidenceError):reconstruct(b)

    def test_missing_final_save_is_detected(self):
        b=self.bundle();b['events'].pop()
        with self.assertRaises(EvidenceError):reconstruct(b)

    def test_policy_identity_mismatch_is_detected(self):
        b=self.bundle();b['policy']['version']='changed'
        with self.assertRaises(EvidenceError):reconstruct(b)

    def test_unknown_capture_completeness_rejected(self):
        b=self.bundle();b['capture_complete_assumption']=False
        with self.assertRaises(EvidenceError):reconstruct(b)

    def test_wrong_join_match_coverage_is_detected(self):
        b=self.bundle();next(x for x in b['events'] if x['op']=='Join')['matches'].pop()
        with self.assertRaises(EvidenceError):reconstruct(b)

    def test_missing_source_annotation_rejected(self):
        b=self.bundle();b['source_cells'][next(iter(b['source_cells']))]['annotation'].pop('U')
        with self.assertRaises(ValueError):reconstruct(b)

    def test_unknown_evidence_operator_rejected(self):
        b=self.bundle();b['events'][2]['op']='LLM_rewrite'
        with self.assertRaises(EvidenceError):reconstruct(b)
