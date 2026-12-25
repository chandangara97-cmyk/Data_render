#!/usr/bin/env python3
"""Employee-wise salary and attendance registers."""
from common import run
from hr_fetch import parse_register

if __name__ == "__main__":
    run(__doc__, parse_register, "salary.xlsx")
