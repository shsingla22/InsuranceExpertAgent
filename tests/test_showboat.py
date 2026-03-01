"""Tests for Showboat integration."""

import subprocess
from unittest.mock import patch, MagicMock
from pathlib import Path

import pytest

from insurance_analyst.reporting.showboat_demo import (
    ShowboatDemoGenerator,
    check_showboat_available,
    _find_showboat,
    _run_showboat,
)


class TestShowboatAvailability:
    def test_check_showboat_available_returns_bool(self):
        # Should return True or False without raising
        result = check_showboat_available()
        assert isinstance(result, bool)

    @patch("insurance_analyst.reporting.showboat_demo.shutil.which")
    def test_find_showboat_direct(self, mock_which):
        mock_which.return_value = "/usr/local/bin/showboat"
        assert _find_showboat() == "/usr/local/bin/showboat"

    @patch("insurance_analyst.reporting.showboat_demo.shutil.which")
    def test_find_showboat_via_uvx(self, mock_which):
        def side_effect(name):
            if name == "showboat":
                return None
            if name == "uvx":
                return "/usr/local/bin/uvx"
            return None
        mock_which.side_effect = side_effect
        result = _find_showboat()
        assert "uvx" in result
        assert "showboat" in result

    @patch("insurance_analyst.reporting.showboat_demo.shutil.which")
    def test_find_showboat_not_found(self, mock_which):
        mock_which.return_value = None
        with pytest.raises(RuntimeError, match="Showboat is not installed"):
            _find_showboat()


class TestShowboatDemoGenerator:
    def test_generator_init(self):
        gen = ShowboatDemoGenerator(workdir="/tmp")
        assert gen.workdir == "/tmp"

    def test_generator_default_workdir(self):
        gen = ShowboatDemoGenerator()
        assert gen.workdir == str(Path.cwd())


class TestShowboatIntegration:
    """Integration tests that require Showboat to be installed."""

    @pytest.fixture(autouse=True)
    def skip_if_no_showboat(self):
        if not check_showboat_available():
            pytest.skip("Showboat not installed")

    def test_showboat_init_and_note(self, tmp_path):
        demo_file = str(tmp_path / "test_demo.md")
        gen = ShowboatDemoGenerator(workdir=str(tmp_path))
        gen._init(demo_file, "Test Document")

        content = Path(demo_file).read_text()
        assert "# Test Document" in content

        gen._note(demo_file, "This is a test note.")
        content = Path(demo_file).read_text()
        assert "This is a test note." in content

    def test_showboat_exec(self, tmp_path):
        demo_file = str(tmp_path / "test_exec.md")
        gen = ShowboatDemoGenerator(workdir=str(tmp_path))
        gen._init(demo_file, "Exec Test")
        gen._exec(demo_file, "bash", "echo 'hello from showboat'")

        content = Path(demo_file).read_text()
        assert "hello from showboat" in content
        assert "```bash" in content

    def test_showboat_pop(self, tmp_path):
        demo_file = str(tmp_path / "test_pop.md")
        gen = ShowboatDemoGenerator(workdir=str(tmp_path))
        gen._init(demo_file, "Pop Test")
        gen._note(demo_file, "This will be removed.")
        gen._pop(demo_file)

        content = Path(demo_file).read_text()
        assert "This will be removed." not in content

    def test_generate_analysis_demo(self, tmp_path):
        demo_file = str(tmp_path / "analysis_demo.md")
        gen = ShowboatDemoGenerator(workdir=str(tmp_path))
        result = gen.generate_analysis_demo(
            output_file=demo_file,
            company_ids=["SAFE"],
            use_sample=True,
        )

        content = Path(result).read_text()
        assert "Insurance Expert Analyst" in content
        assert "SAFE" in content
        assert "RECOMMENDATION" in content
        # Should contain executable code blocks
        assert "```bash" in content
        assert "```output" in content

    def test_generate_walkthrough_demo(self, tmp_path):
        demo_file = str(tmp_path / "walkthrough_demo.md")
        gen = ShowboatDemoGenerator(workdir=str(tmp_path))
        result = gen.generate_walkthrough_demo(output_file=demo_file)

        content = Path(result).read_text()
        assert "Capability Walkthrough" in content
        assert "```python3" in content or "```bash" in content

    def test_showboat_verify(self, tmp_path):
        """Create a simple demo and verify it reproduces."""
        demo_file = str(tmp_path / "verify_test.md")
        gen = ShowboatDemoGenerator(workdir=str(tmp_path))
        gen._init(demo_file, "Verify Test")
        gen._exec(demo_file, "bash", "echo deterministic")

        result = gen._verify(demo_file)
        assert result.returncode == 0
