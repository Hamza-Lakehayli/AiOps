import pytest

from lab93.metadata import START,inventory,local,local_checks,lookup,revisions


def test_restored_journal_scoped_cutoffs_and_destructive_drill(tmp_path):
    rows = list(revisions(2))
    with local(tmp_path/"study.db",rows) as (source,restored):
        assert not lookup(restored,"alpha",rows[0][1],"case0",START-1)
        for key,ref,uid,at,expected in rows:
            assert lookup(restored,key,ref,uid,at)==[dict(expected,available=at)]
        assert all(local_checks(source,restored,rows).values())
        assert not inventory(restored) and inventory(source)==rows


def test_reject_existing_workspace_and_cross_contract_manifest(tmp_path):
    path = tmp_path/"existing"
    path.write_bytes(b"protected")
    rows = list(revisions(1))
    with pytest.raises(FileExistsError),local(path,rows):
        pytest.fail("Opened an existing database")
    assert path.read_bytes()==b"protected"
    rows[0] = ("beta",*rows[0][1:])
    with pytest.raises(ValueError,match="scope"),local(tmp_path/"new",rows):
        pytest.fail("Restored a mismatched revision")
