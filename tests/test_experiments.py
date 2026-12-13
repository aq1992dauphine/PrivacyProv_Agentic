import tempfile
import unittest
from pathlib import Path
from privacyprov_agentic.experiments import experiment1, experiment2, experiment3
from privacyprov_agentic.neo4j_support import props_neo, uid
from privacyprov_agentic.cli import prepare_output


class ExperimentTests(unittest.TestCase):
    def test_three_experiment_smoke(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            a=experiment1(root/'one',repeats=1,n=3)
            self.assertEqual(len(a),8)
            self.assertTrue(all(x['status']=='SUCCESS' and x['mechanism_check_pass'] for x in a))
            self.assertFalse(next(x for x in a if x['scenario']=='E5')['annotation_exact'])
            b=experiment2(root/'one',root/'two',query_repeats=2)
            self.assertEqual(len(b),72)
            self.assertTrue(all(x['correct'] for x in b if not x['is_ablation']))
            c=experiment3(root/'three',sizes=[3],repeats=1)
            self.assertEqual(len(c),2)
            self.assertTrue(all(x['annotation_exact'] and x['data_equal'] for x in c))
    def test_overwrite_requires_explicit_opt_in(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'old.txt').write_text('preserve')
            with self.assertRaises(ValueError):prepare_output(p,False)
            prepare_output(p,True)
            self.assertTrue((p/'old.txt').exists())  # never recursively delete user data
    def test_neo4j_property_encoding(self):
        r=props_neo({'a':{'x':1},'b':[{'x':2}],'roles':['DPO'],'none':None})
        self.assertIn('a_json',r);self.assertIn('b_json',r);self.assertNotIn('none',r)
        self.assertEqual(r['roles'],['DPO'])
        self.assertNotEqual(uid('run1','DatasetArtifact','D'),uid('run2','DatasetArtifact','D'))
