import tempfile
import unittest
import pandas as pd
from privacyprov_agentic.api import prepare_dataframe
from privacyprov_agentic.fixtures import make_sources, load_policy, sources_from_frames

class InsertionTests(unittest.TestCase):
    def test_pandas_insertion_api(self):
        p=load_policy();s=make_sources(4,7,p)
        with tempfile.TemporaryDirectory() as d:
            r=prepare_dataframe(pd.DataFrame(s['D'].rows),pd.DataFrame(s['N'].rows),run_id='insertion',output_dir=d)
            self.assertIn('h',r.dataframe.columns)
            self.assertEqual(r.annotation['final']['A'],['DPO'])
            self.assertEqual(r.annotation['final'],r.reference['final'])
    def test_extra_columns_require_explicit_governance(self):
        p=load_policy();s=make_sources(4,7,p);d=pd.DataFrame(s['D'].rows);n=pd.DataFrame(s['N'].rows)
        d['unlabeled']='private'
        with self.assertRaises(ValueError):sources_from_frames(d,n,p)
