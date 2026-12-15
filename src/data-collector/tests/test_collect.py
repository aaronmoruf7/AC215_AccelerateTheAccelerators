"""Tests for the first container `docker compose up` runs.

This script is the first thing anyone outside the team meets, and the three
failures it can hit -- no credentials, no grant, no such object -- are
indistinguishable as raw Google tracebacks. Most of these tests are about the
message, because the message is the feature.

The rest pin the skip: an identical local copy must not be downloaded again,
which is what makes `docker compose up` cheap to rerun.
"""

from pathlib import Path

from conftest import md5_of


def dest(mod, record) -> Path:
    return record["dir"] / Path(mod.GCS_OBJECT).name


# --------------------------------------------------------------------------
# the three failures, and what each tells the reader to do
# --------------------------------------------------------------------------

def test_no_credentials_names_the_command_that_fixes_it(mod, bucket, capsys, no_credentials_error):
    bucket(raises=no_credentials_error)
    assert mod.main() == 1
    err = capsys.readouterr().err
    assert "gcloud auth application-default login" in err
    assert "gcloud auth login" in err          # and that it is not enough on its own


def test_no_access_explains_the_data_is_licensed_and_offers_a_way_round(
        mod, bucket, capsys, forbidden_error):
    bucket(raises=forbidden_error)
    assert mod.main() == 1
    err = capsys.readouterr().err
    assert "objectViewer" in err
    assert "README" in err


def test_a_missing_object_names_the_overrides(mod, bucket, capsys, not_found_error):
    bucket(raises=not_found_error)
    assert mod.main() == 1
    err = capsys.readouterr().err
    assert "GCS_BUCKET" in err and "GCS_OBJECT" in err


def test_a_failure_downloads_nothing(mod, bucket, forbidden_error):
    record = bucket(raises=forbidden_error)
    mod.main()
    assert record["downloaded_to"] is None


# --------------------------------------------------------------------------
# the download, and the skip
# --------------------------------------------------------------------------

def test_it_reads_the_configured_bucket_and_object(mod, bucket):
    record = bucket()
    mod.main()
    assert record["bucket"] == mod.GCS_BUCKET
    assert record["object"] == mod.GCS_OBJECT


def test_a_missing_file_is_downloaded(mod, bucket, capsys):
    record = bucket()
    assert mod.main() == 0
    assert record["downloaded_to"] == dest(mod, record)
    assert "downloading" in capsys.readouterr().out


def test_an_identical_copy_is_not_downloaded_again(mod, bucket, capsys):
    contents = b"already here"
    record = bucket(size=len(contents), md5=md5_of(contents))
    record["dir"].mkdir(parents=True, exist_ok=True)
    dest(mod, record).write_bytes(contents)

    assert mod.main() == 0
    assert record["downloaded_to"] is None
    assert "up to date" in capsys.readouterr().out


def test_a_copy_of_the_wrong_size_is_replaced(mod, bucket):
    record = bucket(size=999, md5=md5_of(b"whatever"))
    record["dir"].mkdir(parents=True, exist_ok=True)
    dest(mod, record).write_bytes(b"short")

    assert mod.main() == 0
    assert record["downloaded_to"] == dest(mod, record)


def test_a_copy_of_the_right_size_but_wrong_contents_is_replaced(mod, bucket):
    contents = b"0123456789"
    record = bucket(size=len(contents), md5=md5_of(b"different!"))
    record["dir"].mkdir(parents=True, exist_ok=True)
    dest(mod, record).write_bytes(contents)

    assert mod.main() == 0
    assert record["downloaded_to"] == dest(mod, record)


def test_the_output_directory_is_created_if_it_is_not_there(mod, bucket):
    record = bucket()
    assert not record["dir"].joinpath("sub").exists()
    mod.main()
    assert dest(mod, record).exists()


# --------------------------------------------------------------------------
# credentials
# --------------------------------------------------------------------------

def test_a_credentials_path_that_does_not_exist_is_dropped(mod, bucket, monkeypatch, tmp_path):
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(tmp_path / "absent.json"))
    bucket()
    mod.main()
    assert "GOOGLE_APPLICATION_CREDENTIALS" not in mod.os.environ


def test_a_credentials_path_that_exists_is_left_alone(mod, bucket, monkeypatch, tmp_path):
    key = tmp_path / "adc.json"
    key.write_text("{}")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(key))
    bucket()
    mod.main()
    assert mod.os.environ["GOOGLE_APPLICATION_CREDENTIALS"] == str(key)
