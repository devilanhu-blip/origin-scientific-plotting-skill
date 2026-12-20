"""Run simulated native tests outside the offline import audit process."""
from pathlib import Path
import subprocess
import sys
import unittest


class NativeWorkerTests(unittest.TestCase):
    def test_isolated_optical_contract(self):
        worker = Path(__file__).with_name("native_optical_contract.py")
        subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(worker), "-v"],
            check=True, timeout=60,
        )

    def test_isolated_inverse_contract(self):
        worker = Path(__file__).with_name("native_inverse_contract.py")
        subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(worker), "-v"],
            check=True, timeout=60,
        )

    def test_isolated_study_contract(self):
        worker = Path(__file__).with_name("native_study_contract.py")
        subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(worker), "-v"],
            check=True, timeout=60,
        )

    def test_isolated_composition_contract(self):
        worker = Path(__file__).with_name("native_job_contract.py")
        subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(worker), "-v"],
            check=True, timeout=60,
        )

    def test_isolated_kinetics_contract(self):
        worker = Path(__file__).with_name("native_kinetics_contract.py")
        subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(worker), "-v"],
            check=True, timeout=60,
        )

    def test_isolated_sample_contract(self):
        worker = Path(__file__).with_name("native_samples.py")
        subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(worker), "-v"],
            check=True, timeout=60,
        )

    def test_isolated_native_contract(self):
        # Keep the browser/UI tests' no-native-import invariant meaningful in discovery.
        worker = Path(__file__).with_name("native_mock.py")
        subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(worker), "-v"],
            check=True, timeout=60,
        )


if __name__ == "__main__":
    unittest.main()
