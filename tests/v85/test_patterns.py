from ops85.baseline import compare, summarize
from ops85.patterns import patterns, template


def test_mask_before_matching_and_bounded_sequences():
    assert template("INFO User Alice-9842 order 45999 completed") == template("INFO User bob order 792 completed")
    assert template("ERROR name=payment abc@org.com 127.0.0.1 /customer/4988") == "error <*>"
    rows = [dict(at=t, shape=template(s)) for t,s in
            [(5,"INFO completed"), (1,"INFO start"), (20,"INFO retry")]]
    assert patterns(rows)["transitions"] == {"info start → info completed":1}
    assert len(template("request "*200).split()) == 24


def test_masked_sequence_and_numeric_changes_score_before_update():
    def minute(t, value, reverse=False):
        rows = [dict(at=t+2*i, fields={"duration_ms":value},
                     shape=template("INFO start" if (i < 15) != reverse else "INFO completed")) for i in range(30)]
        return summarize("api",t,rows,[],{"duration_ms"})
    history = [minute(t*60, 100+t) for t in range(8)]
    current = minute(480, 390, True)
    assert not compare(current, history[:7])["ready"]
    result = compare(current, history)
    assert result["novelty"]["transitions"] == ["info completed → info start"]
    assert not result["novelty"]["templates"]
    assert result["deviations"] == ["duration_ms"] and not result["authority"]
