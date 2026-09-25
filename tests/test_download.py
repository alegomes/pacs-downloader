from pacs_download.download import safe_filename


def test_safe_filename():
    assert safe_filename("CT ABDOME TOTAL / 2026") == "CT_ABDOME_TOTAL___2026"
