import numpy as np

from logml.embeddings import (
    DIMENSIONS,
    attach_window_embeddings,
    encode_messages,
    normalize_message,
    partition_context,
)


def test_normalize_preserves_negation_and_masks_volatile_values():
    assert normalize_message("KERNEL", " not 0xFF at 192.0.2.1 on R02-M1 21 ") == (
        "KERNEL: not <HEX> at <IP> on <LOC> <NUM>"
    )
    assert normalize_message("APP", " ") == ""


def test_rolling_vector_uses_only_past_occurrences_and_leaves_blank():
    events = [(0,), (60,), (120,), (2400,)]
    a = np.ones(DIMENSIONS, dtype=np.float32)
    result = list(attach_window_embeddings(events, [a, a, a * 4, None], [120, 180, 2460]))
    np.testing.assert_allclose(result, np.array([a, a * 2, a * 0]))


def test_encode_contract_with_stub_not_reported_as_real_model():
    class Stub:
        def encode(self, messages, **kwargs):
            assert kwargs["normalize_embeddings"]
            return np.ones((len(messages), DIMENSIONS))

    assert encode_messages(Stub(), ["a", "b"]).shape == (2, 384)


def test_split_context_keeps_past_but_never_future_events():
    events = [(1199, "INFO", "APP", "old"), (1200, "INFO", "APP", "edge"),
              (1210, "INFO", "APP", "inside"), (3020, "INFO", "APP", "future")]
    selected = partition_context(events, 3000, 3020)
    assert [row[0] for row in selected] == [1200, 1210]
