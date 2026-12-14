from lab_readiness.evaluate import observe, score, summarize, tape, truth


def test_first_watch_setup_and_confirmation_are_separate(tmp_path):
    rows = tape("gradual")
    result = observe(rows,tmp_path/"ramp")
    assert result["watch"]==[(10,"cpu")] and result["proposal"]==[(30,"cpu")]
    assert result["detection"]==[(84,"cpu")] and truth(rows)[0]==[(80,"cpu")]
    assert summarize([score(rows,result["proposal"])])["median_after_setup_s"]==20
    assert observe(rows[:6],tmp_path/"prefix")["watch"]==result["watch"]


def test_matching_is_one_to_one_time_scoped_and_not_across_gaps(tmp_path):
    result = score(tape("gradual"),[(10,"cpu"),(20,"cpu"),(80,"cpu"),(30,"duration_ms")])
    assert (result["hits"],result["duplicates"],result["false"])==(1,1,2)
    gap = score(tape("gap"),[(10,"cpu")])
    assert gap["hits"]==0 and gap["censored"]==gap["unobserved"]==1
    assert summarize([gap])["recall"] is None
    assert not observe(tape("step"),tmp_path/"step")["watch"]
    assert not truth(tape("plateau"))[0]
    assert not observe(tape("mixed_http"),tmp_path/"http")["detection"]
