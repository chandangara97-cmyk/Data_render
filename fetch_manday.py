#!/usr/bin/env python3
"""Monthly man-day return: direct workers, contractor workers, other staff."""
from common import run
from hr_fetch import parse_manday

if __name__ == "__main__":
    run(__doc__, parse_manday, "manday.xlsx")
