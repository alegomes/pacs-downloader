from pacs_download.dicom import modality_name

def test_modality_dictionary():
    assert "Endoscopia" in modality_name("ES")
    assert "Tomografia" in modality_name("CT")
