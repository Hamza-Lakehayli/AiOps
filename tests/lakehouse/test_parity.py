import os

import pytest


@pytest.mark.skipif(os.environ.get("BGL_SPARK_TESTS") != "1", reason="Requires Spark runtime")
def test_gold_cutoffs_and_missing_fraction():
    from lakehouse.bronze import session
    from lakehouse.gold import windows

    spark = session()
    try:
        events = spark.createDataFrame(
            [(1200, "log", "INFO", "alpha", "old"),
             (2700, "log", "ERROR", "beta", ""),
             (3000, "log", "FATAL", "beta", "at tick"),
             (3000, "tick", None, None, None),
             (5000, "tick", None, None, None)],
            "ts long, kind string, level string, component string, message string",
        )
        first, last = windows(events, dict(visible_start_epoch=3000, visible_end_epoch_exclusive=5000)
                              ).orderBy("tick").collect()
        assert first.n_logs == 2 and first.n_fatal == 0
        assert first.n_error_5m == 1 and first.message_missing_fraction == 0.5
        assert first.seconds_since_last_log == 300 and last.empty
    finally:
        spark.stop()
