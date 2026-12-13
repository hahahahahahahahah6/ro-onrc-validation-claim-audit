import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ro_onrc_validation_claim_audit.audit import audit, claims, evidence, prose
from ro_onrc_validation_claim_audit.phrases import ONRCVALIDATION, NOONRCVALIDATION, GENERIC_NAMES


class AuditTests(unittest.TestCase):
    def test_phrases(self):
        for items, count in ((ONRCVALIDATION, 50), (NOONRCVALIDATION, 24), (GENERIC_NAMES, 24)):
            self.assertEqual(len(items), count)
            self.assertEqual(len(set(items)), count)
        for phrase in NOONRCVALIDATION:
            self.assertTrue(any(p in phrase for p in ONRCVALIDATION), phrase)
            self.assertEqual(claims(phrase), (False, True))
        for phrase in ONRCVALIDATION:
            self.assertEqual(claims(phrase), (True, False), phrase)
        self.assertEqual(claims('Does not validate ONRC; verify ONRC number.'), (True, True))
        self.assertEqual(claims(prose('```\nvalidate onrc\n```')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.ro.onrc\nstdnum.ro.onrc.validate(x)', 'from stdnum.ro import onrc as card\ncard.is_valid(x)', 'from stdnum.ro.onrc import validate as check\ncheck(x)', 'from custom import is_valid_onrc\nis_valid_onrc(x)', 'obj.check_romanian_trade_register_number(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.ro.onrc import validate\nvalidate = other\nvalidate(x)', 'from stdnum.ro import onrc\nonrc = other\nonrc.validate(x)', 'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate ONRC.\n')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.ro.onrc import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'ro_onrc_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-ro-onrc-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.ro.onrc import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate ONRC.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-ro-onrc-validation-claim-false')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(run(str(root / 'missing')).returncode, 1)

    def test_self_audit_and_text(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        for path in ROOT.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc':
                text = path.read_text().lower()
                for banned in ('v' + 'id', 'virt' + 'ual', 'ind' + 'ia'):
                    self.assertIsNone(re.search(r'(?<![a-z])' + banned + r'(?![a-z])', text), str(path))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'ro_onrc_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_onrc(self):
        from stdnum.ro import onrc
        from stdnum.exceptions import InvalidLength, InvalidFormat, InvalidChecksum, InvalidComponent
        for name in ('validate', 'is_valid', 'compact', 'clean'):
            self.assertTrue(callable(getattr(onrc, name)))
        for name in ('format', 'calc_check_digit', 'checksum'):
            self.assertFalse(hasattr(onrc, name), name)
        for value in ('J52/750/2012', 'j52/750/2012', ' J52/750/2012 ', 'J/52/750/2012',
                      'J5/750/2012', 'J52-750-2012', 'J52 750 2012', 'J52/750/01.02.2012',
                      'F52/750/2012', 'C52/750/2012', 'J40/750/2012', 'J51/750/2012',
                      'J52/750/1990', 'J52/750/2024', 'J2012000750528', 'j2012000750528',
                      'F2012000750524', 'C2012000750521', 'J2024000750004', 'J2025000750005'):
            self.assertTrue(onrc.is_valid(value), value)
        cases = ((InvalidLength, ('J52/123456/2012', 'J52/750/201', 'J201200075052')),
                 (InvalidFormat, ('', 'J', 'J52.750.2012', 'J201200075052A')),
                 (InvalidComponent, ('X52/750/2012', 'J41/750/2012', 'J00/750/2012',
                                     'J52/750/1989', 'J52/750/2025', 'J2025000750522',
                                     'J1989000750520', 'X2012000750528')),
                 (InvalidChecksum, ('J2012000750529',)))
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    onrc.validate(value)
        self.assertEqual(onrc.compact('J5/750/2012'), 'J05/750/2012')
        self.assertEqual(onrc.compact('J52/750/01.02.2012'), 'J52/750/2012')
        self.assertEqual(onrc.validate('j52-750-2012'), 'J52/750/2012')


if __name__ == '__main__':
    unittest.main()
