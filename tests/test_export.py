from pathlib import Path
from pacs_download.dicom import modality_name

def test_modality_dictionary_still_available():
    assert "Endoscopy" in modality_name("ES")
