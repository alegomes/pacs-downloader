from pathlib import Path
from pacs_download.dicom import modality_name

def test_modality_dictionary_still_available():
    assert "Endoscopy" in modality_name("ES")


def _write_mr(path: Path, series_uid: str, series_number: int, description: str, instance: int):
    import numpy as np
    from pydicom.dataset import Dataset, FileMetaDataset
    from pydicom.uid import ExplicitVRLittleEndian, MRImageStorage, generate_uid

    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = MRImageStorage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID = MRImageStorage
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.Modality = "MR"
    ds.SeriesInstanceUID = series_uid
    ds.SeriesNumber = series_number
    ds.SeriesDescription = description
    ds.InstanceNumber = instance
    ds.Rows = ds.Columns = 4
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.BitsAllocated = ds.BitsStored = 16
    ds.HighBit = 15
    ds.PixelRepresentation = 0
    ds.PixelData = (np.arange(16, dtype=np.uint16) * 100).tobytes()
    ds.save_as(path, enforce_file_format=True)


def test_export_groups_images_by_series(tmp_path):
    import csv
    from pacs_download.dicom import export_images

    src = tmp_path / "study"
    src.mkdir()
    _write_mr(src / "a.dcm", "1.2.3.1", 3, "Sag T2 LOMB", 2)
    _write_mr(src / "b.dcm", "1.2.3.1", 3, "Sag T2 LOMB", 1)
    _write_mr(src / "c.dcm", "1.2.3.2", 7, "Ax T2/DISCO", 1)

    result = export_images(src, tmp_path / "out", "png")

    images = tmp_path / "out" / "images"
    assert result["images"] == 3
    assert sorted(p.relative_to(images).as_posix() for p in images.rglob("*.png")) == [
        "0003_Sag T2 LOMB/0001.png",
        "0003_Sag T2 LOMB/0002.png",
        "0007_Ax T2_DISCO/0001.png",
    ]
    rows = list(csv.DictReader(result["manifest"].open()))
    first = next(r for r in rows if r["exported_file"].endswith("0003_Sag T2 LOMB/0001.png"))
    assert first["dicom_file"].endswith("b.dcm")
    assert first["series_description"] == "Sag T2 LOMB"
