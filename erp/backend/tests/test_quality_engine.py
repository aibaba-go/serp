from copy import deepcopy
import unittest


class QualityEngineTests(unittest.TestCase):
    def test_exact_limits_and_failed_evidence_are_preserved(self):
        from app.modules.quality.engine import evaluate
        standard = [{'key': 'width', 'name': 'Width', 'minimum': '1.000001', 'maximum': '2.000001'}]
        samples = [{'key': 'width', 'value': '1.000001'}]
        original = deepcopy((standard, samples))
        result = evaluate(standard, samples)
        self.assertEqual(result['result'], 'pass')
        self.assertEqual(result['checks'][0]['value'], '1.000001')
        self.assertEqual((standard, samples), original)
        failure = evaluate(standard, [{'key': 'width', 'value': '1.000000'}])
        self.assertEqual(failure['result'], 'fail')
        self.assertEqual(failure['checks'][0]['minimum'], '1.000001')

    def test_missing_duplicate_and_unknown_check_cannot_pass(self):
        from app.kernel.errors import DomainError
        from app.modules.quality.engine import evaluate
        standard = [{'key': 'width', 'name': 'Width', 'minimum': '1', 'maximum': None}]
        for samples in ([], [{'key': 'other', 'value': '1'}], [{'key': 'width', 'value': '1'}] * 2):
            with self.subTest(samples=samples), self.assertRaises(DomainError):
                evaluate(standard, samples)

    def test_standard_requires_finite_ordered_limits_and_unique_identities(self):
        from app.kernel.errors import DomainError
        from app.modules.quality.engine import validate_standard
        for checks in ([{'key': 'x', 'minimum': None, 'maximum': None}],
                       [{'key': 'x', 'minimum': '2', 'maximum': '1'}],
                       [{'key': 'x', 'minimum': 'NaN', 'maximum': '1'}],
                       [{'key': 'x', 'minimum': '1', 'maximum': None}] * 2):
            with self.subTest(checks=checks), self.assertRaises(DomainError):
                validate_standard(checks)

    def test_sample_must_be_finite(self):
        from app.kernel.errors import DomainError
        from app.modules.quality.engine import evaluate
        for value in ('NaN', 'Infinity', 'not a number'):
            with self.subTest(value=value), self.assertRaises(DomainError):
                evaluate([{'key': 'x', 'minimum': '0', 'maximum': '1'}], [{'key': 'x', 'value': value}])
