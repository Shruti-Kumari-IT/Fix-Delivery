"""Bug Region Isolation: spectrum-based fault localization + AST block segmentation.

Finds the few code blocks ("paragraphs") where a reproduced bug most likely lives, using only the test
executions inside the Error Twin. No AI or external service is involved.
"""
from .isolate import isolate_bug_regions, LocalizationResult  # noqa: F401
from .sbfl import FORMULAS, line_spectra, score_lines  # noqa: F401
