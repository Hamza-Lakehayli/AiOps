from logml.qwen_inputs import InvocationGate, LogEvent, prepare_window


def test_causal_inputs_keep_counts_and_hide_original_ids():
    def event(index, ts, level="INFO", location="node"):
        return LogEvent(f"secret:{index:02d}", ts, location, level, "APP", "a" * 200)

    logs = [event(i, 1500 + i, "ERROR" if i % 2 else "INFO") for i in range(40)]
    prepared = prepare_window("node", 1800, reversed(logs))
    assert prepared == prepare_window("node", 1800, logs +
                                      [event(45, 1800), event(46, 1500, location="wrong"),
                                       event(47, -1), event(48, 1500.5)])
    payload = prepared.payload()
    assert payload["counts_30m"]["total"] == payload["counts_5m"]["total"] == 40
    assert sum(row["level"] == "ERROR" for row in payload["logs"]) >= 16
    assert len(payload["logs"]) == 24
    assert all(len(row["message"]) == 160 for row in payload["logs"])
    assert "secret" not in str(payload) and "node" not in str(payload)
    assert [row["age_seconds"] for row in payload["logs"]] == sorted(
        [row["age_seconds"] for row in payload["logs"]], reverse=True)


def test_gate_uses_first_eligible_tick_per_bucket_and_location():
    gate = InvocationGate()
    assert not gate.admit("one", 1800, prepare_window("one", 1800, []).eligible)
    assert gate.admit("one", 1860, True)
    assert not gate.admit("one", 1920, True)
    assert gate.admit("two", 1920, True)
    assert gate.admit("one", 2100, True)
    assert not gate.admit("one", 1860, True)


def test_local_ids_do_not_appear_even_if_message_repeats_them():
    event = LogEvent("bgl:42", 1790, "BGL-NODE", "ERROR", "APP", "BGL-NODE reported bgl:42")
    row = prepare_window("BGL-NODE", 1800, [event]).payload()["logs"][0]
    assert row["id"] == "L01" and row["message"] == "<LOC> reported <ID>"
