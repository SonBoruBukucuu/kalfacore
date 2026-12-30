import unittest
from usage_report import usage_report


class Checks(unittest.TestCase):
    def test_real_observation(self):
        self.assertEqual(usage_report(75049,69795,648,59939,55145,233,True,True,True), {
            'baseline_total':75697, 'hybrid_total':60172, 'baseline_uncached':5254, 'hybrid_uncached':4794,
            'raw_savings_bp':2050, 'cached_savings_bp':2099, 'uncached_savings_bp':875, 'output_savings_bp':6404,
            'verified':True, 'direction':'lower'})

    def test_mixed(self):
        self.assertEqual(usage_report(100,90,10,90,75,5,True,True,True)['direction'], 'mixed')

    def test_cached_savings_use_baseline_cached_then_hybrid_cached(self):
        self.assertEqual(usage_report(100,80,10,100,60,10,True,True,True)['cached_savings_bp'], 2500)

    def test_output_savings_use_baseline_output_then_hybrid_output(self):
        self.assertEqual(usage_report(100,80,20,100,80,5,True,True,True)['output_savings_bp'], 7500)

    def test_direction_uses_cached_delta_not_total_delta(self):
        self.assertEqual(usage_report(100,10,5,95,20,5,True,True,True)['direction'], 'mixed')

    def test_incomplete(self):
        r = usage_report(100,90,10,50,40,5,True,True,False)
        self.assertFalse(r['verified'])
        self.assertEqual(r['direction'], 'unverified')

    def test_zero(self):
        r = usage_report(0,0,0,1,0,0,True,True,True)
        self.assertIsNone(r['raw_savings_bp'])
        self.assertEqual(r['direction'], 'higher')

    def test_invalid(self):
        for args in ((1,2,0,0,0,0,False,False,False), (1,0,-1,0,0,0,True,True,True),
                     (0,0,0,0,0,True,True,True,True), (1,0,0,1,0,0,1,True,True)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                usage_report(*args)
