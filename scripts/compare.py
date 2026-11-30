#!/usr/bin/env python3
"""CLI wrapper to compare onmaru-eval reports against baseline."""

import sys

from onmaru_eval.compare import main

if __name__ == "__main__":
    sys.exit(main())
