"""
engine — the training maths, with no Django in it.

Everything in this package takes plain Python data in and returns plain
Python data out.  Nothing here may import ``django`` or ``apps.*``; that rule
is enforced by ``tests/unit/test_architecture.py``.  The Django apps in
``apps/`` fetch rows, hand them to these functions, and render the result.

Modules
───────
banister      CTL / ATL / TSB impulse-response model
tss           power-based Training Stress Score
hr            HR-based TSS, effort estimate from HR
load          registry of load models (names + versions over tss and hr)
power_curve   mean-maximal power curve, merged best-of curve
ftp           FTP estimation methods, HR-adjusted FTP
power_profile merged curve + FTP estimate, packaged for display
progressions  zone ladders: progression score → interval structure
difficulty    how hard a workout will feel (probability over 5 levels)
exports       workout file writers (ZWO, ERG, FIT) + format registry

One model per module.  To change how a number is computed, edit the module
that owns it; ``tests/unit/test_<module>.py`` is its test file.
"""
